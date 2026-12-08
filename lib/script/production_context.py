"""Read the shared creative context from the same artifacts used by native production."""

import json
from collections.abc import AsyncGenerator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from typing import Any

from lib.artifacts.image_reference_snapshot import FrozenImageReferences, freeze_image_references
from lib.artifacts.visual_artifact_provenance import VisualReference, visual_file_digest
from lib.backends.text_backends.base import ImageInput
from lib.episode.episode_ledger import episode_outline_context
from lib.infra.async_thread import run_noninterruptible_sync, run_sync_transaction
from lib.material.work_files import local_work_files
from lib.project.project_manager import ProjectManager
from lib.prompts.prompt_builders_reference import render_episode_direction
from lib.script.script_plan_validation import EpisodePlanSource, read_episode_plan_source
from lib.script.script_review import content_fingerprint_of_data
from lib.script.storyboard_sequence import segment_storyboard_plan_text
from lib.speech.speech_rate import SPEECH_RATE_FIELD, project_speech_rate_override


@dataclass(frozen=True, slots=True)
class ContextBuilder:
    source: EpisodePlanSource
    outline: dict[str, Any] | None
    direction: dict[str, Any] | None
    episode: int
    project_details: dict[str, Any]
    previous_handoff: tuple[str, str] | None = None

    @classmethod
    def build(
        cls,
        project_path: Path,
        project: dict[str, Any],
        episode: int,
        script: dict[str, Any],
        *,
        source: EpisodePlanSource | None = None,
    ) -> "ContextBuilder":
        source = source if source is not None else read_episode_plan_source(project_path, project, episode)
        if source.problem:
            raise source.problem
        outline, _ = episode_outline_context(project, episode)
        details = {
            key: project[key]
            for key in ("overview", "style", "style_description", "source_language", SPEECH_RATE_FIELD)
            if project.get(key)
        }
        previous_handoff = None
        episodes = project.get("episodes", [])
        for prior, current in pairwise(episodes):
            if current.get("episode") != episode:
                continue
            filename = prior.get("script_file")
            if not filename:
                break
            manager = ProjectManager.for_project_dir(project_path)
            try:
                prior_script = manager.load_script_readonly(project_path.name, Path(filename).name)
            except FileNotFoundError:
                break
            units = prior_script.get("video_units") or []
            if units:
                closing = segment_storyboard_plan_text(units[-1])
                for line in reversed(closing.splitlines()):
                    if line.startswith(("段末交接：", "Total duration and ending:")):
                        previous_handoff = (filename, line)
                        break
            break
        return cls(source, outline, script.get("direction"), episode, details, previous_handoff)

    def render_previous_handoff(self) -> str:
        if self.previous_handoff is None:
            return ""
        filename, text = self.previous_handoff
        return (
            f"上一集已定稿的计划末态（{filename}）：\n{text}\n"
            "核对时间、地点、角色已知信息和持物状态。仅在原文连续时接起动作，明确有依据的转场。"
        )

    def render(self, *, include_project: bool = False, include_director_shots: bool = True) -> str:
        blocks = []
        if include_project and self.project_details:
            blocks.append("作品概要、世界观和视觉风格：\n" + json.dumps(self.project_details, ensure_ascii=False))
        if self.outline:
            blocks.append("已确认的分集规划：\n" + json.dumps(self.outline, ensure_ascii=False))
        if previous := self.render_previous_handoff():
            blocks.append(previous)
        if self.direction:
            title = "已确认的整集导演设计与镜序" if include_director_shots else "已确认的整集叙事弧线、场次与镜号范围"
            direction = render_episode_direction(
                self.direction,
                include_shots=include_director_shots,
                source_language=self.project_details.get("source_language"),
                speech_rate_override=project_speech_rate_override(self.project_details),
            )
            blocks.append(f"{title}：\n{direction}")
        if self.source.text:
            blocks.append(f"本集完整原文（{self.source.path}，只供剧情与动作校对）：\n{self.source.text}")
        if not blocks:
            return ""
        return (
            "以下依据供只读校对。以当前单元的已确认镜头和逐字台词为执行依据，"
            "使用整集上下文理解本段因果、空间、动作和角色意图。\n\n" + "\n\n".join(blocks)
        )

    def revisions(self) -> dict[str, str]:
        revisions = {}
        if self.project_details:
            revisions["project.json#creative_context"] = content_fingerprint_of_data(self.project_details)
        if self.source.path and self.source.text is not None:
            revisions[self.source.path] = content_fingerprint_of_data(self.source.text)
        if self.outline:
            revisions[f"project.json#episodes/{self.episode}/outline"] = content_fingerprint_of_data(self.outline)
        if self.direction:
            revisions[f"episode/{self.episode}/confirmed_direction"] = content_fingerprint_of_data(self.direction)
        if self.previous_handoff:
            filename, text = self.previous_handoff
            revisions[f"{filename}#closing_state"] = content_fingerprint_of_data(text)
        return revisions


@asynccontextmanager
async def context_images(
    project_path: Path, labeled: Sequence[tuple[str, Path]]
) -> AsyncGenerator[tuple[list[ImageInput], dict[str, str]]]:
    if not labeled:
        yield [], {}
        return
    frozen: list[FrozenImageReferences] = []
    paths = [path for _, path in labeled]

    def freeze() -> None:
        frozen.append(freeze_image_references(paths, [VisualReference(path, label) for label, path in labeled]))

    def recheck() -> None:
        for path, snapshot in zip(paths, frozen[0].visual_references, strict=True):
            if visual_file_digest(path) != snapshot.content_digest:
                raise ValueError(f"参考图 {path.name} 已变化，请重试当前阶段")

    try:
        async with local_work_files(project_path, paths):
            await run_sync_transaction(freeze)
            visuals = frozen[0].visual_references
            revisions = {
                f"图 {index} · {visual.role} · {path.name}": visual.content_digest
                for index, (path, visual) in enumerate(zip(paths, visuals, strict=True), 1)
                if visual.content_digest is not None
            }
            yield [ImageInput(path=visual.path) for visual in visuals], revisions
            await run_noninterruptible_sync(recheck)
    finally:
        if frozen:
            await run_noninterruptible_sync(frozen[0].cleanup)
