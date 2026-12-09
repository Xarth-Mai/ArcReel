"""Async current-state adapter for the side-effect-free workflow planner."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from lib.artifacts.artifact_currency import ArtifactCurrencyResolver
from lib.catalog.errors import ModelNotInCatalogError
from lib.config.resolver import ConfigResolver
from lib.db import async_session_factory
from lib.db.base import DEFAULT_USER_ID
from lib.episode.episode_ids import episode_resource_id
from lib.generation.generation_queue import GenerationQueue, get_generation_queue
from lib.generation.generation_queue_client import get_active_tasks_for_resources
from lib.generation.generation_result import (
    GenerationProblem,
    GenerationSelectionMode,
    migration_problem,
    provider_checkpoint_from_task,
    select_generation_targets,
)
from lib.infra.api_errors import UnprocessableError
from lib.project.asset_derivatives import DERIVATIVE_TASK_TYPE, is_derivative_artifact_id, split_derivative_artifact_id
from lib.project.asset_types import ASSET_SPECS
from lib.project.project_manager import ProjectManager, get_project_manager
from lib.project.project_migration_failure import (
    MIGRATION_FAILURE_CODE,
    MigrationFailureRecord,
    load_migration_failure,
)
from lib.script.grid.grid_manager import GridManager
from lib.script.reference_video.request_projection import ReferenceRequestOptions
from lib.script.script_batch_edit import script_revision
from lib.script.script_skeleton import ensure_route_skeleton, resolve_kind_items
from lib.speech.narration_config import USE_TTS, NarrationConfigError, project_narration_delivery, tts_group_fields
from lib.speech.narration_delivery import character_tts_claim, character_tts_settings
from lib.speech.speech_composition import admit_script_unit
from lib.workflow.operation_admission import AdmissionState
from lib.workflow.workflow_plan import (
    EPISODE_PLANNING_SLOTS,
    WorkflowPlan,
    WorkflowPlanRequest,
    WorkflowProviderCheckpoint,
    WorkflowTaskObservation,
    build_workflow_plan,
    workflow_problem,
)
from lib.workflow.workflow_state import (
    WorkflowActionType,
    WorkflowBlocker,
    WorkflowNextAction,
    WorkflowRead,
    WorkflowStateService,
    WorkflowStatus,
    WorkflowStatusRead,
)
from server.services.admission.image_references import reference_image_limit
from server.services.admission.narration import narration_candidates
from server.services.admission.storyboard_batch import plan_storyboard_image_batch
from server.services.admission.video_batch_admission import (
    admit_reference_video_batch,
    admit_storyboard_video_request,
    artifact_state_tickets,
    build_storyboard_video_specs,
    reference_unit_task_spec,
    resolve_reference_batch_targets,
    resolve_voice_context,
    screen_script_entries,
    speech_admission_problems,
)
from server.services.project.coalesce import RequestCoalescer, application_reads

DEFAULT_WORKFLOW_CONFIG = ConfigResolver(async_session_factory)


@dataclass(frozen=True, slots=True)
class _ScriptFacts:
    project: dict[str, Any]
    project_path: Path
    script: dict[str, Any]
    script_file: str
    kind: str
    id_field: str
    items: tuple[dict[str, Any], ...]
    revision: str
    currency: ArtifactCurrencyResolver | None


class WorkflowPlanner:
    """Compose durable workflow status with transient request and queue facts."""

    def __init__(self, project_manager: ProjectManager, reads: RequestCoalescer | None = None):
        self._reads = reads or application_reads.get() or RequestCoalescer()
        self._pm = project_manager

    async def get_plan(
        self,
        project_name: str,
        request: WorkflowPlanRequest,
        *,
        user_id: str = DEFAULT_USER_ID,
        queue: GenerationQueue | None = None,
        config_resolver: ConfigResolver | None = None,
    ) -> WorkflowPlan:
        return (
            await self.read_plan(project_name, request, user_id=user_id, queue=queue, config_resolver=config_resolver)
        ).value

    async def read_plan(
        self,
        project_name: str,
        request: WorkflowPlanRequest,
        *,
        user_id: str = DEFAULT_USER_ID,
        visibility: str = "admin",
        queue: GenerationQueue | None = None,
        config_resolver: ConfigResolver | None = None,
    ) -> WorkflowRead[WorkflowPlan]:
        queue = queue or get_generation_queue()
        config_resolver = config_resolver or DEFAULT_WORKFLOW_CONFIG
        key = (
            "workflow-plan-v3",
            id(self._pm),
            project_name,
            user_id,
            visibility,
            request.episode_id,
            request.rolling,
            tuple(sorted(request.confirmed_request_durations.items())),
            id(queue),
            id(config_resolver),
        )
        return await self._reads.run(key, lambda: self._compute(project_name, request, user_id, queue, config_resolver))

    async def _compute(
        self,
        project_name: str,
        request: WorkflowPlanRequest,
        user_id: str,
        queue: GenerationQueue,
        config_resolver: ConfigResolver,
    ) -> WorkflowRead[WorkflowPlan]:
        read = await asyncio.to_thread(WorkflowStateService(self._pm).read_status, project_name, request.episode_id)
        status = read.value
        blocked = next((b for b in status.blockers if b.code == MIGRATION_FAILURE_CODE), None)
        if blocked is not None:
            plan = build_workflow_plan(
                status,
                project_problems=[await self._migration_problem(project_name, blocked)],
                script_revision=None,
                task_observations=[],
                admission=None,
            )
            return WorkflowRead(plan, read.project, load_error=read.load_error)
        facts = await asyncio.to_thread(self._script_facts, project_name, read)
        structure_problems = self._structure_problems(facts)
        tasks = await self._active_tasks(project_name, status, facts, user_id=user_id, queue=queue)
        admission = None
        rolling_actions: list[WorkflowNextAction] = []
        narration_ids: list[str] = []
        rolling = request.rolling and not status.blockers
        local_structure_ids = {workflow_problem(problem).unit_id for problem in structure_problems}
        if facts is not None and (not structure_problems or (rolling and None not in local_structure_ids)):
            if status.next_action.type == WorkflowActionType.GENERATE_VIDEOS or (
                rolling
                and status.artifacts["videos"].get("missing_ids")
                and status.content is not None
                and not status.content.episode_plan_stale
                and status.next_action.type != WorkflowActionType.CONFIRM_SCRIPT_PLAN
            ):
                admission = await self._video_admission(
                    project_name,
                    status,
                    facts,
                    request,
                    in_flight=_in_flight_video_units(tasks),
                    user_id=user_id,
                    queue=queue,
                    config_resolver=config_resolver,
                )
            if rolling:
                rolling_actions = await self._rolling_actions(
                    project_name, status, facts, tasks, admission, local_structure_ids
                )
                if (
                    status.target is not None
                    and status.content is not None
                    and not status.content.episode_plan_stale
                    and status.next_action.type != WorkflowActionType.CONFIRM_SCRIPT_PLAN
                ):
                    narration_ids = await self._ready_narration(
                        project_name, status.target.episode, facts, queue, config_resolver, user_id
                    )
        elif (
            rolling
            and not tasks
            and not structure_problems
            and status.next_action.type not in {WorkflowActionType.NONE, WorkflowActionType.WAIT_FOR_TASK}
        ):
            rolling_actions.append(status.next_action)
        plan = build_workflow_plan(
            status,
            structure_problems=structure_problems,
            script_revision=facts.revision if facts is not None else None,
            task_observations=tasks,
            admission=admission,
            rolling_actions=rolling_actions,
            ready_narration_ids=narration_ids,
        )

        return WorkflowRead(plan, read.project, load_error=read.load_error)

    @staticmethod
    async def _rolling_actions(
        project_name: str,
        status: WorkflowStatus,
        facts: _ScriptFacts,
        tasks: list[WorkflowTaskObservation],
        admission: dict[str, Any] | None,
        invalid_unit_ids: set[str | None],
    ) -> list[WorkflowNextAction]:
        target, content = status.target, status.content
        if target is None or content is None or content.episode_plan_stale:
            return []
        episode_args = {"episode_id": target.episode}
        active_by_type = {(task.task_type, task.unit_id) for task in tasks}
        actions: list[WorkflowNextAction] = []

        def add(action: WorkflowActionType, ids: list[str], reason: str, **args: Any) -> None:
            actions.append(
                WorkflowNextAction(type=action, args={**episode_args, **args}, requested_ids=ids, reason=reason)
            )

        if status.next_action.type == WorkflowActionType.CONFIRM_SCRIPT_PLAN:
            return [status.next_action]
        if status.next_action.type == WorkflowActionType.GENERATE_ASSET_SHEETS:
            active_assets = {
                unit
                for task_type, unit in active_by_type
                if task_type in ASSET_SPECS or task_type == DERIVATIVE_TASK_TYPE
            }
            ids = [unit for unit in status.next_action.requested_ids if unit not in active_assets]
            if ids:
                add(WorkflowActionType.GENERATE_ASSET_SHEETS, ids, "Referenced sheets are missing.")
        if (
            content.pending_authoring_ids
            and ("text_episode_script", episode_resource_id(target.episode)) not in active_by_type
        ):
            add(
                WorkflowActionType.AUTHOR_PROMPTS, content.pending_authoring_ids, "Formal units need execution prompts."
            )
        missing_boards = [
            unit for unit in status.artifacts["storyboards"].get("missing_ids", []) if unit not in invalid_unit_ids
        ]
        if (
            missing_boards
            and facts.currency is not None
            and (status.project.generation_mode == "reference_video" or not status.project.grid_storyboard)
        ):
            limit = await reference_image_limit(project_name, facts.project, facts.project_path)
            boards = await asyncio.to_thread(
                plan_storyboard_image_batch,
                project=facts.project,
                script=facts.script,
                script_file=facts.script_file,
                episode=target.episode,
                resolver=facts.currency,
                project_path=facts.project_path,
                image_limit=limit,
                active_ids=frozenset(unit for kind, unit in active_by_type if kind == "storyboard"),
                requested_ids=missing_boards,
                reuse_existing=True,
            )
            if boards.new_task_ids:
                add(
                    WorkflowActionType.GENERATE_STORYBOARDS,
                    boards.new_task_ids,
                    "Storyboard inputs are ready.",
                    reuse_existing=True,
                )
        if admission and admission["decision"] == "admitted":
            video_ids = [
                unit["unit_id"]
                for unit in admission["units"]
                if unit["admitted"] and unit["unit_id"] not in invalid_unit_ids
            ]
            if video_ids:
                add(
                    WorkflowActionType.GENERATE_VIDEOS,
                    video_ids,
                    "Video inputs passed request preflight. Submit the reviewed units only.",
                    ready_only=True,
                )
        edit = status.operations.get(WorkflowActionType.CREATE_EDIT_TIMELINE)
        if (
            edit
            and edit.state is AdmissionState.ADMITTED
            and not status.artifacts.get("edit_timelines", {}).get("timeline_ids")
        ):
            add(WorkflowActionType.CREATE_EDIT_TIMELINE, [], "At least one video is available for an assembly.")
        if not tasks and status.next_action.type in {
            WorkflowActionType.GENERATE_GRID,
            WorkflowActionType.REPAIR_VIDEO_UNITS,
        }:
            actions.append(status.next_action)
        return actions

    @staticmethod
    async def _ready_narration(
        project_name: str,
        episode: int,
        facts: _ScriptFacts,
        queue: GenerationQueue,
        config_resolver: ConfigResolver,
        user_id: str,
    ) -> list[str]:
        if facts.currency is None or project_narration_delivery(facts.project) != USE_TTS:
            return []
        candidates, _ = narration_candidates(facts.items, facts.id_field, facts.kind, episode=episode, explicit=False)
        selection = await asyncio.to_thread(
            select_generation_targets, candidates=candidates, requested_ids=None, resolver=facts.currency
        )
        items_by_id = {item.get(facts.id_field): item for item in facts.items}
        ids = []
        for state in selection.targets:
            try:
                preparation = admit_script_unit(facts.kind, items_by_id[state.unit_id]).preparation
                settings = character_tts_settings(facts.project, preparation)
                await asyncio.to_thread(character_tts_claim, facts.project_path, facts.project, preparation)
                await config_resolver.resolve_tts_synthesis_settings({**facts.project, **tts_group_fields(settings)})
            except (NarrationConfigError, ModelNotInCatalogError, UnprocessableError):
                continue
            ids.append(state.unit_id)
        if not ids:
            return []
        active = await get_active_tasks_for_resources(
            project_name=project_name,
            task_type="tts",
            resource_ids=ids,
            script_file=facts.script_file,
            user_id=user_id,
            queue=queue,
        )
        busy = {task.get("resource_id") for task in active}
        return [unit for unit in ids if unit not in busy]

    async def _migration_problem(self, project_name: str, blocker: WorkflowBlocker) -> GenerationProblem:
        """Re-read the verdict for the structured locations the blocker cannot carry.

        The blocker already holds the code and the reason; only the record names
        the offending episode and file. A verdict cleared between the two reads
        means a concurrent retry succeeded — the plan still reports the blocker
        it was built from, just without the per-location detail.
        """

        failure = await asyncio.to_thread(lambda: load_migration_failure(self._pm.get_project_path(project_name)))
        if failure is None:
            failure = MigrationFailureRecord(schema_version=-1, failed_at="", reason=blocker.reason)
        return migration_problem(failure)

    def _script_facts(self, project_name: str, read: WorkflowStatusRead) -> _ScriptFacts | None:
        status = read.value
        target = status.target
        script_state = status.artifacts.get("script", {}).get("state")
        if target is None or script_state not in {"current", "stale"}:
            return None

        project = read.project
        script = read.script
        assert script is not None
        kind = ensure_route_skeleton(
            script,
            status.project.content_mode,
            status.project.generation_mode,
        )
        raw_items, id_field, _kind = resolve_kind_items(script, kind=kind)
        if not isinstance(raw_items, list) or not all(isinstance(item, dict) for item in raw_items):
            raise ValueError(f"{kind} must be an array of objects")
        return _ScriptFacts(
            project=project,
            project_path=self._pm.get_project_path(project_name),
            script=script,
            script_file=target.script_filename,
            kind=kind,
            id_field=id_field,
            items=tuple(raw_items),
            revision=script_revision(script),
            currency=read.currency,
        )

    @staticmethod
    def _structure_problems(facts: _ScriptFacts | None) -> list[GenerationProblem]:
        if facts is None:
            return []
        problems = []
        for item in facts.items:
            admission = admit_script_unit(facts.kind, item)
            problems.extend(speech_admission_problems(admission))
        return problems

    @staticmethod
    async def _active_tasks(
        project_name: str,
        status: WorkflowStatus,
        facts: _ScriptFacts | None,
        *,
        user_id: str,
        queue: GenerationQueue,
    ) -> list[WorkflowTaskObservation]:
        rows: list[dict[str, Any]] = []
        text_queries: list[tuple[str, list[str]]] = (
            [("text_episode_plan", list(EPISODE_PLANNING_SLOTS))] if status.project.content_mode != "ad" else []
        )
        if status.target is not None:
            episode_ids = [episode_resource_id(status.target.episode)]
            text_queries.append(("text_episode_script", episode_ids))
            if status.project.content_mode != "ad":
                script_plan_type = (
                    "text_reference_script_plan"
                    if status.project.generation_mode == "reference_video"
                    else f"text_{status.project.content_mode}_script_plan"
                )
                text_queries.append((script_plan_type, episode_ids))
        for task_type, resource_ids in text_queries:
            rows.extend(
                await get_active_tasks_for_resources(
                    project_name=project_name,
                    task_type=task_type,
                    resource_ids=resource_ids,
                    user_id=user_id,
                    queue=queue,
                )
            )

        if facts is not None:
            asset_tasks: dict[str, list[str]] = {}
            planned_asset_ids = (
                set(status.next_action.requested_ids)
                if status.next_action.type is WorkflowActionType.GENERATE_ASSET_SHEETS
                else set()
            )
            for asset_type, collection in status.artifacts["asset_sheets"].items():
                for field in ("current_ids", "missing_ids", "stale_ids"):
                    for name in collection.get(field, []):
                        task_type = DERIVATIVE_TASK_TYPE if is_derivative_artifact_id(name) else asset_type
                        asset_tasks.setdefault(task_type, []).append(name)
                        if is_derivative_artifact_id(name):
                            owner, _ = split_derivative_artifact_id(name)
                            if owner in planned_asset_ids and owner not in asset_tasks.get(asset_type, []):
                                asset_tasks.setdefault(asset_type, []).append(owner)
            for task_type, resource_ids in asset_tasks.items():
                rows.extend(
                    await get_active_tasks_for_resources(
                        project_name=project_name,
                        task_type=task_type,
                        resource_ids=resource_ids,
                        user_id=user_id,
                        queue=queue,
                    )
                )
            id_field = facts.id_field
            unit_ids = [
                str(item[id_field])
                for item in facts.items
                if isinstance(item.get(id_field), str) and str(item[id_field])
            ]
            task_types = ["reference_video" if status.project.generation_mode == "reference_video" else "video"]
            if status.project.generation_mode == "reference_video" and status.project.grid_storyboard:
                task_types.append("storyboard")
            if status.project.generation_mode == "storyboard":
                if status.project.grid_storyboard:
                    grids_dir = facts.project_path / "grids"
                    grids = await asyncio.to_thread(
                        lambda: GridManager(facts.project_path).list_all() if grids_dir.is_dir() else []
                    )
                    unit_id_set = set(unit_ids)
                    grid_ids = [
                        grid.id
                        for grid in grids
                        if grid.script_file == facts.script_file and set(grid.scene_ids) & unit_id_set
                    ]
                    if grid_ids:
                        rows.extend(
                            await get_active_tasks_for_resources(
                                project_name=project_name,
                                task_type="grid",
                                resource_ids=grid_ids,
                                script_file=facts.script_file,
                                user_id=user_id,
                                queue=queue,
                            )
                        )
                else:
                    task_types.append("storyboard")
            for task_type in task_types:
                rows.extend(
                    await get_active_tasks_for_resources(
                        project_name=project_name,
                        task_type=task_type,
                        resource_ids=unit_ids,
                        script_file=facts.script_file,
                        user_id=user_id,
                        queue=queue,
                    )
                )
        seen: set[str] = set()
        observations: list[WorkflowTaskObservation] = []
        for task in rows:
            task_id = str(task.get("task_id") or "")
            if not task_id or task_id in seen:
                continue
            seen.add(task_id)
            checkpoint = provider_checkpoint_from_task(task)
            observations.append(
                WorkflowTaskObservation(
                    unit_id=str(task.get("resource_id") or ""),
                    task_id=task_id,
                    batch_id=str(task["batch_id"]) if task.get("batch_id") is not None else None,
                    task_type=str(task.get("task_type") or ""),
                    status=str(task.get("status") or ""),
                    provider_checkpoint=(
                        WorkflowProviderCheckpoint(submitted=checkpoint.submitted) if checkpoint is not None else None
                    ),
                )
            )
        return observations

    @staticmethod
    async def _video_admission(
        project_name: str,
        status: WorkflowStatus,
        facts: _ScriptFacts,
        request: WorkflowPlanRequest,
        *,
        in_flight: frozenset[str],
        user_id: str,
        queue: GenerationQueue,
        config_resolver: ConfigResolver | None,
    ) -> dict[str, Any] | None:
        """预告这一批真提交时的准入结论；正在生成的单元与 Web 批量入口一样不算目标，不作为在途冲突报出。"""

        if status.project.generation_mode == "reference_video":
            units = facts.script.get("video_units")
            if isinstance(units, list):
                units = [unit for unit in units if not (isinstance(unit, dict) and unit.get("unit_id") in in_flight)]
            screened, malformed = screen_script_entries(units, requested_ids=None)
            targets, selection, _states = await asyncio.to_thread(
                resolve_reference_batch_targets,
                units=screened,
                requested_ids=None,
                project=facts.project,
                project_path=facts.project_path,
                episode=status.target.episode if status.target is not None else 1,
                resolver=facts.currency,
            )
            extra = [*malformed, *artifact_state_tickets(selection.unavailable)]
            admission = await admit_reference_video_batch(
                project_name=project_name,
                project=facts.project,
                project_path=facts.project_path,
                script=facts.script,
                script_file=facts.script_file,
                units=targets,
                currency_resolver=facts.currency,
                request_options=ReferenceRequestOptions(),
                operation=WorkflowActionType.GENERATE_VIDEOS,
                selection=selection.mode,
                confirmed_request_durations=request.confirmed_request_durations,
                spec_check=lambda unit: reference_unit_task_spec(unit, facts.script_file),
                extra_tickets=extra,
                user_id=user_id,
                queue=queue,
                config_resolver=config_resolver,
            )
            if request.rolling:
                admission = replace(admission, defer_unit_failures=True)
            return admission.to_payload()

        video_ids = (
            status.artifacts["videos"].get("missing_ids", []) if request.rolling else status.next_action.requested_ids
        )
        requested = set(video_ids) - in_flight
        if not requested:
            return None
        id_field = facts.id_field
        items = [
            item for item in facts.items if isinstance(item.get(id_field), str) and str(item[id_field]) in requested
        ]
        voice_characters = await resolve_voice_context(facts.project, status.project.content_mode)
        specs, refused = await asyncio.to_thread(
            build_storyboard_video_specs,
            items=items,
            id_field=id_field,
            content_mode=status.project.content_mode,
            skeleton_kind=facts.kind,
            script_filename=facts.script_file,
            project_dir=facts.project_path,
            skip_ids=None,
            project=facts.project,
            episode=status.target.episode if status.target is not None else 1,
            voice_characters=voice_characters,
            resolver=facts.currency,
        )
        admission = await admit_storyboard_video_request(
            project_name=project_name,
            project=facts.project,
            script_file=facts.script_file,
            items=items,
            id_field=id_field,
            specs=specs,
            operation=WorkflowActionType.GENERATE_VIDEOS,
            selection=GenerationSelectionMode.MISSING_ONLY,
            extra_tickets=refused,
            user_id=user_id,
            queue=queue,
            config_resolver=config_resolver,
        )
        if request.rolling:
            admission = replace(admission, defer_unit_failures=True)
        return admission.to_payload()


def _in_flight_video_units(tasks: list[WorkflowTaskObservation]) -> frozenset[str]:
    return frozenset(
        task.unit_id
        for task in tasks
        if task.task_type in {"video", "reference_video"} and task.status in {"queued", "running"}
    )


def get_workflow_planner(
    project_manager: ProjectManager | None = None, reads: RequestCoalescer | None = None
) -> WorkflowPlanner:
    return WorkflowPlanner(project_manager or get_project_manager(), reads)


__all__ = ["WorkflowPlanner", "get_workflow_planner"]
