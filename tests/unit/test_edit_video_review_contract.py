"""edit-video 的审阅—交付—验收链路：skill 与审片子智能体里写死的机器契约须与代码真相源一致。

这些写法是 Agent 照抄的契约：链接格式由前端解析、子智能体名由访问策略按名约束、工具参数由请求模型校验，
任一处改了而 .md 没跟上，Agent 生成的链接点不开、子智能体失去只读约束，或提交被参数校验拒绝。
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from server.media_tools.narration_audio import GenerateNarrationAudioRequest
from server.media_tools.videos import GenerateVideosRequest
from server.session_mcp import REVIEW_ROLE_TOOL_IDS

REPO = Path(__file__).resolve().parents[2]
SKILL = REPO / "agent_runtime_profile/.claude/skills/edit-video/SKILL.md"
REVIEWER = REPO / "agent_runtime_profile/.claude/agents/review-footage.md"
FOOTAGE_REVIEW_REFERENCE = REPO / "agent_runtime_profile/.claude/skills/edit-video/references/footage-review.md"
APP_LINK = REPO / "frontend/src/utils/app-link.ts"

_LINK_TEMPLATE = re.compile(r"`(/app/projects/\{[^}]+\}/episodes/[^`]+)`")


def _section(text: str, heading: str) -> str:
    """取一个 ``##`` 节的正文，到下一个 ``##`` 为止。"""

    start = text.index(f"## {heading}\n")
    end = text.find("\n## ", start + 1)
    return text[start : end if end != -1 else len(text)]


def _frontmatter(path: Path) -> dict[str, object]:
    _, frontmatter, _ = path.read_text(encoding="utf-8").split("---", 2)
    return yaml.safe_load(frontmatter)


def test_review_footage_definition_grants_only_read_and_review_role_tools() -> None:
    """frontmatter 仅声明只读内置工具与 review 角色 MCP 工具；不越界暴露写入工具。"""

    meta = _frontmatter(REVIEWER)
    tools = {tool.strip() for tool in str(meta["tools"]).split(",")}
    mcp_tools = {t.removeprefix("mcp__arcreel__") for t in tools if t.startswith("mcp__arcreel__")}
    builtin_tools = {t for t in tools if not t.startswith("mcp__arcreel__")}

    assert meta["name"] == "review-footage"
    assert builtin_tools == {"Read", "Glob", "Grep"}
    assert mcp_tools == {"inspect_video_units"}
    assert mcp_tools <= REVIEW_ROLE_TOOL_IDS
    assert ".claude/skills/edit-video/references/footage-review.md" in REVIEWER.read_text(encoding="utf-8")
    assert FOOTAGE_REVIEW_REFERENCE.is_file()


def test_edit_video_dispatches_the_reviewer_by_its_defined_name() -> None:
    skill = SKILL.read_text(encoding="utf-8")
    name = str(_frontmatter(REVIEWER)["name"])

    assert f"`{name}`" in skill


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
