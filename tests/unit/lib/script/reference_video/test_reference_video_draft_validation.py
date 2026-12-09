"""参考生视频扁平草稿结构的机械校验（script_plan / prompt_authoring 共用）。"""

import unicodedata

import pytest

from lib.script.draft_violation import violation_entries
from lib.script.reference_video.draft_validation import (
    DraftViolation,
    DraftViolations,
    assert_dialogue_preserved,
    assert_shot_markers_preserved,
    dialogue_speakers,
    normative_lines,
    project_director_shot_packing,
    validate_dialogue_load,
    validate_shot_timeline,
    validate_source_text_anchor,
    validate_unit_text,
    validate_v3_storyboard_prompt,
)

PROJECT = {
    "characters": {"李明": {}, "王五": {}},
    "scenes": {"酒馆": {}},
    "props": {"长剑": {}},
}


@pytest.mark.parametrize(
    ("cue", "require_cues", "expected_error"),
    [
        ("At 00:03.200, ", True, "dialogue_window_overflow"),
        ("At 00:01.800, ", True, "dialogue_window_overflow"),
        ("At 00:00.800, ", True, None),
        ("", True, "dialogue_cue_missing"),
        ("", False, None),
    ],
)
def test_v3_spoken_cue_budgets_actual_take_end(cue, require_cues, expected_error):
    text = (
        "summary: Whisper.\nretention_analysis: Interior.\neyeline_lock: Mother.\n"
        "dialogue_lock: One speaker.\ndetailed_description: Present time.\nSHOT EXECUTION\n"
        "[Shot 1] At 00:00.000,\n[Composite camera move] Fixed.\n"
        "[Action and performance] Turns to her mother.\n"
        f"[Spoken dialogue] {cue}@[昭昭]{{娘，我是不是说错了话。}}\n"
        "[Environmental response and sound] Room tone.\n"
        "Total duration and ending: 4 seconds.\nNegative prompt: None.\n"
        "overall_soundscape: Room tone.\nnon_diegetic_music: None."
    )

    def validate():
        validate_v3_storyboard_prompt(
            "E4U27", text, 4, project={"source_language": "zh"}, require_speech_cues=require_cues
        )

    if expected_error:
        with pytest.raises(DraftViolation) as caught:
            validate()
        assert caught.value.code == expected_error
    else:
        validate()


@pytest.mark.parametrize(("onset", "valid"), [("00:01.250", True), ("00:02.000", False), ("00:02.250", False)])
def test_v3_speech_can_cross_cut_but_must_begin_in_its_shot(onset, valid):
    shot_body = (
        "[Composite camera move] Fixed.\n"
        "[Action and performance] Holds.\n"
        "[Environmental response and sound] Room tone.\n"
    )
    text = (
        "summary: Question.\nretention_analysis: Interior.\neyeline_lock: Mother.\n"
        "dialogue_lock: One speaker.\ndetailed_description: Present time.\nSHOT EXECUTION\n"
        f"[Shot 1] At 00:00.000,\n{shot_body}"
        f"[Spoken dialogue] At {onset}, @[昭昭]{{娘，我是不是说错了话。}}\n"
        f"[Shot 2] At 00:02.000,\n{shot_body}"
        "Total duration and ending: 6 seconds.\nNegative prompt: None.\n"
        "overall_soundscape: Room tone.\nnon_diegetic_music: None."
    )
    if valid:
        validate_v3_storyboard_prompt("E4U27", text, 6, project={"source_language": "zh"}, require_speech_cues=True)
    else:
        with pytest.raises(DraftViolation) as caught:
            validate_v3_storyboard_prompt("E4U27", text, 6, project={"source_language": "zh"}, require_speech_cues=True)
        assert caught.value.code == "dialogue_cue_outside_shot"


def test_dialogue_budget_extends_supported_tier_without_rewriting_shots_or_dialogue():
    first = "@[甲]{一二三四五六七八九十。}"
    shots = [{"number": 1, "start_ms": 0, "frame": "A"}, {"number": 2, "start_ms": 1000, "frame": "B"}]
    placements = [{"source_line": 1, "duration_seconds": 2, "setup": "开场", "shots": shots, "handoff": "结束"}]
    packed = project_director_shot_packing(
        [first, "@[乙]{走。}"], placements, ["一段原文"], "zh", 5.0, supported_durations=[2, 4]
    )[0]
    assert packed["duration_seconds"] == 4
    assert "[Shot 2] At 00:02.450, [D2]" in packed["text"]
    assert first in packed["text"]
    assert shots[1]["start_ms"] == 1000


