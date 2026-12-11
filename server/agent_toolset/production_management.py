"""External management tools backed by ArcReel's own session and queue services."""

import asyncio
import hashlib
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from lib.episode.episode_sources import SourceOrigin, episode_source_origin, whole_source_files
from lib.generation.production_pause import set_production_paused
from server.agent_runtime.driver import EngineError
from server.agent_toolset.declaration import Exempt, ToolDeclaration
from server.services.runtime import (
    CallerContext,
    NoArguments,
    ProjectScope,
    Services,
    ToolOutcome,
    ToolProblem,
    ToolRequest,
    migration_gate,
)


class ManageProductionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    action: Literal["start", "advance", "pause", "resume", "guide"]
    session_id: str | None = Field(default=None, min_length=1, max_length=128)
    client_key: str | None = Field(default=None, min_length=1, max_length=80)
    instruction: str | None = Field(default=None, min_length=1, max_length=12000)

    @model_validator(mode="after")
    def validate_action(self):
        if self.action == "pause":
            if self.session_id or self.client_key or self.instruction:
                raise ValueError("暂停作用于整个项目，无需会话、幂等键或正文")
        elif self.action == "start":
            if self.session_id or self.client_key or not self.instruction:
                raise ValueError("首次开工只需包含制作范围和授权的 instruction")
        elif self.action == "resume" and not any((self.session_id, self.client_key, self.instruction)):
            return self
        elif not (self.session_id and self.client_key and self.instruction):
            raise ValueError("推进、恢复及指导需要 session_id、稳定 client_key 和 instruction")
        return self


def _assistant():
    from server.routers.agent.assistant import get_assistant_service

    return get_assistant_service()


async def _sessions(project: str) -> list:
    assistant = _assistant()
    sessions = []
    offset = 0
    while page := await assistant.list_sessions(project_name=project, limit=50, offset=offset):
        sessions.extend(session for session in page if not session.archived_readonly and not session.superseded_by)
        offset += len(page)
        if len(page) < 50:
            break
    return sessions


def _session_summary(session) -> dict[str, Any]:
    return session.model_dump(
        mode="json", include={"id", "title", "status", "updated_at", "connection_missing", "account_changed"}
    )


def _problem(code: str, detail: str) -> ToolOutcome:
    return ToolOutcome(problem=ToolProblem(code, detail))


async def get_production_status(
    _request: ToolRequest[NoArguments], scope: ProjectScope, caller: CallerContext, services: Services
) -> ToolOutcome:
    if caller.source != "mcp":
        return _problem("forbidden", "制作管理仅在远程 MCP 开放")
    project = scope.project_name
    paused, sessions, stats = await asyncio.gather(
        services.queue.is_production_paused(project), _sessions(project), services.queue.get_task_stats(project)
    )
    return ToolOutcome(
        value={
            "project": project,
            "project_path": f"/app/projects/{project}",
            "paused": paused,
            "sessions": [_session_summary(session) for session in sessions],
            "task_counts": stats,
        }
    )


