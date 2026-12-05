"""Review a scene-first direction and apply only independently scoped edits."""

import json
import logging
from collections.abc import Awaitable, Callable, Iterable
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from lib.prompts.prompt_builders_reference import render_episode_direction
from lib.prompts.prompt_templates.builtin import builtin_templates
from lib.script.reference_video.draft_validation import (
    canonicalize_registered_dialogue,
    format_dialogue_line,
    normative_lines,
    render_source_anchor_lines,
    source_anchor_lines,
)
from lib.script.script_models import NarrativeBeat

Generate = Callable[[str, type[BaseModel]], Awaitable[dict[str, Any]]]
logger = logging.getLogger(__name__)


class SourceSpeech(BaseModel):
    model_config = ConfigDict(extra="forbid")

    shot: int = Field(ge=1)
    source_line: int = Field(ge=1)
    speaker: str = Field(description="原话实际说话人，明确内心声用空字符串")
    text: str = Field(min_length=1, description="同一原文行中逐字摘取的确有发声")


class ReviewIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    shots: list[int] = Field(min_length=1)
    problem: str = Field(min_length=1)
    missing_speech: SourceSpeech | None = None
    staging: bool = Field(default=False, description="原场次调度本身与必要镜头有冲突时才授权调整")
    arc: bool = Field(default=False, description="原有整集总述与关键物理或叙事状态直接冲突时才授权调整")


class AuditedBeat(NarrativeBeat):
    source_quote: str = Field(min_length=1, description="原样摘录 source_line 中支持该事实的片段")


class DirectionReview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    coverage: list[AuditedBeat] = Field(min_length=1)
    blocking: list[ReviewIssue]


class ShotReplacement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    direction: str = Field(min_length=1)
    speech: list[int] = Field(description="沿用全剧既有发声编号，程序按编号恢复原字和声源")


class ShotEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    first: int = Field(ge=1)
    last: int = Field(ge=1)
    shots: list[ShotReplacement] = Field(min_length=1)
    reason: str = Field(min_length=1)
    staging: str = Field(default="", description="获准时更新本场调度，其余留空")


class DirectionEdits(BaseModel):
    model_config = ConfigDict(extra="forbid")

    edits: list[ShotEdit] = Field(min_length=1)
    arc: str = Field(default="", description="获准时校正整集总述中的具体矛盾，其余留空")


class BeatCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    beat: int = Field(ge=1)
    shots: list[int]
    evidence: str = Field(min_length=1)
    sufficient: bool


class DirectionVerification(BaseModel):
    model_config = ConfigDict(extra="forbid")

    checks: list[BeatCheck]
    blocking: list[str]
    repair_shots: list[int] = Field(
        default_factory=list, description="必须局部修正的候选 D 镜号，含可局部修复的时间排程"
    )
    repair_staging: list[int] = Field(default_factory=list, description="repair_shots 中需要同时校正所属场次调度的镜号")
    repair_arc: bool = Field(default=False, description="整集总述与局部问题直接冲突时才授权修改")


def _shot_count(direction: dict) -> int:
    return sum(len(scene["shots"]) for scene in direction["scenes"])


def _valid_shots(numbers: list[int], count: int) -> bool:
    return numbers == sorted(set(numbers)) and all(1 <= number <= count for number in numbers)


def _shot_speech(text: str, names: Iterable[str]) -> list[tuple[str, str, str]]:
    return normative_lines(canonicalize_registered_dialogue(text, names))


def _speech_catalog(direction: dict, names: Iterable[str], issues: list[dict]) -> list[tuple[int, str]]:
    shots = (shot for scene in direction["scenes"] for shot in scene["shots"])
    existing = [
        (number, format_dialogue_line(line))
        for number, shot in enumerate(shots, 1)
        for line in _shot_speech(shot, names)
    ]
    additions = [
        (missing["shot"], format_dialogue_line(("dialogue", missing["speaker"], missing["text"])))
        for issue in issues
        if (missing := issue.get("missing_speech"))
    ]
    if len(set(additions)) != len(additions) or any(line in existing for line in additions):
        raise ValueError("导演预审重复登记发声")
    return sorted([*existing, *additions], key=lambda item: item[0])


