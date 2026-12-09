"""按视频单元校验参考生视频的提示词语法与内容约束。"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Collection, Container, Iterable, Mapping
from math import ceil
from typing import Any

from lib.project.asset_types import asset_name_comparison_key
from lib.references.reference_catalog import build_reference_catalog
from lib.script.draft_violation import (
    DraftViolation,
    DraftViolations,
    collect_violations,
    render_violation_report,
    speech_problem_violation,
    violation_items,
)
from lib.script.reference_video.text_parser import (
    NATIVE_VOICE_TAGS,
    SpeechMark,
    derive_references_from_text,
    find_malformed_mention,
    leading_mention_before_colon,
    line_speech_marks,
    speech_line_description,
    speech_speaker_references,
    split_speech_line,
    strip_speech_marks,
)
from lib.script.script_models import ReferenceResource
from lib.script.storyboard_sequence import STORYBOARD_FRAME_LINE
from lib.speech.character_voice import uses_native_drama_audio
from lib.speech.speech_composition import admit_script_unit
from lib.speech.speech_rate import estimate_spoken_seconds, project_speech_rate_override

SPEECH_OVERFLOW_TOLERANCE = 0.20
_SHOT_MARKER = re.compile(
    r"^[ \t]*\[Shot ([1-9][0-9]*)\](?:[ \t]+At[ \t]+([0-9]{2}:[0-9]{2}\.[0-9]{3}))?", re.MULTILINE
)
_DIRECTOR_SHOT_ID = re.compile(r"\[D([1-9][0-9]*)\]")
_PLANNED_SHOT_REFS = re.compile(r"(?m)^[ \t]*本镜参考：[^\r\n]+")
_PLAN_INLINE_MARKER = re.compile(
    r'(?P<literal>@\[[^\]\r\n]*\]|\{[^{}]*\}|｛[^｛｝]*｝|“[^”\r\n]*”|"[^"\r\n]*")'
    r"|(?<=[^ \t\r\n])[ \t]*(?:\\n[ \t]*)?(?=\[Shot [1-9][0-9]*\][ \t]+(?:At[ \t]+)?[0-9]{2}:[0-9]{2}\.[0-9]{3}\b"
    r"|(?:故事板定格|本镜末态|段末交接|可交接状态|下一段接手状态|台本)[:：])"
)
_PLAN_SHOT_RANGE = re.compile(r"(?m)^([ \t]*\[Shot [1-9][0-9]*\])[ \t]+(?=[0-9]{2}:[0-9]{2}\.[0-9]{3}\b)")
_V3_SECTIONS = (
    "summary",
    "retention_analysis",
    "eyeline_lock",
    "dialogue_lock",
    "detailed_description",
    "SHOT EXECUTION",
    "Total duration and ending",
    "Negative prompt",
    "overall_soundscape",
    "non_diegetic_music",
)
_V3_SHOT_FIELDS = ("Composite camera move", "Action and performance", "Environmental response and sound")
_V3_SPOKEN_LINE = re.compile(r"^[ \t]*(?:" + "|".join(map(re.escape, NATIVE_VOICE_TAGS.values())) + ")", re.IGNORECASE)
_V3_SPEECH_CUE = re.compile(r"\bAt\s+([0-9]{2}):([0-5][0-9])\.([0-9]{3})[,，]?\s*$", re.IGNORECASE)
_SPEECH_TAIL_SECONDS = 0.25
_TAKE_END_SPEECH_TAIL_SECONDS = 1.0
_V3_SHOT_HEADING = re.compile(
    r"^[ \t]*(?:#{1,6}[ \t]+)?(?:\*\*)?\[?Shot[ \t]+([1-9][0-9]*)\]?(?:\*\*)?([^\r\n]*)",
    re.MULTILINE | re.IGNORECASE,
)
_V3_SHOT_START = re.compile(
    r"^[ \t,，:|—-]*(?:At[ \t]+)?([0-9]{1,2}):([0-9]{2})(?:\.([0-9]{1,3}))?[ \t]*[,，]?",
    re.IGNORECASE,
)
_V3_INLINE_MARKER = re.compile(
    r"\{[^}]*\}|[ \t]*("
    + "|".join(re.escape(section) + r"[:：]" for section in _V3_SECTIONS if section != "SHOT EXECUTION")
    + r"|SHOT EXECUTION\b|\[Shot [1-9][0-9]*\]|\[(?:"
    + "|".join((*_V3_SHOT_FIELDS, "Spoken dialogue", "Native inner monologue"))
    + r")\])"
)


def _normalize_for_anchor(text: str) -> str:
    """Unicode NFC 归一后把连续空白折叠为单个空格，只消除编码与空白差异，不删除空白本身。

    与 narration 覆盖校验的 ``_normalize_for_coverage`` 同一口径：模型复制原文时换行与
    缩进的还原不可靠，但删字改字必须被抓住。NFC 与 ``lib.episode.episode_ledger.normalize_source_text``
    定义的源文坐标系一致——带组合附加符的语种（如 vi）源文可能以 NFD 落盘、模型回写 NFC，
    纯编码形式差异不该被判成改写。
    """
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text)).strip()


def is_verbatim_source_anchor(source_text: str, novel_text: str) -> bool:
    """``source_text`` 在空白归一后是否为源文的逐字子串（空锚不算命中）。"""
    anchor = _normalize_for_anchor(source_text)
    return bool(anchor) and anchor in _normalize_for_anchor(novel_text)


def validate_source_text_anchor(label: str, source_text: str, novel_text: str) -> None:
    """校验 ``source_text`` 是源文的逐字子串（空白归一后）。

    script_plan 的 unit 边界要能追溯回原文，锚失配意味着模型在拆分时改写或杜撰了原文——这是内容
    层的根本违约，比任何下游画面问题都更早需要被拦下。只判子串、不判顺序与完整覆盖：unit
    是画面单元不是朗读单元，允许原文中的对话提示语、转述段落不进任何 unit 的锚。
    """
    anchor = _normalize_for_anchor(source_text)
    if not anchor:
        raise DraftViolation(
            f"{label} 的 source_text 为空：每个 unit 必须摘录其所依据的原文片段作为追溯锚",
            code="source_text_empty",
            label=label,
            params={"label": label},
        )
    if not is_verbatim_source_anchor(source_text, novel_text):
        raise DraftViolation(
            f"{label} 的 source_text 不是小说原文的逐字片段（存在改写、翻译或杜撰）："
            f"{source_text.strip()[:40]!r}；请原样复制原文，不要转述",
            code="source_text_not_verbatim",
            label=label,
            params={"label": label, "excerpt": repr(source_text.strip()[:40])},
        )


_FULLWIDTH_BRACES = "｛｝"


def _assert_line_syntax(label: str, text: str, character_references: Container[str]) -> None:
    """逐行判引用语法：花括号用法、写坏的 ``@[`` 引用、缺花括号的台词。

    三类共性是「解析器不报错、但派生结果与作者意图相反」：台词降级成画面描述、说话人反被
    派生成参考图、坏 token 原样进供应商请求。机器产物没有作者意图可保护，一律在语法判定处
    响亮拒绝，不静默、也不代模型改写。
    """
    for idx, line in enumerate(text.splitlines()):
        if any(ch in line for ch in _FULLWIDTH_BRACES):
            raise DraftViolation(
                f"{label} 使用了全角花括号：{line.strip()[:40]!r}；"
                "台词与画外音的花括号必须是半角 `{}`，全角形不会被识别为台词",
                code="fullwidth_braces",
                label=label,
                line=idx,
                params={"label": label, "excerpt": repr(line.strip()[:40])},
            )
        malformed = find_malformed_mention(line)
        if malformed is not None:
            raise DraftViolation(
                f"{label} 有写坏的资产引用：{malformed!r}；"
                "引用须写成 `@[资产名]`，方括号要成对闭合、名称非空，否则既不进 references，"
                "又会原样进入视频请求",
                code="malformed_mention",
                label=label,
                line=idx,
                params={"label": label, "excerpt": repr(malformed)},
            )
        parts = split_speech_line(line)
        leads_with_speech = bool(parts) and isinstance(parts[0], SpeechMark) and bool(parts[0].speaker)
        if not leads_with_speech and (leading_mention_before_colon(line) or "") in character_references:
            raise DraftViolation(
                f"{label} 的台词写法不合法：{line.strip()[:40]!r}；"
                "台词须写成 `@[角色]{台词}`——说话人非空、台词由半角花括号成对包裹，"
                "否则这段会被当成画面描述、台词整句丢失",
                code="dialogue_line_syntax",
                label=label,
                line=idx,
                params={"label": label, "excerpt": repr(line.strip()[:40])},
            )
        rest = speech_line_description(parts)
        if "{" not in rest and "}" not in rest:
            continue
        excerpt = line.strip()[:40]
        if rest.count("{") != rest.count("}"):
            raise DraftViolation(
                f"{label} 有未闭合的花括号：{excerpt!r}",
                code="unclosed_brace",
                label=label,
                line=idx,
                params={"label": label, "excerpt": repr(excerpt)},
            )
        raise DraftViolation(
            f"{label} 在画面描述里使用了花括号：{excerpt!r}；"
            "花括号是发声保留语法，台词写作 `@[角色]{台词}`、画外音写作 `{画外音}`，"
            "说话人须非空、花括号不得嵌套",
            code="braces_in_description",
            label=label,
            line=idx,
            params={"label": label, "excerpt": repr(excerpt)},
        )


def _has_description_line(text: str) -> bool:
    """该单元是否有画面描述：某一行剥掉全部发声记号后仍有非空文本。"""
    return any(strip_speech_marks(line).strip() for line in text.splitlines())


def dialogue_speakers(text: str, *, native_only: bool = False) -> list[str]:
    """按出现顺序取出台词记号的说话人（去重）——登记校验据此判说话人是否为登记角色。

    说话人取自 ``split_speech_line``，已在解析器入口归一到资产名比对坐标系
    （``lib.script.reference_video.text_parser`` 的 ``_normalize_source``），与资产表归一后的 key
    同形，本函数直接使用该结果，不再额外归一。

    说话人位写 ``@[角色/衍生]`` 时给出的是本体名：声音属于身份，衍生共享本体的参考音频与
    音色（见 ``docs/adr/0072``）。写下的那套外观见 ``speech_speaker_references``。
    """
    seen: set[str] = set()
    speakers: list[str] = []
    for line in text.splitlines():
        for mark in line_speech_marks(line):
            if native_only and mark.post_production:
                continue
            if mark.speaker and mark.speaker not in seen:
                seen.add(mark.speaker)
                speakers.append(mark.speaker)
    return speakers


def normative_lines(text: str) -> list[tuple[str, str, str]]:
    """按出现顺序取出全部发声记号：``(kind, speaker, 台词)``，``kind`` 为 dialogue / voiceover。

    prompt_authoring 的保结构 diff 以此为比对项：画面描述可自由展开，发声记号必须逐字不变。

    台词与说话人已在解析器入口归一到 NFC（``lib.script.reference_video.text_parser`` 的
    ``_normalize_source``）：源文可能以 NFD 落盘而模型回写 NFC，两种形式肉眼同字、逐字比对
    却不等，保结构 diff 会把纯编码差异判成改写；口播时长估算同样要求 NFC（按词计的语种下
    组合附加符会把一个词拆成多个阅读单位）。归一在解析器一处完成，两个消费方口径天然一致。
    """
    result: list[tuple[str, str, str]] = []
    for line in text.splitlines():
        result.extend((mark.delivery, mark.speaker, mark.text) for mark in line_speech_marks(line))
    return result


def validate_native_drama_speech(label: str, text: str) -> None:
    if any(delivery not in NATIVE_VOICE_TAGS for delivery, _, _ in normative_lines(text)):
        raise DraftViolation(
            f"{label} 含旧式独立旁白。请保留必要信息，为发声指定角色并改用原生发声，或由画面表达。",
            code="native_drama_speech_required",
            label=label,
            params={"label": label},
        )


def validate_unit_text(
    label: str,
    text: str,
    project: dict[str, Any],
    *,
    unit_id: str | None = None,
    max_refs: int | None,
    max_speakers: int | None = None,
    tolerated_speakers: Collection[str] = (),
) -> list[ReferenceResource]:
    """校验一个 unit 的正文并机械派生参考图引用。

    覆盖的阻断违约：正文为空或只有发声记号、引用语法误用（花括号、写坏的引用、缺花
    括号的台词）、``@[名称]`` 未登记（含台词记号的说话人位与它写下的衍生）、参考图数超模型
    上限、说话人数超规划期上限。正文是唯一落盘物，派生结果只服务本次校验与能力判定，不写回。

    ``max_speakers`` 是规划期单个视频单元的说话人数上限，取
    :attr:`~lib.script.reference_video.voice_settings.VoiceRenderSettings.planning_speaker_limit`（参考音频
    会随请求挂出时才非 None）；None 不约束。说话人按 :func:`dialogue_speakers` 计数：按角色本体去重，
    角色未设参考音频时同样计入，口径比渲染层截断更严，补设参考音频后不必重新拆分。

    ``tolerated_speakers`` 里的说话人不要求已登记：正式正文里确认过的说话人可以是未登记的
    群演，执行时该行不绑声音、按原文发送。
    """
    if not text.strip():
        raise DraftViolation(
            f"{label} 的正文为空",
            code="empty_text",
            label=label,
            params={"label": label},
        )

    if uses_native_drama_audio(project):
        validate_native_drama_speech(label, text)
    catalog = build_reference_catalog(project)
    _assert_line_syntax(label, text, catalog.reference_names("character"))

    if not _has_description_line(text):
        raise DraftViolation(
            f"{label} 没有画面描述；只有台词与画外音的单元没有可生成的画面",
            code="blank_description",
            label=label,
            params={"label": label},
        )

    refs, missing = derive_references_from_text(text, project)
    if missing:
        raise DraftViolation(
            f"{label} 引用了未登记的资产名: {missing}；资产名必须逐字取自 project.json 三张表",
            code="unregistered_asset",
            label=label,
            params={"label": label, "field": "text", "names": missing},
        )

    tolerated = {asset_name_comparison_key(name) for name in tolerated_speakers}
    registered_speakers = catalog.asset_names("character")
    bad_speakers = sorted({s for s in dialogue_speakers(text) if s not in registered_speakers and s not in tolerated})
    if bad_speakers:
        raise DraftViolation(
            f"{label} 的台词说话人未登记为角色资产: {bad_speakers}；说话人决定该句台词绑哪段参考音频，必须是登记角色",
            code="unregistered_speaker",
            label=label,
            params={"label": label, "names": bad_speakers},
        )

    character_references = catalog.reference_names("character")
    bad_forms = sorted(
        {name for name in speech_speaker_references(text) if name not in character_references and name not in tolerated}
    )
    if bad_forms:
        raise DraftViolation(
            f"{label} 的台词说话人写了该角色没有的衍生: {bad_forms}；"
            "衍生须先登记在该角色下，或改写成本体名 `@[角色]{台词}`",
            code="unregistered_speaker_derivative",
            label=label,
            params={"label": label, "names": bad_forms},
        )

    if max_refs is not None and len(refs) > max_refs:
        raise DraftViolation(
            f"{label} 的参考图数 {len(refs)} 超过模型上限 {max_refs}；请把次要角色融入背景描述（不用 `@` 引用）",
            code="refs_over_limit",
            label=label,
            params={"label": label, "count": len(refs), "limit": max_refs},
        )
    if max_speakers is not None and (speaker_count := len(dialogue_speakers(text, native_only=True))) > max_speakers:
        raise DraftViolation(
            f"{label} 的说话人数 {speaker_count} 超过模型参考音频段数上限 {max_speakers}；"
            "请按说话人拆分镜头，使每个视频单元的说话人数不超过上限",
            code="speakers_over_limit",
            label=label,
            params={"label": label, "count": speaker_count, "limit": max_speakers},
        )
    canonical_unit_id = unit_id if unit_id is not None else label.removeprefix("unit ").strip()
    admission = admit_script_unit("video_units", {"unit_id": canonical_unit_id, "text": text})
    if not admission.allowed:
        raise DraftViolations(
            [speech_problem_violation(problem, label=f"unit {problem.unit_id}") for problem in admission.problems]
        )
    return refs


def dialogue_spoken_seconds(text: str, language: object, speech_rate_override: float | None = None) -> float:
    """该 unit 全部台词的口播估算秒数；``speech_rate_override`` 为 None 时按语言默认语速。"""
    language = language if isinstance(language, str) else None
    return sum(estimate_spoken_seconds(line[2], language, speech_rate_override) for line in normative_lines(text))


def validate_dialogue_load(
    label: str,
    text: str,
    duration_seconds: int,
    language: object,
    speech_rate_override: float | None = None,
) -> None:
    """校验该 unit 的台词量念得完：口播估算超出 unit 时长（含宽容系数）即违约。

    时长就是计费，unit 时长在 script_plan 定稿；台词写超了意味着成片必然吞词或抢拍，且这在
    script_plan 阶段是可改的（重拆 unit 或删台词），拖到生成后才发现只能重来。
    ``speech_rate_override`` 是项目级语速覆盖，None 即回退语言默认——与 prompt 构造侧同源，
    prompt 给的下界与此处判的上界始终是同一把尺。
    """
    spoken = dialogue_spoken_seconds(text, language, speech_rate_override)
    budget = duration_seconds * (1 + SPEECH_OVERFLOW_TOLERANCE)
    if spoken > budget:
        raise DraftViolation(
            f"{label} 的台词念完约需 {spoken:.1f} 秒，超过该 unit 的 {duration_seconds} 秒"
            f"（宽容 {SPEECH_OVERFLOW_TOLERANCE:.0%} 后上限 {budget:.1f} 秒）；"
            "请改取更长的时长档、把该 unit 拆开，或精简台词",
            code="dialogue_overload",
            label=label,
            params={
                "label": label,
                "spoken": f"{spoken:.1f}",
                "duration": duration_seconds,
                "tolerance": f"{SPEECH_OVERFLOW_TOLERANCE:.0%}",
                "budget": f"{budget:.1f}",
            },
        )


def canonicalize_reference_plan_lines(text: str) -> str:
    """恢复生成稿压平的镜头行和故事板定格行，保留台词与时码。"""
    text = _PLAN_INLINE_MARKER.sub(lambda marker: marker["literal"] or "\n", text)
    return _PLAN_SHOT_RANGE.sub(r"\1 At ", text)


def canonicalize_registered_dialogue(text: str, names: Iterable[str]) -> str:
    text = re.sub(r"@[ \t]+(?=\[[^\]\n]+\][ \t]*[:：]?[ \t]*\{)", "@", text)
    for name in names:
        text = text.replace(f"@{name}{{", f"@[{name}]{{")
    return re.sub(r"@([^\s@\[\]{}，。；：！？:]+)(?=\{)", r"@[\1]", text)


def _shot_cut_ms(cut: str) -> int:
    minutes, seconds, milliseconds = map(int, re.split(r"[:.]", cut))
    return (minutes * 60 + seconds) * 1000 + milliseconds


def validate_shot_timeline(label: str, text: str, duration_seconds: int) -> None:
    markers = list(_SHOT_MARKER.finditer(text))
    if not any(marker[2] for marker in markers):
        return
    has_explicit_opening = markers[0][2] is not None
    previous_start = -1
    for number, marker in enumerate(markers, start=1):
        cut = marker[2]
        if cut:
            start = _shot_cut_ms(cut)
            valid_start = int(cut[3:5]) < 60 and previous_start < start < duration_seconds * 1000
            valid_start = valid_start and (start == 0 if number == 1 else start > 0)
            if valid_start and int(marker[1]) == number:
                previous_start = start
                continue
        elif not has_explicit_opening and int(marker[1]) == number:
            previous_start = max(previous_start, 0)
            continue
        raise DraftViolation(
            f"{label} 的第 {number} 镜缺少有效镜号或段内切点；"
            f"从第 1 镜和 00:00.000 起算，其余切点递增且早于本段结束（{duration_seconds} 秒）",
            code="shot_timeline_invalid",
            label=label,
            line=text.count("\n", 0, marker.start()),
            params={"label": label, "number": number, "duration": duration_seconds},
        )


def assert_shot_markers_preserved(label: str, script_plan_text: str, prompt_authoring_text: str) -> None:
    before = _SHOT_MARKER.findall(script_plan_text)
    if not before:
        return
    after = _SHOT_MARKER.findall(prompt_authoring_text)
    if before != after:
        expected = "、".join(f"[Shot {number}] At {cut}," if cut else f"[Shot {number}]" for number, cut in before)
        raise DraftViolation(
            f"{label} 的逐镜标记被改动，请按原顺序逐行保留：{expected}",
            code="shot_markers_changed",
            label=label,
            params={"label": label, "before": before, "after": after},
        )


def assert_shot_dialogue_preserved(label: str, plan: str, authored: str) -> None:
    def bodies(text: str) -> list[str]:
        markers = list(_SHOT_MARKER.finditer(text))
        ends = [marker.start() for marker in markers[1:]] + [len(text)]
        return [text[marker.end() : end] for marker, end in zip(markers, ends, strict=False)]

    for number, (old, new) in enumerate(zip(bodies(plan), bodies(authored), strict=True), 1):
        assert_dialogue_preserved(f"{label} 第 {number} 镜", old, new)


def validate_director_shot_packing(director_shots: list[str], units: list[dict]) -> None:
    packed_shots: list[str] = []
    for unit in units:
        text = canonicalize_reference_plan_lines(unit["text"])
        validate_shot_timeline("导演镜头分组", text, unit["duration_seconds"])
        markers = list(_SHOT_MARKER.finditer(text))
        if not markers or any(not marker[2] for marker in markers):
            raise ValueError("导演镜头分组要求每镜有段内时码")
        for index, marker in enumerate(markers):
            end = markers[index + 1].start() if index + 1 < len(markers) else len(text)
            shot = text[marker.start() : end]
            expected_id = f"D{len(packed_shots) + 1}"
            if re.findall(r"\[(D[1-9][0-9]*)\]", shot.splitlines()[0]) != [expected_id]:
                raise ValueError(f"导演镜头分组缺少或重排了镜号 [{expected_id}]")
            packed_shots.append(shot)
    if len(packed_shots) != len(director_shots):
        raise ValueError(f"导演镜头分组改变了全剧镜头数量（{len(director_shots)} → {len(packed_shots)}）")
    for number, (planned, packed) in enumerate(zip(director_shots, packed_shots, strict=True), start=1):
        assert_dialogue_preserved(f"导演镜头 D{number}", planned, packed)
    assert_dialogue_preserved("整集导演镜头", "\n".join(director_shots), "\n".join(unit["text"] for unit in units))


def source_anchor_lines(source: str) -> list[str]:
    return [line for line in source.split("\n") if line.strip()]


def render_source_anchor_lines(source: str) -> str:
    return "\n".join(f"L{index}: {line}" for index, line in enumerate(source_anchor_lines(source), 1))


def render_direction_coverage(direction: dict | None, text: str) -> str:
    shot_ids = {
        int(number)
        for marker in _SHOT_MARKER.finditer(text)
        for number in _DIRECTOR_SHOT_ID.findall(text[marker.end() :].split("\n", 1)[0])
    }
    lines = []
    for beat in (direction or {}).get("coverage", []):
        local = [f"D{number}" for number in beat["shots"] if number in shot_ids]
        if beat["required"] and local:
            lines.append(f"L{beat['source_line']}｜{'、'.join(local)}｜{beat['fact']}")
    return "\n".join(lines)


def _split_voice_reference_budget(
    unit: dict,
    director_shots: list[str],
    supported_durations: Collection[int],
    reference_seconds: Mapping[str, float],
    limit: float,
    shot_source_lines: Mapping[int, int],
) -> list[dict]:
    shots = unit["shots"]
    starts = [shot["start_ms"] for shot in shots]
    end = unit["duration_seconds"] * 1000
    if starts[0] != 0 or starts != sorted(set(starts)) or starts[-1] >= end:
        raise ValueError("生成分组切点必须从零开始、严格递增且早于本段结束")

    cuts = [0]
    speakers: set[str] = set()
    for index, shot in enumerate(shots):
        number = shot["number"]
        native = set(dialogue_speakers(director_shots[number - 1], native_only=True))
        total = sum(reference_seconds.get(name, 0.0) for name in sorted(native))
        if total > limit:
            raise ValueError(f"导演镜头 D{number} 的参考音频合计 {total:.3f}s，超过 {limit:g}s。请调整该镜的发声安排。")
        if sum(reference_seconds.get(name, 0.0) for name in sorted(speakers | native)) <= limit:
            speakers.update(native)
        else:
            cuts.append(index)
            speakers = native
    if len(cuts) == 1:
        return [unit]

    boundaries = [*starts, end]
    groups = []
    for first, stop in zip(cuts, [*cuts[1:], len(shots)], strict=True):
        start_ms = starts[first]
        length_ms = boundaries[stop] - start_ms
        duration = min((tier for tier in supported_durations if tier * 1000 >= length_ms), default=None)
        if duration is None:
            raise ValueError(f"导演镜头 D{shots[first]['number']} 起的分组没有可用的生成时长")
        opening = shots[first]["number"]
        closing = shots[stop - 1]["number"]
        groups.append(
            {
                **unit,
                "duration_seconds": duration,
                "source_line": next(
                    (shot_source_lines[n] for n in range(opening, closing + 1) if n in shot_source_lines),
                    unit["source_line"],
                )
                if first
                else unit["source_line"],
                "setup": unit["setup"] if not first else f"按 D{opening} 的起始定格继承已确认的人物、空间及动作状态。",
                "shots": [{**shot, "start_ms": shot["start_ms"] - start_ms} for shot in shots[first:stop]],
                "handoff": (
                    unit["handoff"]
                    if stop == len(shots)
                    else f"保留 D{closing} 结束状态，交接到 D{shots[stop]['number']}。"
                ),
                "boundary_reason": (
                    unit.get("boundary_reason", "")
                    if stop == len(shots)
                    else f"沿既有切点拆分以满足参考音频 {limit:g}s 上限"
                ),
            }
        )
    return groups


def project_director_shot_packing(
    director_shots: list[str],
    placements: list[dict],
    source_lines: list[str],
    source_language: str | None = None,
    speech_rate_override: float | None = None,
    supported_durations: Collection[int] = (),
    *,
    voice_reference_seconds: Mapping[str, float] | None = None,
    voice_reference_limit_seconds: float | None = None,
    shot_source_lines: Mapping[int, int] | None = None,
) -> list[dict]:
    ordered = [shot["number"] for unit in placements for shot in unit["shots"]]
    if ordered != list(range(1, len(director_shots) + 1)):
        raise ValueError(f"生成分组改变了整集导演镜序：{ordered}")

    if voice_reference_seconds and voice_reference_limit_seconds is not None:
        placements = [
            group
            for unit in placements
            for group in _split_voice_reference_budget(
                unit,
                director_shots,
                supported_durations,
                voice_reference_seconds,
                voice_reference_limit_seconds,
                shot_source_lines or {},
            )
        ]

    projected = []
    for unit in placements:
        source_line = unit["source_line"]
        if not 1 <= source_line <= len(source_lines):
            raise ValueError(f"生成分组引用了不存在的原文行 L{source_line}")
        lines = [unit["setup"]]
        shots = [dict(shot) for shot in unit["shots"]]
        duration = unit["duration_seconds"]
        speech_windows = []
        for index, shot in enumerate(shots):
            native_lines = [
                text
                for delivery, speaker, text in normative_lines(director_shots[shot["number"] - 1])
                if speaker and delivery in NATIVE_VOICE_TAGS
            ]
            if native_lines:
                spoken = sum(
                    estimate_spoken_seconds(text, source_language, speech_rate_override) for text in native_lines
                )
                speech_windows.append((index, spoken + (len(native_lines) - 1) * _SPEECH_TAIL_SECONDS))
        next_speakers = [index for index, _ in speech_windows[1:]] + [len(shots)]
        required_duration_ms = duration * 1000
        last_deficit = None
        for (index, spoken), next_index in zip(speech_windows, next_speakers, strict=False):
            start_ms = shots[index]["start_ms"]
            end_ms = shots[next_index]["start_ms"] if next_index < len(shots) else required_duration_ms
            needed = spoken + (_TAKE_END_SPEECH_TAIL_SECONDS if next_index == len(shots) else _SPEECH_TAIL_SECONDS)
            if (missing_ms := start_ms + ceil(needed * 1000) - end_ms) > 0:
                required_duration_ms += missing_ms
                last_deficit = (shots[index]["number"], (end_ms - start_ms) / 1000, needed)
                for later in shots[next_index:]:
                    later["start_ms"] += missing_ms
        if last_deficit is not None:
            new_duration = min(
                (tier for tier in supported_durations if tier * 1000 >= required_duration_ms), default=None
            )
            if new_duration is None:
                number, window_seconds, needed = last_deficit
                raise ValueError(
                    f"导演镜头 D{number} 的原对白可用 {window_seconds:g} 秒，自然发声约需 {needed:.1f} 秒。"
                    f"本段合计至少需要 {required_duration_ms / 1000:g} 秒，请在既有切点分组。"
                )
            duration = new_duration
        for local_number, shot in enumerate(shots, start=1):
            number = shot["number"]
            planned = canonicalize_reference_plan_lines(director_shots[number - 1])
            seconds, millis = divmod(shot["start_ms"], 1000)
            minutes, seconds = divmod(seconds, 60)
            lines.append(f"[Shot {local_number}] At {minutes:02}:{seconds:02}.{millis:03}, [D{number}]")
            frame = STORYBOARD_FRAME_LINE.search(planned)
            lines.append(STORYBOARD_FRAME_LINE.sub("", planned).strip() if frame else planned)
            if references := shot.get("references"):
                lines.append("本镜参考：" + "、".join(f"@[{name}]" for name in dict.fromkeys(references)))
            still = frame[1].strip() if frame else shot.get("frame")
            if not still:
                raise ValueError(f"导演镜头 D{number} 缺少故事板定格，请补该镜的可见构图")
            lines.append(f"故事板定格：{still}")
        lines.append(f"段末交接：{unit['handoff']}")
        projected.append(
            {
                "text": "\n".join(lines),
                "duration_seconds": duration,
                "source_text": source_lines[source_line - 1],
                "last_director_shot": shots[-1]["number"],
                "boundary_reason": unit.get("boundary_reason", ""),
            }
        )
    validate_director_shot_packing(director_shots, projected)
    return projected


def validate_v3_storyboard_prompt(
    label: str,
    text: str,
    duration_seconds: int,
    *,
    project: dict | None = None,
    require_speech_cues: bool = False,
) -> None:
    pattern = "|".join(map(re.escape, _V3_SECTIONS))
    sections = list(re.finditer(rf"^[ \t]*({pattern})(?=[:：]|\s+—|\s*$)", text, re.MULTILINE))
    if tuple(section[1] for section in sections) != _V3_SECTIONS:
        raise DraftViolation(
            f"{label} 请按规定顺序写齐 V3 小节：{'、'.join(_V3_SECTIONS)}",
            code="v3_sections_invalid",
            label=label,
            params={"label": label, "sections": "、".join(_V3_SECTIONS)},
        )
    execution = text[sections[5].end() : sections[6].start()]
    shots = list(_SHOT_MARKER.finditer(execution))
    if not shots:
        raise DraftViolation(
            f"{label} 的 SHOT EXECUTION 缺少逐镜正文",
            code="v3_shots_missing",
            label=label,
            params={"label": label},
        )
    validate_shot_timeline(label, execution, duration_seconds)
    ends = [shot.start() for shot in shots[1:]] + [len(execution)]
    cut_times = [_shot_cut_ms(shot[2]) if shot[2] else None for shot in shots]
    cut_times[0] = 0
    next_cuts = [*cut_times[1:], duration_seconds * 1000]
    cues = []
    for shot, end, shot_start, next_cut in zip(shots, ends, cut_times, next_cuts, strict=True):
        body = execution[shot.end() : end]
        missing = [field for field in _V3_SHOT_FIELDS if not re.search(rf"(?m)^[ \t]*\[{field}\]", body)]
        if missing:
            raise DraftViolation(
                f"{label} 的第 {shot[1]} 镜缺少：{'、'.join(missing)}",
                code="v3_shot_fields_missing",
                label=label,
                params={"label": label, "number": shot[1], "fields": "、".join(missing)},
            )
        for line in body.splitlines():
            spoken_line = _V3_SPOKEN_LINE.match(line)
            if not spoken_line and not require_speech_cues:
                continue
            prefix = ""
            for part in split_speech_line(line):
                if isinstance(part, str):
                    prefix = part
                    continue
                if part.speaker and not part.post_production:
                    tag = NATIVE_VOICE_TAGS[part.delivery]
                    cue = _V3_SPEECH_CUE.search(prefix) if prefix.lstrip().lower().startswith(tag.lower()) else None
                    if cue:
                        minutes, seconds, millis = map(int, cue.groups())
                        start_ms = (minutes * 60 + seconds) * 1000 + millis
                        if (shot_start is not None and start_ms < shot_start) or (
                            next_cut is not None and start_ms >= next_cut
                        ):
                            raise DraftViolation(
                                f"{label} 第 {shot[1]} 镜的开口点 {start_ms / 1000:.3f}s 不在本镜时段内",
                                code="dialogue_cue_outside_shot",
                                label=label,
                                params={"label": label, "number": shot[1], "start": start_ms / 1000},
                            )
                        cues.append((int(shot[1]), start_ms / 1000, part.text))
                    elif require_speech_cues or any(
                        native_tag.lower() in line.lower()
                        for delivery, native_tag in NATIVE_VOICE_TAGS.items()
                        if delivery != "dialogue"
                    ):
                        raise DraftViolation(
                            f"{label} 第 {shot[1]} 镜请为 {part.text!r} 单独写发声行，"
                            f"用 {tag} 开头，并标注段内开口时间 At MM:SS.mmm",
                            code="dialogue_cue_missing",
                            label=label,
                            params={"label": label, "number": shot[1]},
                        )
                prefix = ""

    language = (project or {}).get("source_language")
    rate = project_speech_rate_override(project)
    for (number, start, line), end in zip(cues, [*(cue[1] for cue in cues[1:]), duration_seconds], strict=False):
        deadline = min(end, duration_seconds)
        tail = _TAKE_END_SPEECH_TAIL_SECONDS if deadline == duration_seconds else _SPEECH_TAIL_SECONDS
        needed = estimate_spoken_seconds(line, language, rate) + tail
        if deadline - start < needed:
            raise DraftViolation(
                f"{label} 第 {number} 镜台词 {line!r} 在 {start:.3f}s 开口，"
                f"距下一句或段末仅 {max(0, deadline - start):.2f}s，需约 {needed:.2f}s（含句尾余量）；"
                "请提前开口或回到正式分镜调整段落，保留原句",
                code="dialogue_window_overflow",
                label=label,
                params={"label": label, "number": number, "start": start, "end": deadline, "needed": needed},
            )


_PLANNED_CAMERA_MOTION = re.compile(r"(?m)^[ \t]*Camera movement:[ \t]*(\S[^\r\n]*)")
_AUTHORED_CAMERA_LINE = re.compile(r"(?m)^[ \t]*\[Composite camera move\][ \t]*")


def canonicalize_v3_shot_headings(plan: str, text: str) -> str:
    """恢复 V3 换行并带入定稿镜号、时码、绑定与明确运镜。"""
    normalized = _V3_INLINE_MARKER.sub(
        lambda m: "\n" + m[1] if m[1] and m.start() and text[m.start() - 1] not in "\r\n" else m[0], text
    )
    expected = list(_SHOT_MARKER.finditer(plan))
    if _PLANNED_SHOT_REFS.search(plan):
        normalized = _PLANNED_SHOT_REFS.sub("", normalized)
    actual = list(_V3_SHOT_HEADING.finditer(normalized))
    if not expected or [s[1] for s in expected] != [s[1] for s in actual]:
        return normalized

    if not re.search(r"(?m)^[ \t]*SHOT EXECUTION\b", normalized):
        scope = re.search(r"(?ms)^detailed_description[:：].*?(?=^Total duration and ending[:：])", normalized)
        first = actual[0].start()
        if scope and scope.start() < first < scope.end() and actual[-1].start() < scope.end():
            normalized = normalized[:first] + "SHOT EXECUTION\n" + normalized[first:]
            actual = list(_V3_SHOT_HEADING.finditer(normalized))

    edits = []
    shot_ends = [marker.start() for marker in expected[1:]] + [len(plan)]
    authored_ends = [row.start() for row in actual[1:]] + [len(normalized)]
    for marker, end, row, authored_end in zip(expected, shot_ends, actual, authored_ends, strict=True):
        number, cut = marker.groups()
        tail = row[2]
        start = _V3_SHOT_START.match(tail)
        if start:
            minutes, seconds, fraction = start.groups()
            actual_cut = f"{int(minutes):02}:{seconds}.{(fraction or '').ljust(3, '0')}"
            if actual_cut != cut:
                return normalized
            tail = tail[start.end() :]
        prefix = f"[Shot {number}] At {cut}," if cut else f"[Shot {number}]"
        director_id = _DIRECTOR_SHOT_ID.search(plan[marker.end() :].split("\n", 1)[0])
        if director_id:
            prefix += f" {director_id[0]}"
            tail = _DIRECTOR_SHOT_ID.sub("", tail)
        header = f"{prefix} {tail.strip()}".rstrip()
        if refs := _PLANNED_SHOT_REFS.search(plan, marker.end(), end):
            header += "\n" + refs[0].strip()
        edits.append((row.start(), row.end(), header))
        motion = _PLANNED_CAMERA_MOTION.search(plan, marker.end(), end)
        camera = _AUTHORED_CAMERA_LINE.search(normalized, row.end(), authored_end)
        if motion and camera:
            instruction = motion[1].strip()
            if not normalized[camera.end() : authored_end].startswith(instruction):
                edits.append((camera.end(), camera.end(), instruction + " "))
    for start, end, item in reversed(edits):
        normalized = normalized[:start] + item + normalized[end:]
    return normalized


def format_dialogue_line(line: tuple[str, str, str]) -> str:
    delivery, speaker, spoken = line
    if not speaker:
        return f"{{{spoken}}}"
    prefix = {
        "inner_monologue": "[Inner monologue] ",
        **{kind: f"{tag} " for kind, tag in NATIVE_VOICE_TAGS.items() if kind != "dialogue"},
        "voiceover": "[Voice-over] ",
    }.get(delivery, "")
    return f"{prefix}@[{speaker}]{{{spoken}}}"


def assert_dialogue_preserved(label: str, script_plan_text: str, prompt_authoring_text: str) -> None:
    """prompt_authoring 保结构 diff：发声记号的序列必须与 script_plan 逐字一致。

    prompt_authoring 的职责是提示词编写，台词属于 script_plan 已由用户完成内容确认的内容契约。改词、增删、
    重排一律响亮失败，不静默接受——台词不配画面时正确的出路是报错回到 script_plan，而不是让 prompt_authoring
    自行把台词改成好配的样子。
    """

    before = normative_lines(script_plan_text)
    after = normative_lines(prompt_authoring_text)
    if before == after:
        return
    if len(before) != len(after):
        raise DraftViolation(
            f"{label} 的台词条数被改动（script_plan 有 {len(before)} 条，prompt_authoring 产出 {len(after)} 条）；"
            "prompt_authoring 只做提示词编写，台词须逐字保留",
            code="dialogue_line_count_changed",
            label=label,
            params={"label": label, "before": len(before), "after": len(after)},
        )
    for index, (old, new) in enumerate(zip(before, after, strict=True), start=1):
        if old != new:
            before_line = format_dialogue_line(old)
            after_line = format_dialogue_line(new)
            raise DraftViolation(
                f"{label} 第 {index} 条台词被改写（原：{before_line}，现：{after_line}）；"
                "prompt_authoring 只做提示词编写，台词和发声方式须保留",
                code="dialogue_rewritten",
                label=label,
                params={
                    "label": label,
                    "index": index,
                    "before": before_line,
                    "after": after_line,
                },
            )


__all__ = [
    "SPEECH_OVERFLOW_TOLERANCE",
    "DraftViolation",
    "DraftViolations",
    "assert_dialogue_preserved",
    "assert_shot_dialogue_preserved",
    "assert_shot_markers_preserved",
    "canonicalize_reference_plan_lines",
    "collect_violations",
    "dialogue_speakers",
    "dialogue_spoken_seconds",
    "is_verbatim_source_anchor",
    "normative_lines",
    "render_violation_report",
    "validate_dialogue_load",
    "validate_shot_timeline",
    "validate_source_text_anchor",
    "validate_unit_text",
    "violation_items",
]