def test_packing_rounds_duration_once_after_all_speech_cut_shifts():
    director = [f"@[{speaker}]{{现在就走}}\n故事板定格：站在门口。" for speaker in ("甲", "乙", "丙")]
    shots = [{"number": index + 1, "start_ms": index * 1150} for index in range(3)]
    unit = {"source_line": 1, "duration_seconds": 10, "setup": "开场", "shots": shots, "handoff": "结束"}

    [packed] = project_director_shot_packing(director, [unit], ["原文"], "zh", 4, supported_durations=[10, 11])

    assert packed["duration_seconds"] == 11
    assert "[Shot 2] At 00:01.250, [D2]" in packed["text"]
    assert "[Shot 3] At 00:02.500, [D3]" in packed["text"]


@pytest.mark.parametrize(
    ("prefix", "expected_duration"),
    [("[Native inner monologue] ", 4), ("[Inner monologue] ", 3)],
)
def test_packing_reserves_native_take_end_without_charging_it_to_post_audio(prefix, expected_duration):
    line = f"{prefix}@[甲]{{一二三四五六七八九十。}}"
    placements = [
        {
            "source_line": 1,
            "duration_seconds": 3,
            "setup": "开场",
            "shots": [{"number": 1, "start_ms": 0, "frame": "A"}],
            "handoff": "结束",
        }
    ]
    [packed] = project_director_shot_packing([line], placements, ["原文"], "zh", 5, supported_durations=[3, 4])
    assert packed["duration_seconds"] == expected_duration
    assert line in packed["text"]


def test_packing_splits_voice_references_at_existing_shot_cuts():
    shots = [{"number": i, "start_ms": (i - 1) * 1500, "frame": "Still"} for i in range(1, 4)]
    unit = {"source_line": 1, "duration_seconds": 6, "setup": "开场", "shots": shots, "handoff": "结束"}
    director = ["@[甲/披风]{走。}", "@[甲]{慢点。}", "@[乙]{等等。}"]
    packed = project_director_shot_packing(
        director,
        [unit],
        ["原文", "回应"],
        supported_durations=[4, 6],
        voice_reference_seconds={"甲": 8.0, "乙": 7.1},
        voice_reference_limit_seconds=15.0,
        shot_source_lines={3: 2},
    )
    assert [(take["last_director_shot"], take["duration_seconds"]) for take in packed] == [(2, 4), (3, 4)]
    assert packed[0]["text"].startswith("开场")
    assert "D2 结束状态" in packed[0]["text"]
    assert "[Shot 1] At 00:00.000, [D3]" in packed[1]["text"]
    assert packed[1]["text"].endswith("段末交接：结束")
    assert packed[1]["source_text"] == "回应"
    assert shots[2]["start_ms"] == 3000
    assert (
        len(
            project_director_shot_packing(
                director,
                [unit],
                ["原文"],
                voice_reference_seconds={"甲": 8.0, "乙": 7.0},
                voice_reference_limit_seconds=15.0,
            )
        )
        == 1
    )
    with pytest.raises(ValueError, match=r"D1.*15\.100s"):
        project_director_shot_packing(
            ["@[甲]{走。} @[乙]{等等。}", *director[1:]],
            [unit],
            ["原文"],
            voice_reference_seconds={"甲": 8.0, "乙": 7.1},
            voice_reference_limit_seconds=15.0,
        )


DERIVATIVE_PROJECT = {
    "characters": {"李明": {"derivatives": {"劲装": {}}}, "王五": {}},
    "scenes": {"酒馆": {}},
    "props": {"长剑": {}},
}

_NAME_NFC = unicodedata.normalize("NFC", "Hiếu")
_NAME_NFD = unicodedata.normalize("NFD", "Hiếu")