def apply_direction_edits(
    direction: dict, edits: list[dict], issues: list[dict], names: Iterable[str], *, arc: str = ""
) -> dict:
    allowed = {number for issue in issues for number in issue["shots"]}
    speech = _speech_catalog(direction, names, issues)
    affected: set[int] = set()
    staging_allowed = {number for issue in issues if issue.get("staging") for number in issue["shots"]}
    scenes = []
    offset = 0
    for scene in direction["scenes"]:
        shots = scene["shots"].copy()
        end = offset + len(shots)
        staging = ""
        for edit in sorted(edits, key=lambda item: item["first"], reverse=True):
            first, last = edit["first"], edit["last"]
            if not offset < first <= last <= end:
                continue
            scope = set(range(first, last + 1))
            if not scope <= allowed or scope & affected:
                raise ValueError(f"定向返修越界或重叠：D{first}–D{last}")
            if updated := edit.get("staging"):
                if staging or not scope.intersection(staging_allowed) or not updated.strip():
                    raise ValueError(f"本场调度不在返修授权范围或重复改写：D{first}–D{last}")
                staging = updated
            references = [reference for shot in edit["shots"] for reference in shot["speech"]]
            expected = [index for index, (number, _) in enumerate(speech, 1) if number in scope]
            if references != expected:
                raise ValueError(f"定向返修缺失、重复或重排原对白：D{first}–D{last}")
            changed = []
            for shot in edit["shots"]:
                visual = shot["direction"]
                if not visual.strip() or _shot_speech(visual, names):
                    raise ValueError(f"定向返修包含空镜或擅写发声：D{first}–D{last}")
                changed.append("\n".join([visual, *(speech[i - 1][1] for i in shot["speech"])]))
            shots[first - offset - 1 : last - offset] = changed
            affected.update(scope)
        if any(offset < number <= end for number in staging_allowed) and (not staging or staging == scene["staging"]):
            raise ValueError(f"定向返修遗漏了预审要求校正的场次调度：D{offset + 1}–D{end}")
        offset = end
        scenes.append({**scene, "shots": shots, "staging": staging or scene["staging"]})
    if len(affected) != sum(edit["last"] - edit["first"] + 1 for edit in edits) or any(
        not 1 <= edit["first"] <= edit["last"] <= offset for edit in edits
    ):
        raise ValueError("定向返修必须引用同一场内的有效镜头区间")
    if offset > 1 and len(affected) == offset:
        raise ValueError("定向返修不能替换完整的导演镜序")
    if any(issue["missing_speech"]["shot"] not in affected for issue in issues if issue.get("missing_speech")):
        raise ValueError("定向返修遗漏了须从原文恢复的发声镜头")
    if arc and (
        not arc.strip() or not any(issue.get("arc") and affected.intersection(issue["shots"]) for issue in issues)
    ):
        raise ValueError("整集总述的变更不在返修授权范围")
    if any(issue.get("arc") for issue in issues) and (not arc or arc == direction["arc"]):
        raise ValueError("定向返修遗漏了预审要求校正的整集总述")
    return {**direction, "arc": arc or direction["arc"], "scenes": scenes}


def _valid_source_speech(issue: dict, source_lines: list[str]) -> bool:
    speech = issue.get("missing_speech")
    if not speech:
        return True
    line = speech["source_line"]
    speaker = speech["speaker"]
    words = speech["text"]
    return (
        speech["shot"] in issue["shots"]
        and 1 <= line <= len(source_lines)
        and bool(words.strip())
        and words == words.strip()
        and speaker == speaker.strip()
        and not any(mark in words for mark in "{}")
        and not any(mark in speaker for mark in "@[]{}\n\r")
        and words in source_lines[line - 1]
    )


