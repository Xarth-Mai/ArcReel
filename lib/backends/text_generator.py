"""TextGenerator — 文本生成 + 记账包装层。

类似 MediaGenerator，组合 TextBackend + Ledger，
调用方无需关心记账细节。
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import replace
from typing import TYPE_CHECKING

from arcreel_catalog_core import ReasoningEffort
from lib.backends.providers import CallPurpose, require_provider_pair
from lib.backends.text_backends.base import (
    DEFAULT_MAX_OUTPUT_TOKENS,
    RequestTokens,
    TextGenerationRequest,
    TextGenerationResult,
    TextOutputTruncatedError,
    TextTaskType,
)
from lib.backends.text_backends.reasoning import text_endpoint_protocol
from lib.backends.text_backends.streaming import current_text_task
from lib.billing.ledger import Ledger
from lib.catalog.query import find_entry
from lib.db.base import DEFAULT_USER_ID
from lib.video_runtime.text import resolve_and_assemble_text

if TYPE_CHECKING:
    from lib.backends.text_backends.base import TextBackend

logger = logging.getLogger(__name__)


class TextGenerator:
    """组合 TextBackend + Ledger，统一封装文本生成 + 记账。

    请求上限采用模型登记值，调用方可以进一步收窄。分集批次另按保守预算估算。
    """

    def __init__(
        self,
        backend: TextBackend,
        ledger: Ledger,
        provider_id: str,
        *,
        purpose: CallPurpose,
        user_id: str = DEFAULT_USER_ID,
        registered_max_output_tokens: int | None = None,
        custom_model: bool = False,
        reasoning_effort: ReasoningEffort | None = None,
        execution_reasoning_effort: ReasoningEffort | None = None,
    ):
        require_provider_pair("text", backend, provider_id)
        self.backend = backend
        self.ledger = ledger
        self._provider_id = provider_id
        self._purpose = purpose
        self._user_id = user_id
        self._max_output_tokens = (
            registered_max_output_tokens if registered_max_output_tokens and registered_max_output_tokens > 0 else None
        )
        self._custom_model = custom_model
        self._reasoning_effort = reasoning_effort
        self.execution_reasoning_effort = execution_reasoning_effort

    @property
    def model(self) -> str:
        """当前 backend 的模型名称。"""
        return self.backend.model

    @property
    def max_output_tokens(self) -> int | None:
        """按模型登记值解析的请求上限（单位 token）。"""
        return self._max_output_tokens

    @property
    def planning_output_budget(self) -> int:
        return min(self._max_output_tokens, DEFAULT_MAX_OUTPUT_TOKENS) if self._max_output_tokens else 8192

    @classmethod
    async def create(
        cls,
        task_type: TextTaskType,
        project_name: str | None = None,
        *,
        purpose: CallPurpose,
        user_id: str = DEFAULT_USER_ID,
    ) -> TextGenerator:
        """工厂方法：根据任务类型创建对应的 backend + ledger。

        ``purpose`` 是必填的：文本调用没有任务可回指，来源只能由调用点声明，
        同一个 ``task_type`` 会服务多种来源（剧本生成与分集规划都走 SCRIPT）。
        """
        backend, target = await resolve_and_assemble_text(task_type, project_name)
        execution_effort = None
        if (
            task_type == TextTaskType.SCRIPT
            and "off" in (target.snapshot.effective.get("reasoning_efforts") or ())
            and "off" in text_endpoint_protocol(target.spec.endpoint).expressible_efforts
        ):
            execution_effort = "off"
        return cls(
            backend,
            Ledger(),
            target.provider_id,
            purpose=purpose,
            user_id=user_id,
            registered_max_output_tokens=target.max_output_tokens,
            custom_model=target.is_custom,
            reasoning_effort=target.reasoning_effort,
            execution_reasoning_effort=execution_effort,
        )

    async def generate(
        self,
        request: TextGenerationRequest,
        project_name: str | None = None,
        *,
        require_complete: bool = False,
    ) -> TextGenerationResult:
        """生成文本并自动记录用量。

        结构化输出被截断时重新抛出的 :class:`TextOutputTruncatedError` 带上解析层 provider_id、
        模型 ID 与是否为自定义供应商的模型。``require_complete`` 供需要完整回复的自由文本请求使用
        （如回复须整段解析为 JSON）：截断时同样抛出该异常，不返回残缺的结果。
        """
        ceiling = self._max_output_tokens
        if request.max_output_tokens:
            ceiling = min(request.max_output_tokens, ceiling or DEFAULT_MAX_OUTPUT_TOKENS)
        if request.context_revisions:
            entry = await asyncio.to_thread(find_entry, self.model, media_type="text")
            if entry and entry.context_length:
                text_bytes = len(request.prompt.encode("utf-8")) + len((request.system_prompt or "").encode("utf-8"))
                reserve = ceiling if ceiling and ceiling < entry.context_length else self.planning_output_budget
                if text_bytes + reserve > entry.context_length:
                    raise ValueError(
                        f"{self.model} 的共享文本上下文按 UTF-8 保守估算无法装入登记容量 "
                        f"{entry.context_length} token，请缩小本次编写范围或选用更大上下文的模型"
                    )
        effective_effort = request.reasoning_effort if request.reasoning_effort is not None else self._reasoning_effort
        request = replace(request, max_output_tokens=ceiling, reasoning_effort=effective_effort)
        task = current_text_task()
        async with self.ledger.record(
            task_id=task.task_id if task else None,
            project_name=project_name or "",
            call_type="text",
            model=self.backend.model,
            prompt=request.prompt,
            provider=self._provider_id,
            user_id=self._user_id,
            purpose=self._purpose,
            inputs={"context_revisions": request.context_revisions} if request.context_revisions else None,
        ) as call:
            requests_recorded = False

            def record_request(tokens: RequestTokens) -> None:
                nonlocal requests_recorded
                requests_recorded = True
                call.record_request(tokens)
                if request.on_usage:
                    request.on_usage(tokens)

            try:
                result = await self.backend.generate(
                    replace(request, on_usage=record_request, task_type=request.task_type or self._purpose)
                )
            except TextOutputTruncatedError as exc:
                raise self._truncation(exc.provider, exc.output_tokens) from exc
            if result.truncated and require_complete:
                if not requests_recorded:
                    for tokens in result.request_tokens():
                        call.record_request(tokens)
                raise self._truncation(result.provider, result.output_tokens)
            call.success(result)
            return result

    def _truncation(self, provider: str, output_tokens: int | None) -> TextOutputTruncatedError:
        return TextOutputTruncatedError(
            provider=provider,
            model=self.backend.model,
            output_tokens=output_tokens,
            provider_id=self._provider_id,
            custom_model=self._custom_model,
        )
