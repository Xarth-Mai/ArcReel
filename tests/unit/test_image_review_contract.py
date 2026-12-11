"""资产图与分镜图的审核检查点：skill 与评审细则里的机器契约须与代码真相源一致。"""

from pathlib import Path

import pytest

from server.mcp.session_mcp import REVIEW_ROLE_TOOL_IDS
from server.services.media.image_review import InspectImagesResult, inspect_images_projection

REPO = Path(__file__).resolve().parents[2]
PROFILE = REPO / "agent_runtime_profile"
IMAGE_REVIEW_REFERENCE = PROFILE / ".agents/skills/generate-assets/references/image-review.md"
CHECKPOINTS = {"generate-assets": "Review assets", "generate-storyboard": "Review images"}


def _section(text: str, heading: str) -> str:
    """取一个 ``##`` 节的正文，到下一个 ``##`` 为止。"""

    start = text.index(f"## {heading}\n")
    end = text.find("\n## ", start + 1)
    return text[start : end if end != -1 else len(text)]


def test_review_role_allows_inspect_images_and_rubric_pages_through_results() -> None:
    """inspect_images 属于只读 review 角色工具，细则须要求按 next_offset 续拉。"""
    assert "inspect_images" in REVIEW_ROLE_TOOL_IDS
    projection = inspect_images_projection(
        InspectImagesResult(resource_type="character", images=(), total=2, offset=0, limit=1)
    )
    reference = IMAGE_REVIEW_REFERENCE.read_text(encoding="utf-8")
    for key in ("has_more", "next_offset"):
        assert key in projection["inspect_images"]["pagination"], key
        assert f"`pagination.{key}`" in reference, key


@pytest.mark.parametrize("skill", ["generate-assets", "generate-storyboard"])
def test_generation_checkpoint_dispatches_the_reviewer_and_respects_repair_authorization(skill: str) -> None:
    text = (PROFILE / ".agents/skills" / skill / "SKILL.md").read_text(encoding="utf-8")
    checkpoint = _section(text, CHECKPOINTS[skill])
    assert 'delegate_task(role="review")' in checkpoint
    assert "authoriz" in checkpoint
    assert "AskUserQuestion" in checkpoint


def test_workflow_preserves_native_review_for_assets_and_conventional_boards() -> None:
    text = (PROFILE / ".agents/skills/video-workflow/SKILL.md").read_text(encoding="utf-8")
    stage = _section(text, "Generate assets and boards")
    assert "../generate-assets/SKILL.md#review-assets" in stage
    assert "Conventional boards use read-only image review" in stage
    assert "Segment boards proceed when the full image is saved" in stage