class TestSourceTextAnchor:
    def test_verbatim_substring_accepted(self):
        assert (
            validate_source_text_anchor("unit E1U01", "李明推开酒馆的门", "夜色深沉。李明推开酒馆的门，环视四周。")
            is None
        )

    def test_whitespace_differences_tolerated(self):
        """空白折叠后比对：换行 / 缩进的还原不可靠，但删字改字必须被抓住。"""
        assert (
            validate_source_text_anchor("unit E1U01", "李明推开\n  酒馆的门", "李明推开 酒馆的门，环视四周。") is None
        )

    def test_unicode_form_differences_tolerated(self):
        """源文以 NFD 落盘、模型回写 NFC（组合附加符语种常见）不算改写：两侧先归一到 NFC。"""
        novel = unicodedata.normalize("NFD", "Anh ấy mở cửa quán rượu.")
        anchor = unicodedata.normalize("NFC", "Anh ấy mở cửa")
        assert validate_source_text_anchor("unit E1U01", anchor, novel) is None

    def test_rewritten_text_rejected(self):
        with pytest.raises(DraftViolation, match="不是小说原文的逐字片段"):
            validate_source_text_anchor("unit E1U01", "李明走进了酒馆", "李明推开酒馆的门。")

    def test_blank_anchor_rejected(self):
        with pytest.raises(DraftViolation, match="source_text 为空"):
            validate_source_text_anchor("unit E1U01", "   ", "李明推开酒馆的门。")