async def manage_production(
    request: ToolRequest[ManageProductionRequest], scope: ProjectScope, caller: CallerContext, services: Services
) -> ToolOutcome:
    if caller.source != "mcp":
        return _problem("forbidden", "制作管理仅在远程 MCP 开放")
    args = request.value
    project = scope.project_name
    assistant = _assistant()
    async with assistant.production_controls.lock_for(project):
        if args.action == "pause":
            async with services.sessions() as db:
                await set_production_paused(db, project, True)
            running = [session for session in await _sessions(project) if session.status == "running"]
            interrupted = []
            for session in running:
                try:
                    await assistant.interrupt_session(session.id, meta=session)
                    interrupted.append(session.id)
                except EngineError, TimeoutError:
                    continue
            return ToolOutcome(
                value={
                    "project": project,
                    "paused": True,
                    "interrupt_requested": interrupted,
                    "running_sessions_at_pause": [session.id for session in running],
                    "task_counts": await services.queue.get_task_stats(project),
                }
            )

        paused = await services.queue.is_production_paused(project)
        if paused and args.action != "resume":
            return _problem("production_paused", "项目已暂停，需要明确恢复")
        if problem := await migration_gate(scope, services):
            return ToolOutcome(problem=problem)
        if args.action == "resume" and args.session_id is None:
            if await _sessions(project):
                return _problem("session_required", "已有会话，恢复时请指定原会话、幂等键及制作范围")
            if paused:
                async with services.sessions() as db:
                    await set_production_paused(db, project, False)
            return ToolOutcome(value={"project": project, "paused": False})
        if args.action == "start":
            metadata = await asyncio.to_thread(services.projects.load_project, project)
            if not whole_source_files(metadata) and not any(
                episode_source_origin(entry) != SourceOrigin.NONE for entry in metadata.get("episodes", [])
            ):
                return _problem("source_required", "请先完整登记原文或已拆集剧本")
            client_key = "production-manager:start:" + hashlib.sha256(project.encode()).hexdigest()
            existing = await assistant._find_accepted_new_session(client_key, project)
            if existing is not None:
                return ToolOutcome(value=existing)
        else:
            assert args.session_id
            assert args.client_key
            client_key = f"production-manager:{args.client_key}"
        sessions = await _sessions(project)
        chosen = next((session for session in sessions if session.id == args.session_id), None)
        if args.session_id and chosen is None:
            return _problem("invalid_session", "项目下无此可写会话")
        if chosen is not None:
            accepted = await assistant.session_manager.find_accepted_message(chosen.id, client_key)
            if accepted is not None:
                return ToolOutcome(value=assistant._accepted_response(chosen.id, accepted))
            if chosen.connection_missing or chosen.account_changed:
                return _problem("agent_connection_unavailable", "请先恢复该会话的原生 Agent 连接")
        if args.action == "resume" and not paused:
            return _problem("production_not_paused", "项目未暂停，请查询现有进度")
        if args.action == "start" and sessions:
            return _problem("existing_session", "项目已有会话，请查询状态后选择对应会话推进")
        if args.action != "guide" and any(session.status == "running" for session in sessions):
            return _problem("production_running", "项目已有 Agent 正在执行，稍后查询状态")
        if args.action in ("start", "advance"):
            stats = await services.queue.get_task_stats(project)
            if stats["queued"] or stats["running"]:
                return _problem("production_waiting", "原生队列仍有排队或执行中的任务")
        if paused:
            async with services.sessions() as db:
                await set_production_paused(db, project, False)
        try:
            result = await assistant.send_or_create(
                project, args.instruction or "", session_id=args.session_id, client_key=client_key
            )
        except EngineError, TimeoutError:
            detail = "请查询原会话回执与连接状态，重试时复用同一幂等键"
            if paused:
                detail = "已解除项目暂停，Agent 消息受理待核实。" + detail
            return _problem("agent_acceptance_uncertain", detail)
        return ToolOutcome(value=result)


PRODUCTION_MANAGEMENT_TOOLS = (
    ToolDeclaration(
        name="get_production_status",
        description="读取项目暂停标记、内置会话状态及任务计数。进度、阻塞、费用和交付请结合原生计划、费用与时间线工具。",
        request_model=NoArguments,
        migration=Exempt(reason="迁移失败仍允许查看会话与队列状态"),
        domain_key="production",
        handler=get_production_status,
        read_only=True,
    ),
    ToolDeclaration(
        name="manage_production",
        description=(
            "管理项目的内置 Agent：start 首次开工，advance 推进空闲项目，pause 暂停新的推进，"
            "resume 显式恢复，guide 发送补充要求。已领取并开始执行的任务可收尾；工具返回受理结果。"
        ),
        request_model=ManageProductionRequest,
        migration=Exempt(reason="暂停必须在迁移失败时仍可执行，其他操作由 handler 检查迁移"),
        domain_key="production",
        handler=manage_production,
    ),
)
