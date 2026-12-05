from copy import deepcopy
from unittest.mock import AsyncMock

import pytest

from lib.script.plan_new_assets import canonicalize_execution_asset_mentions
from lib.script.reference_video.draft_validation import (
    canonicalize_v3_shot_headings,
    project_director_shot_packing,
    render_direction_coverage,
)
from lib.script.storyboard_sequence import segment_storyboard_neighbor_context, segment_storyboard_shot_count
from server.services.tasks.director_repair import (
    DirectionEdits,
    DirectionVerification,
    apply_direction_edits,
    review_and_repair_direction,
)

DIRECTION = {
    "arc": "窗外的人听见同伴回应",
    "scenes": [
        {
            "title": "天井",
            "staging": "夯土墙横在两个人之间",
            "shots": ["听见敲窗声", "贴着墙靠近窗台", "镜头留在手上，@[阿洛]{是我。}"],
        },
        {"title": "窗后", "staging": "从窗内观察", "shots": ["隔窗看到伸出的手掌"]},
    ],
}
SOURCE = "她先听见有人敲窗。\n\n阿洛答：是我。\n她从窗里看见一只手掌。"
ISSUES = [{"shots": [2], "problem": "缺少窗户与人物的地理关系"}]
EDITS = [
    {
        "first": 2,
        "last": 2,
        "shots": [
            {"direction": "反打建立窗户和墙的位置", "speech": []},
            {"direction": "她贴墙移到窗台下", "speech": []},
        ],
        "reason": "建立距离",
    }
]
BEATS = [
    {"source_line": 1, "fact": "敲窗引起她的注意", "required": True, "shots": [1], "evidence": "敲窗声"},
    {"source_line": 2, "fact": "认出阿洛", "required": True, "shots": [3], "evidence": "阿洛原声回应"},
    {"source_line": 3, "fact": "窗内看见手掌", "required": True, "shots": [4], "evidence": "从窗内拍手掌"},
]
AUDITED_BEATS = [
    {**beat, "source_quote": quote} for beat, quote in zip(BEATS, ["有人敲窗", "是我。", "看见一只手掌"], strict=True)
]


@pytest.mark.asyncio
@pytest.mark.parametrize("regression", [False, True])
async def test_independent_full_review_protects_existing_story_beats(regression):
    baseline = deepcopy(DIRECTION)
    checks = [
        {"beat": 1, "shots": [1], "evidence": "敲窗声", "sufficient": True},
        {"beat": 2, "shots": [4], "evidence": "阿洛回应", "sufficient": True},
        {
            "beat": 3,
            "shots": [] if regression else [5],
            "evidence": "切到窗内前已错过伸手" if regression else "隔窗来人伸手",
            "sufficient": not regression,
        },
    ]
    review = AsyncMock(
        side_effect=[{"coverage": AUDITED_BEATS, "blocking": ISSUES}, {"checks": checks, "blocking": []}]
    )
    extra_edit = {**EDITS[0], "first": 4, "last": 4, "shots": [{"direction": "把结局改成关窗", "speech": []}]}
    direct = AsyncMock(return_value={"edits": [*EDITS, extra_edit]})
    timing = {"source_language": "zh", "speech_rate_override": 1.0}
    if regression:
        with pytest.raises(ValueError, match="L3 窗内看见手掌"):
            await review_and_repair_direction(baseline, SOURCE, ["阿洛"], None, review, direct, **timing)
    else:
        result = await review_and_repair_direction(baseline, SOURCE, ["阿洛"], None, review, direct, **timing)
        assert result["scenes"][0]["shots"] == [
            DIRECTION["scenes"][0]["shots"][0],
            *(shot["direction"] for shot in EDITS[0]["shots"]),
            DIRECTION["scenes"][0]["shots"][2],
        ]
        assert result["scenes"][1] == DIRECTION["scenes"][1]
        assert [beat["shots"] for beat in result["coverage"]] == [[1], [4], [5]]
    assert baseline == DIRECTION
    assert direct.await_args.args[1] is DirectionEdits
    verify_prompt, schema = review.await_args.args
    assert schema is DirectionVerification
    assert "[D5] 隔窗看到伸出的手掌" in verify_prompt
    assert "[D4]（发声：现场台词，自然语速约 3.0 秒）" in verify_prompt
    assert "程序保留这些未授权区间的原镜" in verify_prompt
    assert "L3: 她从窗里看见一只手掌。" in verify_prompt


def test_repair_cannot_change_a_shot_outside_its_independent_scope():
    with pytest.raises(ValueError, match="越界"):
        apply_direction_edits(DIRECTION, [{**EDITS[0], "first": 1}], ISSUES, ["阿洛"])