class TestUnitText:
    @pytest.mark.parametrize(("limit", "blocked"), [(1, True), (2, False), (None, False)])
    def test_speaker_limit(self, limit, blocked):
        text = "门开了\n@[李明]{走。}\n@[王五]{好。}"
        if blocked:
            with pytest.raises(DraftViolation, match="说话人数 2 超过模型参考音频段数上限 1") as exc:
                validate_unit_text("unit E1U01", text, PROJECT, max_refs=None, max_speakers=limit)
            assert exc.value.code == "speakers_over_limit"
            assert exc.value.label == "unit E1U01"
        else:
            assert validate_unit_text("unit E1U01", text, PROJECT, max_refs=None, max_speakers=limit) == []

    def test_speaker_limit_counts_identity_once(self):
        text = "门开了\n@[李明]{走。}\n@[李明/劲装]{快走。}"
        assert validate_unit_text("unit E1U01", text, DERIVATIVE_PROJECT, max_refs=None, max_speakers=1) == []

    def test_mixed_speech_is_a_structured_planning_violation(self):
        with pytest.raises(DraftViolations) as exc_info:
            validate_unit_text(
                "unit E1U01",
                "镜头1：门被推开\n@[李明]：{快走。}\n{风吹过旷野。}",
                PROJECT,
                max_refs=None,
            )

        problem = exc_info.value.items[0]
        assert problem.code == "mixed_speech"
        assert problem.label == "unit E1U01"
        assert violation_entries([problem]) == [
            {
                "code": "mixed_speech",
                "label": "unit E1U01",
                "message": str(problem),
                "line": None,
                "locations": [
                    {"path": ["text"], "line": 1},
                    {"path": ["text"], "line": 2},
                ],
                "reason": "character_and_narrator_mixed",
                "action": "replan_unit",
                "params": {"label": "unit E1U01", "location": "text:2, text:3"},
            }
        ]
        assert "character_and_narrator_mixed" in str(problem)
        assert "replan_unit" in str(problem)

    def test_derives_references_in_first_mention_order(self):
        refs = validate_unit_text(
            "unit E1U01",
            "@[李明] 推开 @[酒馆] 的门\n@[李明] 放下 @[长剑]",
            PROJECT,
            max_refs=None,
        )
        assert [(r.type, r.name) for r in refs] == [
            ("character", "李明"),
            ("scene", "酒馆"),
            ("prop", "长剑"),
        ]

    def test_dialogue_speaker_not_a_reference_image(self):
        """台词记号的说话人位只驱动音色声明，不进参考图（画外说话的角色不该被画进来）。"""
        refs = validate_unit_text("unit E1U01", "镜头1：门在风里晃动\n@[李明]：{我来了。}", PROJECT, max_refs=None)
        assert refs == []

    def test_blank_text_rejected(self):
        with pytest.raises(DraftViolation, match="正文为空"):
            validate_unit_text("unit E1U01", "   \n  ", PROJECT, max_refs=None)

    def test_unclosed_brace_rejected(self):
        with pytest.raises(DraftViolation, match="未闭合的花括号") as exc_info:
            validate_unit_text("unit E1U01", "镜头1：@[李明] 说 {我来了", PROJECT, max_refs=None)
        assert exc_info.value.line == 0

    def test_fullwidth_braces_rejected_carries_line(self):
        with pytest.raises(DraftViolation, match="全角花括号") as exc_info:
            validate_unit_text("unit E1U01", "镜头1：门开了\n@[李明]：｛我来了。｝", PROJECT, max_refs=None)
        assert exc_info.value.line == 1

    def test_brace_in_description_rejected(self):
        """没被识别成发声记号的花括号仍判违约：空台词会派生出没有内容的发声。"""
        with pytest.raises(DraftViolation, match="画面描述里使用了花括号"):
            validate_unit_text("unit E1U01", "镜头1：@[李明] 推门，音量 {}", PROJECT, max_refs=None)

    def test_inline_speech_marks_are_accepted(self):
        """台词与画外音写在同一行的画面描述之后照常放行；说话人位不进参考图。"""
        refs = validate_unit_text(
            "unit E1U01", "镜头1：@[李明] 推开 @[酒馆] 木门。@[李明]{我来了}", PROJECT, max_refs=None
        )
        assert [r.name for r in refs] == ["李明", "酒馆"]

    def test_unregistered_mention_rejected(self):
        with pytest.raises(DraftViolation, match="未登记的资产名"):
            validate_unit_text("unit E1U01", "镜头1：@[路人甲] 走过", PROJECT, max_refs=None)

    def test_unregistered_speaker_rejected(self):
        with pytest.raises(DraftViolation, match="说话人未登记"):
            validate_unit_text("unit E1U01", "镜头1：门开了\n@[无名氏]：{我来了。}", PROJECT, max_refs=None)

    def test_registered_derivative_accepted_in_a_mention_and_in_the_speaker_slot(self):
        """``@[角色/衍生]`` 与 ``@[角色/衍生]{台词}``：登记过的衍生两处都放行。"""
        refs = validate_unit_text(
            "unit E1U01", "镜头1：@[李明/劲装] 推门。@[李明/劲装]{我来了}", DERIVATIVE_PROJECT, max_refs=None
        )

        assert [(r.type, r.name) for r in refs] == [("character", "李明/劲装")]

    def test_unregistered_derivative_in_a_mention_rejected(self):
        with pytest.raises(DraftViolation, match="未登记的资产名"):
            validate_unit_text("unit E1U01", "镜头1：@[李明/夜行衣] 推门", DERIVATIVE_PROJECT, max_refs=None)

    def test_unregistered_derivative_in_the_speaker_slot_rejected(self):
        """说话人位不进参考图派生，未登记的事实要在这里单独抓住。"""
        with pytest.raises(DraftViolation, match="写了该角色没有的衍生") as excinfo:
            validate_unit_text("unit E1U01", "镜头1：门开了\n@[李明/夜行衣]{我来了}", DERIVATIVE_PROJECT, max_refs=None)

        assert excinfo.value.code == "unregistered_speaker_derivative"

    def test_derivative_speaker_is_the_base_character(self):
        """衍生说话仍绑本体的声音，故 speaker 位不因写了衍生而被判未登记角色。"""
        assert dialogue_speakers("@[李明/劲装]{我来了}") == ["李明"]

    @pytest.mark.parametrize("registered", [_NAME_NFC, _NAME_NFD], ids=["登记NFC", "登记NFD"])
    @pytest.mark.parametrize("written", [_NAME_NFC, _NAME_NFD], ids=["出场NFC", "出场NFD"])
    def test_combining_char_name_passes_in_every_encoding_pairing(self, registered: str, written: str):
        """组合字符角色名的四种 NFC/NFD 配对判定一致：肉眼同字，不该有任一组合被判未登记。

        画面描述 mention 与台词记号说话人同时出现——两者走不同的比对点（引用派生 / 说话人登记），
        任一处漏归一都会在这里以不同的违约 code 冒出来。
        """
        project = {"characters": {registered: {}}, "scenes": {}, "props": {}}
        text = f"镜头1：@[{written}] 推门而入\n@[{written}]：{{Tôi đến rồi.}}"

        refs = validate_unit_text("unit E1U01", text, project, max_refs=None)

        assert [(r.type, r.name) for r in refs] == [("character", _NAME_NFC)]

    def test_unregistered_mention_still_rejected_after_normalization(self):
        """归一只消除编码形式差异，不放宽登记判定：真没登记的名字照常拒。"""
        project = {"characters": {_NAME_NFC: {}}, "scenes": {}, "props": {}}
        with pytest.raises(DraftViolation, match="未登记的资产名"):
            validate_unit_text("unit E1U01", f"镜头1：@[{_NAME_NFD}Ⅱ] 推门而入", project, max_refs=None)

    def test_over_max_refs_rejected(self):
        with pytest.raises(DraftViolation, match="超过模型上限"):
            validate_unit_text("unit E1U01", "镜头1：@[李明] 与 @[王五] 在 @[酒馆]", PROJECT, max_refs=2)

    def test_fullwidth_braces_rejected(self):
        """全角花括号不被发声记号语法识别，放行会让台词静默降级成描述、说话人反被派生成参考图。"""
        with pytest.raises(DraftViolation, match="全角花括号"):
            validate_unit_text("unit E1U01", "镜头1：门开了\n@[李明]：｛我来了。｝", PROJECT, max_refs=None)

    def test_dialogue_without_braces_rejected(self):
        """漏花括号的台词会被当成画面描述：台词整句消失、说话人反被派生成参考图。"""
        with pytest.raises(DraftViolation, match="台词写法不合法"):
            validate_unit_text("unit E1U01", "镜头1：门开了\n@[李明]：我来了。", PROJECT, max_refs=None)

    def test_dialogue_followed_by_description_is_accepted(self):
        """行首台词后接描述不再判违约：记号可写在行内任意位置，其余是画面描述。"""
        refs = validate_unit_text("unit E1U01", "镜头1：门开了\n@[李明]：{我来了}，然后转身", PROJECT, max_refs=None)
        assert [r.name for r in refs] == []

    def test_non_character_mention_with_colon_is_a_description(self):
        """场景 / 道具做小标题是合法的画面描述写法，不能按「@[名称]：」形态一概判成写坏的台词。"""
        refs = validate_unit_text("unit E1U01", "镜头1：@[酒馆]：木门被风吹开，灯笼摇晃", PROJECT, max_refs=None)
        assert [(r.type, r.name) for r in refs] == [("scene", "酒馆")]

    def test_fullwidth_mention_delimiters_rejected(self):
        """全角 `＠` / `［］` 不被 mention 语法识别：参考图会从视频请求里静默消失。"""
        with pytest.raises(DraftViolation, match="写坏的资产引用"):
            validate_unit_text("unit E1U01", "镜头1：@［李明］ 推开门", PROJECT, max_refs=None)

    def test_malformed_mention_rejected(self):
        """写坏的 `@[` 既不进 references，又会原样进入供应商请求（渲染只替换认得的 mention）。"""
        with pytest.raises(DraftViolation, match="写坏的资产引用"):
            validate_unit_text("unit E1U01", "镜头1：@[李明 推开门", PROJECT, max_refs=None)

    def test_empty_mention_rejected(self):
        with pytest.raises(DraftViolation, match="写坏的资产引用"):
            validate_unit_text("unit E1U01", "镜头1：@[] 推开门", PROJECT, max_refs=None)

    def test_dialogue_only_text_rejected(self):
        """只有台词的正文没有可生成的画面：画面是 unit 要产出的东西，不能只有声音。"""
        with pytest.raises(DraftViolation, match="没有画面描述"):
            validate_unit_text("unit E1U01", "@[李明]：{我来了。}\n{风吹过。}", PROJECT, max_refs=None)

    def test_dialogue_written_on_shot_header_line_is_normative(self):
        """写在 ``镜头N：`` 同一行的台词在切分后就是规范行，判定须在剥 header 之后。"""
        refs = validate_unit_text("unit E1U01", "镜头1：@[李明]：{我来了。}\n门在风里晃动", PROJECT, max_refs=None)
        assert refs == []


