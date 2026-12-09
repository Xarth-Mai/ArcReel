"""Host-neutral tool for narration audio (TTS) generation.

工具返回文本是 agent-facing（免 i18n）；显示名在 ``ARCREEL_MCP_TOOL_IDS`` 注册、补三语。

missing-only 选择只服务于用户显式要求生成旁白配音的这个入口：后期配音的视频请求
不经过这里，缺少 TTS 在那条路径上既不自动补齐，也不算工作流缺口。
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from pydantic.json_schema import SkipJsonSchema

from lib.artifacts.artifact_activation import (
    ArtifactCurrencyResolver,
    active_artifact_currency_resolver,
    resolve_artifact_episode,
)
from lib.catalog.errors import ModelNotInCatalogError
from lib.generation.generation_queue_client import TaskSpec
from lib.generation.generation_result import (
    GenerationAction,
    GenerationProblem,
    GenerationResultBuilder,
    GenerationSelection,
    normalize_requested_ids,
    record_batch_outcomes,
    select_generation_targets,
)
from lib.i18n import _ as i18n_message
from lib.infra.api_errors import UnprocessableError
from lib.infra.async_thread import run_sync_transaction
from lib.project.resource_paths import resource_relative_path
from lib.script.script_editor import resolve_items
from lib.script.script_models import resolve_content_mode
from lib.script.script_skeleton import ensure_route_skeleton
from lib.speech.narration_config import NarrationConfigError, tts_group_fields
from lib.speech.narration_delivery import character_tts_claim, character_tts_settings
from lib.speech.speech_composition import admit_script_unit
from server.media_tools.context import (
    GenerationToolValue,
    RequestedIds,
    ScriptFilename,
    generation_batch_submission_outcome,
    generation_result_outcome,
    tool_error,
)
from server.services.admission.narration import narration_candidates
from server.tool_runtime import (
    CallerContext,
    ProjectScope,
    Services,
    ToolOutcome,
    ToolRequest,
    submit_media_generation,
)

_OPERATION = "generate_narration_audio"


class GenerateNarrationAudioRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    script: ScriptFilename = Field(description="剧本纯文件名（不含目录），如 episode_1.json")
    reuse_existing: bool = Field(
        default=False, strict=True, description="When naming units, keep existing usable assets."
    )
    segment_ids: RequestedIds | SkipJsonSchema[None] = Field(
        default=None,
        description="当前剧本骨架的单元 ID 列表；省略则只选缺旁白配音的 narrator 单元",
    )


async def generate_narration_audio(
    request: ToolRequest[GenerateNarrationAudioRequest],
    scope: ProjectScope,
    caller: CallerContext,
    services: Services,
) -> ToolOutcome[GenerationToolValue]:
    try:
        script_filename = request.value.script
        segment_ids = normalize_requested_ids(request.value.segment_ids, field="segment_ids")

        def load_inputs() -> tuple[dict[str, Any], dict[str, Any], Path]:
            return (
                services.projects.load_script(scope.project_name, script_filename),
                services.projects.load_project(scope.project_name),
                services.projects.get_project_path(scope.project_name),
            )

        script, project, project_path = await run_sync_transaction(load_inputs)
        content_mode = resolve_content_mode(script, project)
        ensure_route_skeleton(script, content_mode, project.get("generation_mode"))
        items, id_field, kind = resolve_items(script)
        if not items:
            raise ValueError("剧本没有可配音的单元")
        episode = (
            resolve_artifact_episode(
                project=project,
                script=script,
                script_filename=script_filename,
            )
            or 1
        )

        def select_targets() -> tuple[ArtifactCurrencyResolver, GenerationSelection, dict[str, GenerationProblem]]:
            resolver = active_artifact_currency_resolver(project_path, project)
            candidates, admission_problems = narration_candidates(
                items,
                id_field,
                kind,
                episode=episode,
                explicit=segment_ids is not None,
            )
            selection = select_generation_targets(
                candidates=candidates,
                requested_ids=segment_ids,
                reuse_existing=request.value.reuse_existing,
                resolver=resolver,
            )
            return resolver, selection, admission_problems

        resolver, selection, admission_problems = await asyncio.to_thread(select_targets)
        builder = GenerationResultBuilder.from_selection(_OPERATION, selection)

        targets = []
        settings_by_id = {}
        claims_by_id = {}
        items_by_id = {item.get(id_field): item for item in items}
        for state in selection.targets:
            problem = admission_problems.get(state.unit_id)
            if problem is None:
                try:
                    preparation = admit_script_unit(kind, items_by_id[state.unit_id]).preparation
                    frozen = character_tts_settings(project, preparation)
                    claims_by_id[state.unit_id] = await asyncio.to_thread(
                        character_tts_claim,
                        project_path,
                        project,
                        preparation,
                    )
                    settings_by_id[state.unit_id] = await services.capabilities.resolve_tts_synthesis_settings(
                        {**project, **tts_group_fields(frozen)}
                    )
                except NarrationConfigError as exc:
                    problem = GenerationProblem(
                        code=exc.code,
                        detail=i18n_message(exc.code, "zh"),
                        action=GenerationAction.FIX_INPUT,
                    )
                except ModelNotInCatalogError as exc:
                    problem = GenerationProblem(
                        code=exc.code, detail=str(exc), action=GenerationAction.CONFIGURE_PROVIDER, params=exc.params
                    )
                except UnprocessableError as exc:
                    problem = GenerationProblem(
                        code=exc.key,
                        detail=i18n_message(exc.key, "zh", **exc.params),
                        action=GenerationAction.FIX_INPUT,
                    )
            if problem is not None:
                builder.block(
                    state.unit_id,
                    problem=problem,
                    artifact_key=state.artifact_key,
                    artifact_path=state.artifact_path,
                    artifact_status=state.status,
                )
                continue
            targets.append(state)

        by_id = {state.unit_id: state for state in targets}
        specs = [
            TaskSpec.from_request(
                task_type="tts",
                media_type="audio",
                resource_id=state.unit_id,
                prompt=None,
                extra_payload={
                    "tts_settings": tts_group_fields(settings_by_id[state.unit_id]),
                    "tts_voice_claim": claims_by_id[state.unit_id],
                },
                script_file=script_filename,
                unit_id=state.unit_id,
                source=caller.source,
            )
            for state in targets
        ]

        submitted = await submit_media_generation(
            scope=scope,
            caller=caller,
            services=services,
            operation=_OPERATION,
            preflight=builder.build(),
            pending_ids=[state.unit_id for state in targets],
            specs=specs,
            states=by_id,
        )
        if submitted.successes is None or submitted.failures is None:
            return generation_batch_submission_outcome(submitted.batch)
        if specs:
            await asyncio.to_thread(
                record_batch_outcomes,
                builder,
                successes=submitted.successes,
                failures=submitted.failures,
                states=by_id,
                resolver=resolver,
                fallback_path=lambda rid: resource_relative_path("audio", rid),
            )

        return generation_result_outcome(builder.build(), batch_id=submitted.batch.batch_id)
    except Exception as exc:
        return tool_error(_OPERATION, exc)


__all__ = ["GenerateNarrationAudioRequest", "generate_narration_audio"]