async def review_and_repair_direction(
    direction: dict,
    source: str,
    names: Iterable[str],
    instructions: str | None,
    review: Generate,
    direct: Generate,
    *,
    episode_target_duration: int | None = None,
    source_language: str | None = None,
    speech_rate_override: float | None = None,
) -> dict:
    timing = {"source_language": source_language, "speech_rate_override": speech_rate_override}
    original = render_episode_direction(direction, **timing)
    source_lines = source_anchor_lines(source)
    source_numbered = render_source_anchor_lines(source)
    count = _shot_count(direction)
    protected = direction.get("coverage", [])
    review_input = {
        "source": source_numbered,
        "director": original,
        "instructions": instructions,
        "episode_target_duration": episode_target_duration,
        "coverage": json.dumps(protected, ensure_ascii=False, indent=2) if protected else "",
        "issues": "",
        "speech": "\n".join(f"D{number} {line}" for number, line in _speech_catalog(direction, names, [])) or "无",
        "candidate": "",
    }
    prompt = builtin_templates.render(
        "text/reference_video_direction_quality", reviewing=True, repairing=False, **review_input
    )
    feedback = []
    for _ in range(2):
        audit = await review(
            prompt + ("\n\n请重新提交完整预审并修正：\n" + "\n".join(feedback) if feedback else ""),
            DirectionReview,
        )
        issues = audit["blocking"]
        if any(
            not _valid_shots(issue["shots"], count) or not _valid_source_speech(issue, source_lines) for issue in issues
        ):
            raise ValueError("导演预审引用了无效的原文行或镜号")
        feedback = []
        inspected = {shot for issue in issues for shot in issue["shots"]}
        coverage = []
        for beat in audit["coverage"]:
            line = beat["source_line"]
            quote = beat.get("source_quote", "").strip()
            if not (1 <= line <= len(source_lines) and quote and quote in source_lines[line - 1]):
                feedback.append(f"L{line} 的引文未命中该原文行：{beat['fact']}")
            elif not _valid_shots(beat["shots"], count):
                feedback.append(f"L{line} 的覆盖项引用了无效的镜号")
            else:
                inspected.update(beat["shots"])
                coverage.append({key: value for key, value in beat.items() if key != "source_quote"})
        offset = 0
        for scene in direction["scenes"]:
            end = offset + len(scene["shots"])
            if inspected.isdisjoint(range(offset + 1, end + 1)):
                feedback.append(f"缺少对「{scene['title']}」D{offset + 1}–D{end} 的叙事核对")
            offset = end
        if not feedback:
            break
    else:
        raise ValueError("导演预审证据不完整： " + "；".join(feedback))

    def fact(beat: dict) -> tuple[int, str]:
        return beat["source_line"], beat["fact"]

    required = {fact(beat) for beat in coverage if beat["required"]}
    if not required or not {fact(beat) for beat in protected if beat["required"]} <= required:
        raise ValueError("导演预审缺失此前已锁定的必拍叙事")
    if len({fact(beat) for beat in coverage}) != len(coverage):
        raise ValueError("导演预审重复登记了同一个叙事覆盖项")
    if not issues:
        if any(beat["required"] and not beat["shots"] for beat in coverage):
            raise ValueError("导演预审发现必拍内容无对应镜头")
        return {**direction, "coverage": coverage}

    for attempt in range(2):
        review_input.update(
            coverage=json.dumps(
                [{"beat": index, **beat} for index, beat in enumerate(coverage, 1)], ensure_ascii=False, indent=2
            ),
            issues=json.dumps(issues, ensure_ascii=False, indent=2),
            speech="\n".join(
                f"发声 {i}（原 D{number}）{line}"
                for i, (number, line) in enumerate(_speech_catalog(direction, names, issues), 1)
            )
            or "原区间没有可用发声时，speech 必须为空；不要使用故事稿引号中的原文作为编号。",
        )
        patch = await direct(
            builtin_templates.render(
                "text/reference_video_direction_quality", reviewing=False, repairing=True, **review_input
            ),
            DirectionEdits,
        )
        approved_shots = {shot for issue in issues for shot in issue["shots"]}
        edits = []
        ignored = []
        for edit in patch["edits"]:
            first, last = edit["first"], edit["last"]
            if 1 <= first <= last <= count and approved_shots.isdisjoint(range(first, last + 1)):
                ignored.append(f"D{first}–D{last}")
            else:
                edits.append(edit)
        if ignored:
            logger.warning("定向返修未采用越权镜头区间：%s", "、".join(ignored))
            review_input["issues"] += "\n程序保留这些未授权区间的原镜，不采用对应补丁：" + "、".join(ignored)
        if not edits:
            raise ValueError("定向返修没有可采纳的授权镜头")
        candidate = apply_direction_edits(direction, edits, issues, names, arc=patch.get("arc", ""))
        review_input["candidate"] = render_episode_direction(candidate, **timing)
        verdict = await review(
            builtin_templates.render(
                "text/reference_video_direction_quality", reviewing=False, repairing=False, **review_input
            ),
            DirectionVerification,
        )
        count = _shot_count(candidate)
        checks = sorted(verdict["checks"], key=lambda check: check["beat"])
        if [check["beat"] for check in checks] != list(range(1, len(coverage) + 1)) or any(
            not _valid_shots(check["shots"], count) for check in checks
        ):
            raise ValueError("导演复审缺少叙事覆盖项，或引用了无效候选镜号")
        blocking = verdict["blocking"] + [
            f"L{beat['source_line']} {beat['fact']}：{check['evidence']}"
            for beat, check in zip(coverage, checks, strict=True)
            if beat["required"] and (not check["sufficient"] or not check["shots"])
        ]
        inspected_coverage = [
            {**beat, "shots": check["shots"] if check["sufficient"] else [], "evidence": check["evidence"]}
            for beat, check in zip(coverage, checks, strict=True)
        ]
        if not blocking:
            return {**candidate, "coverage": inspected_coverage}
        followup = verdict.get("repair_shots", [])
        followup_staging = verdict.get("repair_staging", [])
        if (
            attempt
            or len(blocking) != len(verdict["blocking"])
            or not followup
            or not _valid_shots(followup, count)
            or not set(followup_staging) <= set(followup)
        ):
            raise ValueError("定向返修未通过独立整集复审：" + "；".join(blocking))
        direction = candidate
        coverage = inspected_coverage
        review_input["director"] = review_input["candidate"]
        problem = "；".join(blocking)
        issues = [
            {
                "shots": [number],
                "problem": problem,
                "staging": number in followup_staging,
                "arc": verdict.get("repair_arc", False),
            }
            for number in followup
        ]
    raise AssertionError("bounded director repair exhausted")