class TestDialogueLoad:
    def test_within_budget_accepted(self):
        assert validate_dialogue_load("unit E1U01", "镜头1：门开了\n@[李明]：{我来了。}", 4, "zh") is None

    def test_overload_rejected(self):
        long_line = "这是一段非常长的台词" * 6
        with pytest.raises(DraftViolation, match="超过该 unit"):
            validate_dialogue_load("unit E1U01", f"镜头1：门开了\n@[李明]：{{{long_line}}}", 4, "zh")

    def test_tolerance_admits_slight_overrun(self):
        """宽容系数内放行：语速是统计估算，「刚好写满」的正常产出不该被判违约。"""
        line = "一二三四五六七八九十一二三四五六七八九十。"
        assert validate_dialogue_load("unit E1U01", f"@[李明]：{{{line}}}", 4, "zh") is None

    def test_voiceover_counts_toward_budget(self):
        long_line = "画外音很长很长的一段" * 6
        with pytest.raises(DraftViolation, match="超过该 unit"):
            validate_dialogue_load("unit E1U01", f"镜头1：空镜\n{{{long_line}}}", 4, "zh")

    def test_project_override_changes_budget(self):
        """项目级语速覆盖生效：同一段台词在慢速覆盖下判超载、在快速覆盖下放行。"""
        text = "镜头1：门开了\n@[李明]：{一二三四五六七八九十一二三四五六七八九十。}"
        with pytest.raises(DraftViolation, match="超过该 unit"):
            validate_dialogue_load("unit E1U01", text, 4, "zh", 2.0)
        validate_dialogue_load("unit E1U01", text, 4, "zh", 10.0)

    def test_non_string_language_falls_back_to_default_rate(self):
        """project.json 的 source_language 可能是脏数据：估算按默认语速走，不抛 AttributeError。"""
        assert validate_dialogue_load("unit E1U01", "@[李明]：{我来了。}", 4, 123) is None

    def test_normalizes_unicode_before_estimating(self):
        """NFD 台词先归一再估：组合附加符会被词计数拆成多个单位，不归一会把念得完的 unit 判超载。"""
        line = "Anh ấy mở cửa quán rượu ngay lập tức"
        text = f"镜头1：@[李明] 推门\n@[李明]：{{{unicodedata.normalize('NFD', line)}}}"
        assert validate_dialogue_load("unit E1U01", text, 4, "vi") is None


