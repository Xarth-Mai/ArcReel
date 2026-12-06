"""Review an actual Segment storyboard against the director plan and visual evidence."""

from contextlib import nullcontext
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from lib.artifacts.visual_artifact_provenance import VisualReference
from lib.backends.providers import CallPurpose
from lib.backends.text_backends.base import TextCapability, TextGenerationRequest, TextTaskType
from lib.backends.text_backends.streaming import TextTaskContext, bind_text_task
from lib.backends.text_generator import TextGenerator
from lib.db.base import DEFAULT_USER_ID
from lib.prompts.prompt_templates.builtin import builtin_templates
from lib.script.production_context import ContextBuilder, context_images


class StoryboardCellReview(BaseModel):
    shot: int = Field(ge=1)
    verdict: Literal["pass", "repair", "non_blocking", "static_unverifiable"]
    expected: str = Field(min_length=1)
    observed: str = Field(min_length=1)
    reason: str = ""
    correction: str = ""
    repair_stage: Literal["storyboard", "script", "assets"] = "storyboard"

    @model_validator(mode="after")
    def require_actionable_findings(self) -> "StoryboardCellReview":
        if self.verdict != "pass" and not self.reason.strip():
            raise ValueError("Unresolved storyboard observations require a reason")
        if self.verdict == "repair" and not self.correction.strip():
            raise ValueError("Storyboard repairs require a concrete correction")
        return self


class StoryboardReview(BaseModel):
    cells: list[StoryboardCellReview]

    def corrections(self) -> tuple[str, ...]:
        return tuple(f"Shot {cell.shot}: {cell.correction}" for cell in self.cells if cell.verdict == "repair")


async def review_segment_storyboard(
    *,
    project_path: Path,
    plan: str,
    shot_count: int,
    board: Path,
    assets: tuple[VisualReference, ...],
    context: ContextBuilder | None = None,
    neighbors: tuple[tuple[str, Path], ...] = (),
    prior_board: Path | None = None,
    preserved_shots: tuple[int, ...] = (),
    user_id: str = DEFAULT_USER_ID,
    task_id: str | None = None,
    text: TextGenerator | None = None,
) -> StoryboardReview:
    if text is None:
        text = await storyboard_review_generator(project_path.name, user_id)
    labeled = [
        ("当前候选整板", board),
        *((f"参考资产 {asset.logical_id or asset.role}", asset.path) for asset in assets),
        *neighbors,
    ]
    if prior_board is not None and preserved_shots:
        retained = "、".join(map(str, preserved_shots))
        labeled.append((f"第一轮整板（第 {retained} 格应保留）", prior_board))
    prompt = builtin_templates.render(
        "text/segment_storyboard_review",
        plan=plan,
        shot_count=shot_count,
        image_manifest="\n".join(f"图 {index}：{label}" for index, (label, _) in enumerate(labeled, 1)),
    )
    if context and (creative_context := context.render(include_project=True, include_director_shots=False)):
        prompt += "\n\n# 本集创作依据\n" + creative_context
    task_scope = bind_text_task(TextTaskContext(task_id, "storyboard_review")) if task_id else nullcontext()
    async with context_images(project_path, labeled) as (images, visual_revisions):
        revisions = context.revisions() if context else {}
        with task_scope:
            result = await text.generate(
                TextGenerationRequest(
                    prompt=prompt,
                    response_schema=StoryboardReview,
                    images=images,
                    context_revisions={**revisions, **visual_revisions},
                ),
                project_path.name,
                require_complete=True,
            )
    review = StoryboardReview.model_validate_json(result.text)
    if [cell.shot for cell in review.cells] != list(range(1, shot_count + 1)):
        raise ValueError("故事板审查未按镜号完整返回逐格结果")
    return review


async def storyboard_review_generator(project_name: str, user_id: str) -> TextGenerator:
    text = await TextGenerator.create(
        TextTaskType.STYLE_ANALYSIS, project_name, purpose=CallPurpose.GENERATION_TASK, user_id=user_id
    )
    if TextCapability.VISION not in text.backend.capabilities:
        raise ValueError("故事板审查需要支持图片输入的文本模型")
    return text