@pytest.mark.parametrize(
    ("visual", "speech", "error"),
    [("她探出去，@[另一人]{是我。}", [1], "擅写发声"), ("她探出去", [], "缺失、重复或重排原对白")],
)
def test_repair_cannot_omit_or_change_the_original_line(visual, speech, error):
    edit = {**EDITS[0], "first": 3, "last": 3, "shots": [{"direction": visual, "speech": speech}]}
    with pytest.raises(ValueError, match=error):
        apply_direction_edits(DIRECTION, [edit], [{"shots": [3]}], ["阿洛"])


def test_repair_program_inserts_original_speech_into_replacement_shot():
    direction = deepcopy(DIRECTION)
    direction["scenes"][0]["shots"][2] = "镜头留在手上，@阿洛{是我。}"
    edit = {
        **EDITS[0],
        "first": 3,
        "last": 3,
        "shots": [{"direction": "她听向窗缝", "speech": []}, {"direction": "从窗内切向阿洛", "speech": [1]}],
    }
    result = apply_direction_edits(direction, [edit], [{"shots": [3]}], [])
    assert result["scenes"][0]["shots"][-2:] == ["她听向窗缝", "从窗内切向阿洛\n@[阿洛]{是我。}"]


@pytest.mark.asyncio
async def test_unfounded_dialogue_is_rejected_before_spending_on_a_repair():
    review = AsyncMock(
        return_value={
            "coverage": AUDITED_BEATS,
            "blocking": [
                {
                    **ISSUES[0],
                    "missing_speech": {"shot": 2, "source_line": 1, "speaker": "", "text": "一段原文没有的解释"},
                }
            ],
        }
    )
    direct = AsyncMock()
    with pytest.raises(ValueError, match="无效的原文行或镜号"):
        await review_and_repair_direction(DIRECTION, SOURCE, ["阿洛"], None, review, direct)
    direct.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("correct_on_retry", [True, False])
async def test_director_review_rejects_misanchored_single_scene_approval(correct_on_retry):
    invalid = {"coverage": [{**AUDITED_BEATS[0], "source_line": 2}], "blocking": []}
    valid = {"coverage": AUDITED_BEATS, "blocking": []}
    review = AsyncMock(side_effect=[invalid, valid if correct_on_retry else invalid])
    direct = AsyncMock()
    if correct_on_retry:
        result = await review_and_repair_direction(DIRECTION, SOURCE, ["阿洛"], None, review, direct)
        assert result["coverage"] == BEATS
    else:
        with pytest.raises(ValueError, match="导演预审证据不完整"):
            await review_and_repair_direction(DIRECTION, SOURCE, ["阿洛"], None, review, direct)
    prompt = review.await_args.args[0]
    assert "L2 的引文未命中" in prompt
    assert "「窗后」D4–D4" in prompt
    direct.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("include_staging", [False, True])
async def test_followup_repair_targets_candidate_shot_and_preserves_the_first_fix(include_staging):
    checks = [
        {"beat": beat, "shots": [shot], "evidence": "有对应镜头", "sufficient": True}
        for beat, shot in [(1, 1), (2, 4), (3, 5)]
    ]
    review = AsyncMock(
        side_effect=[
            {"coverage": AUDITED_BEATS, "blocking": ISSUES},
            {
                "checks": checks,
                "blocking": ["D5 手需已伸出再入画"],
                "repair_shots": [5],
                "repair_staging": [5] if include_staging else [],
            },
            {"checks": checks, "blocking": []},
        ]
    )
    new_scene_shot = "从窗内看到已经伸出的手掌"
    new_staging = "从窗内拍已经伸出的手掌" if include_staging else ""
    direct = AsyncMock(
        side_effect=[
            {"edits": EDITS},
            {
                "edits": [
                    {
                        "first": 5,
                        "last": 5,
                        "shots": [{"direction": new_scene_shot, "speech": []}],
                        "reason": "保持伸手已发生",
                        "staging": new_staging,
                    }
                ]
            },
        ]
    )
    result = await review_and_repair_direction(DIRECTION, SOURCE, ["阿洛"], None, review, direct)
    assert result["scenes"][0]["shots"][1:3] == ["反打建立窗户和墙的位置", "她贴墙移到窗台下"]
    assert result["scenes"][1]["shots"] == [new_scene_shot]
    assert result["scenes"][1]["staging"] == (new_staging or DIRECTION["scenes"][1]["staging"])
    assert [beat["shots"] for beat in result["coverage"]] == [[1], [4], [5]]


def test_repair_restores_an_independently_located_source_line():
    direction = deepcopy(DIRECTION)
    direction["scenes"][0]["shots"][2] = "阿洛说：是我。"
    issue = {
        "shots": [3],
        "missing_speech": {"shot": 3, "source_line": 2, "speaker": "阿洛", "text": "是我。"},
    }
    edit = {**EDITS[0], "first": 3, "last": 3, "shots": [{"direction": "阿洛朝窗缝说话", "speech": [1]}]}
    result = apply_direction_edits(direction, [edit], [issue], [])
    assert result["scenes"][0]["shots"][2] == "阿洛朝窗缝说话\n@[阿洛]{是我。}"