class TestNormativeLines:
    def test_extracts_dialogue_and_voiceover_in_order(self):
        text = "镜头1：门开了\n@[李明]：{我来了。}\n{夜色深沉。}"
        assert normative_lines(text) == [
            ("dialogue", "李明", "我来了。"),
            ("voiceover", "", "夜色深沉。"),
        ]

    def test_dialogue_speakers_deduped_in_first_seen_order(self):
        text = "@[王五]：{在。}\n@[李明]：{我来了。}\n@[王五]：{知道了。}"
        assert dialogue_speakers(text) == ["王五", "李明"]


class TestDialoguePreserved:
    SCRIPT_PLAN = "镜头1：@[李明] 推门\n@[李明]：{我来了。}"

    def test_description_expansion_accepted(self):
        assert_dialogue_preserved(
            "unit E1U01",
            self.SCRIPT_PLAN,
            "镜头1：中景，平视。@[李明] 推开 @[酒馆] 的门，跨过门槛\n@[李明]：{我来了。}",
        )

    def test_unicode_form_difference_not_a_rewrite(self):
        """script_plan 存 NFD、prompt_authoring 回写 NFC 是纯编码差异，不该把已付费的展开判成改词。"""
        line = "Anh ấy mở cửa"
        script_plan = f"镜头1：@[李明] 推门\n@[李明]：{{{unicodedata.normalize('NFD', line)}}}"
        prompt_authoring = f"镜头1：中景。@[李明] 推开木门\n@[李明]：{{{unicodedata.normalize('NFC', line)}}}"
        assert_dialogue_preserved("unit E1U01", script_plan, prompt_authoring)

    def test_rewritten_dialogue_rejected(self):
        with pytest.raises(DraftViolation, match="第 1 条台词被改写"):
            assert_dialogue_preserved("unit E1U01", self.SCRIPT_PLAN, "镜头1：@[李明] 推门\n@[李明]：{我到了。}")

    def test_speaker_change_rejected(self):
        with pytest.raises(DraftViolation, match="第 1 条台词被改写"):
            assert_dialogue_preserved("unit E1U01", self.SCRIPT_PLAN, "镜头1：@[李明] 推门\n@[王五]：{我来了。}")

    def test_delivery_change_reports_what_changed_when_words_match(self):
        with pytest.raises(DraftViolation, match=r"\[Native inner monologue\] @\[李明\]\{我来了。\}"):
            assert_dialogue_preserved("unit E1U01", "[Native inner monologue] @[李明]{我来了。}", self.SCRIPT_PLAN)

    def test_added_dialogue_rejected(self):
        with pytest.raises(DraftViolation, match="台词条数被改动"):
            assert_dialogue_preserved(
                "unit E1U01", self.SCRIPT_PLAN, "镜头1：@[李明] 推门\n@[李明]：{我来了。}\n{夜色深沉。}"
            )

    def test_dropped_dialogue_rejected(self):
        with pytest.raises(DraftViolation, match="台词条数被改动"):
            assert_dialogue_preserved("unit E1U01", self.SCRIPT_PLAN, "镜头1：@[李明] 推门")


