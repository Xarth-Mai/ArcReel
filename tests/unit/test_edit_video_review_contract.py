"""edit-video 的审阅—交付—验收链路：skill 与审片细则里写死的机器契约须与代码真相源一致。"""

import re
from pathlib import Path

from server.mcp.session_mcp import REVIEW_ROLE_TOOL_IDS
from server.services.media.narration_audio import GenerateNarrationAudioRequest
from server.services.media.videos import GenerateVideosRequest

REPO = Path(__file__).resolve().parents[2]
SKILL = REPO / "agent_runtime_profile/.agents/skills/edit-video/SKILL.md"
FOOTAGE_REVIEW_REFERENCE = REPO / "agent_runtime_profile/.agents/skills/edit-video/references/footage-review.md"
APP_LINK = REPO / "frontend/src/utils/app-link.ts"

_LINK_TEMPLATE = re.compile(r"`(/app/projects/\{[^}]+\}/episodes/[^`]+)`")


def _section(text: str, heading: str) -> str:
    """取一个 ``##`` 节的正文，到下一个 ``##`` 为止。"""

    start = text.index(f"## {heading}\n")
    end = text.find("\n## ", start + 1)
    return text[start : end if end != -1 else len(text)]


def test_review_footage_uses_read_only_review_role_and_rubric_exists() -> None:
    assert "inspect_video_units" in REVIEW_ROLE_TOOL_IDS
    assert FOOTAGE_REVIEW_REFERENCE.is_file()


def test_edit_video_dispatches_review_role_for_footage_review() -> None:
    skill = SKILL.read_text(encoding="utf-8")

    assert 'delegate_task(role="review")' in skill


def test_jump_links_in_the_delivery_use_the_formats_the_app_parses() -> None:
    def formats(text: str) -> set[str]:
        return {re.sub(r"\{[^}]+\}", "value", path) for path in _LINK_TEMPLATE.findall(text)}

    app_formats = formats(APP_LINK.read_text(encoding="utf-8"))
    assert len(app_formats) == 2
    assert formats(SKILL.read_text(encoding="utf-8")) == app_formats


def test_paid_changes_retain_quotes_confirmations_and_native_parameters() -> None:
    skill = SKILL.read_text(encoding="utf-8")
    repair = _section(skill, "Repair and versions")
    assert "`AskUserQuestion`" in repair
    assert "`multiSelect: true`" in repair

    preview = next(line for line in repair.splitlines() if "`preview: true`" in line)
    assert "`generate_videos`" in preview
    assert "cost" in preview
    assert {"preview", "target", "force", "confirmed_request_durations"} <= set(GenerateVideosRequest.model_fields)
    assert "`force: true`" in repair
    assert "`confirmed_request_durations`" in repair
    assert "segment_ids" in GenerateNarrationAudioRequest.model_fields
    assert "`generate_narration_audio`" in repair
    assert "`segment_ids`" in repair