def test_selected_segment_receives_only_its_required_director_beats():
    direction = {**DIRECTION, "coverage": [*BEATS, {**BEATS[1], "fact": "可省略", "required": False}]}
    assert render_direction_coverage(direction, "场景\n[Shot 1] At 00:00.000, [D3]\n响起回应。") == "L2｜D3｜认出阿洛"


def test_director_shot_identity_survives_h3_authoring():
    direction = {**DIRECTION, "coverage": BEATS}
    plan = "[Shot 1] At 00:00.000, [D3]\n响起回应。"
    authored = canonicalize_v3_shot_headings(plan, "[Shot 1] At 00:00.000, [D99] Show the hand against the door.")
    assert authored == "[Shot 1] At 00:00.000, [D3] Show the hand against the door."
    assert render_direction_coverage(direction, authored) == "L2｜D3｜认出阿洛"


def test_h3_authoring_carries_the_locked_shot_assets():
    plan = "[Shot 1] At 00:00.000, [D3]\n望进窗内。\n本镜参考：@[阿洛]、@[旧窗]"
    authored = canonicalize_v3_shot_headings(
        plan, "[Shot 1] At 00:00.000, Show the hand.\n本镜参考：@[路人]\n[Action and performance] Look inside."
    )
    assert "本镜参考：@[阿洛]、@[旧窗]" in authored
    assert "路人" not in authored


def test_storyboard_review_inherits_neighboring_contact_without_adding_a_panel():
    previous = {"text": "[Shot 1] 从门边转身。\n[Shot 2] 右腕仍戴着环，旁人喊道：@[阿洛]{快！}"}
    current = {"text": "[Shot 1] 左手包住环。"}
    following = {"text": "进入近景。\n[Shot 1] 左手压在戴环的右腕。\n[Shot 2] 拉开距离。"}
    neighbors = segment_storyboard_neighbor_context([previous, current, following], 1)
    assert "右腕仍戴着环" in neighbors
    assert "左手压在戴环的右腕" in neighbors
    assert "快！" not in neighbors
    assert "拉开距离" not in neighbors
    assert segment_storyboard_shot_count(f"{current['text']}\n{neighbors}") == 1


def test_scope_covers_scene_staging_and_arc_only_when_review_allows_it():
    edit = {**EDITS[0], "staging": "站在窗外听清回应"}
    with pytest.raises(ValueError, match="调度不在返修授权范围"):
        apply_direction_edits(DIRECTION, [edit], ISSUES, ["阿洛"])
    with pytest.raises(ValueError, match="遗漏了预审要求校正的场次调度"):
        apply_direction_edits(DIRECTION, EDITS, [{**ISSUES[0], "staging": True}], ["阿洛"])
    result = apply_direction_edits(
        DIRECTION, [edit], [{**ISSUES[0], "staging": True, "arc": True}], ["阿洛"], arc="先闻其声，再见其手"
    )
    assert result["scenes"][0]["staging"] == edit["staging"]
    assert result["scenes"][1] == DIRECTION["scenes"][1]
    assert result["arc"] == "先闻其声，再见其手"


def test_director_packing_allows_speech_over_silent_reaction_but_not_the_next_cue():
    shots = ["@[阿洛]{阿洛在这里，隔着窗户也能听见你。}", "她贴着窗听声音"]
    units = [
        {
            "duration_seconds": 8,
            "source_line": 1,
            "setup": "外景",
            "shots": [{"number": 1, "start_ms": 0, "frame": "窗"}, {"number": 2, "start_ms": 1200, "frame": "她听"}],
            "handoff": "留在窗外",
        }
    ]
    assert project_director_shot_packing(shots, units, ["原样锚点。"], "zh")[0]["source_text"] == "原样锚点。"
    with pytest.raises(ValueError, match=r"D1 的原对白可用 1\.2 秒"):
        project_director_shot_packing([shots[0], "@[阿洛]{听见了吗？}"], units, ["原样锚点。"], "zh")


def test_only_unambiguous_asset_aliases_are_resolved_in_execution_annotations():
    units = [
        {
            "setup": "@[后巷]和@[门口]，@[外地人]{原话}",
            "handoff": "仍在@[后巷]",
            "shots": [{"frame": "看向@[门口]"}],
        }
    ]
    assets = [
        {"decision": "register", "name": "厨房后巷", "type": "scene", "aliases": ["后巷", "门口"]},
        {"decision": "register", "name": "前厅大门", "type": "scene", "aliases": ["门口"]},
        {"decision": "register", "name": "路人", "type": "character", "aliases": ["外地人"]},
    ]
    canonicalize_execution_asset_mentions({"characters": {}, "scenes": {}}, assets, units)
    assert units[0]["setup"] == "@[厨房后巷]和@[门口]，@[外地人]{原话}"
    assert units[0]["handoff"] == "仍在@[厨房后巷]"
    assert units[0]["shots"] == [{"frame": "看向@[门口]"}]