@pytest.mark.parametrize(
    ("timeline", "valid"),
    [
        ("掀盖后看反应", True),
        ("[Shot 1] 掀盖\n[Shot 2] At 00:02.625, 看桶内", True),
        ("[Shot 1] 掀盖\n[Shot 2] At 00:02.625, 看桶内\n[Shot 3] 看反应", True),
        ("[Shot 1] At 00:00.000\n[Shot 2] At 00:00.001", True),
        ("[Shot 1] At 00:00.001", False),
        ("[Shot 1]\n[Shot 2] At 00:06.000", False),
        ("[Shot 1]\n[Shot 2] At 00:02.000\n[Shot 3] At 00:01.000", False),
        ("[Shot 1]\n[Shot 2] At 00:02.000\n[Shot 2] At 00:03.000", False),
        ("[Shot 1] At 00:00.000\n[Shot 2] At 00:02.000\n[Shot 3]", False),
    ],
)
def test_segment_shot_timeline(timeline, valid):
    if valid:
        validate_shot_timeline("unit E1U01", timeline, 6)
    else:
        with pytest.raises(DraftViolation) as exc:
            validate_shot_timeline("unit E1U01", timeline, 6)
        assert exc.value.code == "shot_timeline_invalid"


class TestShotMarkersPreserved:
    plan = "[Shot 1] 掀盖\n[Shot 2] At 00:02.625, 看桶内\n[Shot 3] At 00:04.333, 看反应"

    def test_shots_are_kept_when_prose_is_expanded(self):
        authored = "[Shot 1] 平视拍完掀盖。\n  [Shot 2] At  00:02.625, 俯拍豆腐。\n[Shot 3] At 00:04.333, 近景反应。"
        assert_shot_markers_preserved("unit E1U03", self.plan, authored)

    def test_unmarked_clips_can_gain_shots(self):
        assert_shot_markers_preserved("unit E1U03", "掀开木盖，切桶内和反应", self.plan)

    @pytest.mark.parametrize(
        "authored",
        [
            "[Shot 1] 掀盖到看到桶内，全程固定机位。",
            "[Shot 1] 掀盖\n[Shot 2] At 00:02.666, 看桶内\n[Shot 3] At 00:04.333, 看反应",
            "[Shot 1] 掀盖\n[Shot 3] At 00:04.333, 看反应\n[Shot 2] At 00:02.625, 看桶内",
        ],
    )
    def test_missing_retimed_or_reordered_shots_are_rejected(self, authored):
        with pytest.raises(DraftViolation, match="逐镜标记被改动") as error:
            assert_shot_markers_preserved("unit E1U03", self.plan, authored)
        assert error.value.code == "shot_markers_changed"


class TestNeutralLayerReexport:
    """违约条目类型的定义处是路线中立的 ``lib.script.draft_violation``，本模块只再导出。

    分叉成两份类型定义时，``except DraftViolation`` 会按导入路径的不同静默漏接一半——三条
    路线的校验器与草稿信封都在同一条 except 上。import-linter 的「路线中立层不依赖参考
    生视频子包」契约管方向，本用例管同一性。
    """

    def test_symbols_are_the_neutral_layer_objects(self):
        from lib.script import draft_violation
        from lib.script.reference_video import draft_validation

        assert draft_validation.DraftViolation is draft_violation.DraftViolation
        assert draft_validation.DraftViolations is draft_violation.DraftViolations
        assert draft_validation.collect_violations is draft_violation.collect_violations
        assert draft_validation.render_violation_report is draft_violation.render_violation_report
        assert draft_validation.violation_items is draft_violation.violation_items


def test_locked_source_line_may_cross_shots_without_changing_owner_or_order():
    from lib.script.reference_video.source_dialogue import trace_locked_dialogue

    lock = ("dialogue", "阿青", "先等等，把门关上。", 2, "阻止离开")
    parts = ["@[阿青]{先等等，}", "@[阿青]{把门关上。}"]
    missing, coverage, extras = trace_locked_dialogue(parts, [lock])
    assert missing == []
    assert extras == []
    assert coverage[0]["shots"] == [1, 2]
    assert trace_locked_dialogue(parts[::-1], [lock])[0] == [lock]
    assert trace_locked_dialogue([parts[0], parts[1].replace("阿青", "老吴")], [lock])[0] == [lock]
    assert trace_locked_dialogue([parts[0], "[Inner monologue] " + parts[1]], [lock])[0] == [lock]
    assert trace_locked_dialogue(parts * 2, [lock, lock])[2] == []
    assert trace_locked_dialogue(parts * 2, [lock])[2] == [{"shots": [3, 4], "cue": "@[阿青]{先等等，把门关上。}"}]


def test_h3_authoring_restores_execution_heading_and_checks_speech_in_original_shot():
    from lib.script.reference_video.draft_validation import (
        assert_shot_dialogue_preserved,
        canonicalize_v3_shot_headings,
    )

    plan = "[Shot 1] At 00:00.000, [D1]\n@[甲]{门开了。}\n[Shot 2] At 00:02.000, [D2]"
    draft = "detailed_description:\n[Shot 1] 门开\n[Shot 2] 发现来人\n@[甲]{门开了。}\nTotal duration and ending: 5s"
    normalized = canonicalize_v3_shot_headings(plan, draft)
    assert "detailed_description:\nSHOT EXECUTION\n[Shot 1] At 00:00.000, [D1]" in normalized
    assert_dialogue_preserved("E1U01", plan, normalized)
    with pytest.raises(DraftViolation, match="第 1 镜"):
        assert_shot_dialogue_preserved("E1U01", plan, normalized)


def test_h3_authoring_carries_locked_and_compound_camera_moves_into_their_shots():
    from lib.script.reference_video.draft_validation import canonicalize_v3_shot_headings

    plan = (
        "[Shot 1] At 00:00.000, [D8]\nCamera movement: Camera remains locked off.\n"
        "[Shot 2] At 00:02.000, [D9]\n"
        "Camera movement: Truck left slowly beside the courier, then tilt down to her hand."
    )
    draft = (
        "[Shot 1] Listen\n[Composite camera move] Over-shoulder, focus on the eyes.\n"
        "[Shot 2] Reveal\n[Composite camera move] Low near the table."
    )
    text = canonicalize_v3_shot_headings(plan, draft)
    assert "[Composite camera move] Camera remains locked off. Over-shoulder" in text
    assert "[Composite camera move] Truck left slowly beside the courier, then tilt down to her hand. Low" in text
    assert canonicalize_v3_shot_headings(plan, text) == text


def test_dialogue_source_candidates_keep_unquoted_screenplay_body_and_line_number():
    from lib.script.reference_video.source_dialogue import Quotation, source_quotations

    source = "门口\n\n小满（画外）：快来。\n阿禾：“你在哪？”"
    assert source_quotations(source, screenplay=True, characters={"小满": {}, "阿禾": {}}) == [
        Quotation(2, "快来。", "小满", "offscreen_dialogue"),
        Quotation(3, "你在哪？", "阿禾"),
    ]
    assert source_quotations(source) == [Quotation(3, "你在哪？")]
    ambiguous = {"甲": {"aliases": ["小满"]}, "乙": {"aliases": ["小满"]}}
    assert source_quotations("小满：快来。", screenplay=True, characters=ambiguous) == [Quotation(1, "快来。")]
