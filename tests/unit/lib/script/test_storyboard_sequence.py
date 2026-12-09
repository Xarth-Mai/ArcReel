from pathlib import Path

import pytest

from lib.references.reference_catalog import build_reference_catalog
from lib.script.storyboard_sequence import (
    build_storyboard_dependency_plan,
    get_storyboard_items,
    resolve_previous_storyboard_path,
    same_segment_storyboard_location,
    segment_storyboard_frame_text,
    segment_storyboard_grid,
)


class TestStoryboardSequence:
    def test_three_portrait_shots_fit_without_a_spare_cell(self):
        assert segment_storyboard_grid(3, shot_aspect_ratio="9:16") == (3, 1)
        assert segment_storyboard_grid(3, shot_aspect_ratio="16:9") == (2, 2)

    def test_storyboard_still_inherits_only_the_single_missing_location(self):
        catalog = build_reference_catalog(
            {"scenes": {"Hall": {}}, "characters": {"Courier": {}, "Guard": {}}, "props": {"Key": {}}}
        )
        plan = "[Shot 1]\n本镜参考：@[Hall]、@[Courier]、@[Guard]、@[Key]\n故事板定格：Close on @[Courier]."

        panels = segment_storyboard_frame_text(plan, catalog=catalog)

        assert "@[Hall]" in panels
        assert "@[Courier]" in panels
        assert "@[Guard]" not in panels
        assert "@[Key]" not in panels

    def test_storyboard_binds_a_planned_prop_named_by_its_registered_alias(self):
        catalog = build_reference_catalog(
            {
                "characters": {"Courier": {}, "Guard": {}},
                "props": {"厚文件夹": {"aliases": ["厚文件", "文件堆"]}, "Key": {}, "Knife": {"aliases": ["blade"]}},
            }
        )
        plan = (
            "[Shot 1]\n本镜参考：@[Courier]、@[Guard]、@[厚文件夹]、@[Key]\n"
            "故事板定格：近景焦点落在厚文件和@[Courier]的袖口，blade-shaped shadow on the desk。"
        )

        panel = segment_storyboard_frame_text(plan, catalog=catalog)

        assert "近景焦点落在厚文件和@[Courier]的袖口" in panel
        assert "Prop reference for the described still only: @[厚文件夹]" in panel
        assert not any(ref in panel for ref in ("@[Guard]", "@[Key]", "@[Knife]"))

    def test_board_location_uses_the_shots_at_the_edit_boundary(self):
        project = {"scenes": {"Hall": {}, "Cave": {}}}
        previous = {"text": "[Shot 1]\n@[Hall]\n[Shot 2]\n@[Cave]"}

        assert not same_segment_storyboard_location(previous, {"text": "[Shot 1]\n@[Hall]"}, project)
        assert same_segment_storyboard_location(previous, {"text": "[Shot 1]\n@[Cave]"}, project)
        assert same_segment_storyboard_location(previous, {"text": "[Shot 1]\nClose on a hand."}, project)

    def test_board_dependency_uses_the_visible_boundary_set_instead_of_dynamic_prose(self):
        project = {"scenes": {"Hall": {}, "Cave": {}}}
        previous = {"text": "[Shot 1]\n想到 @[Hall]。\n故事板定格：站在 @[Cave]。"}
        assert not same_segment_storyboard_location(previous, {"text": "[Shot 1]\n@[Hall]"}, project)
        assert same_segment_storyboard_location(previous, {"text": "[Shot 1]\n@[Cave]"}, project)

    @pytest.mark.parametrize("continuation", [" ", "\n  "])
    def test_only_the_selected_still_drives_storyboard_composition(self, continuation):
        plan = (
            "[Shot 1] At 00:00.000, [D2]\n"
            "摄影：从窗边缓慢横移到桌角。表演：孩子随后起身。声音：瓶底触地。\n"
            "Camera movement: Truck left toward the table.\n"
            "故事板定格：孙守义右肩作前景，窗光落到瓶身。"
            f"{continuation}孩子跪在干草里，两瓶水停在脚边。"
        )
        panel = segment_storyboard_frame_text(plan)
        assert "孙守义右肩作前景，窗光落到瓶身" in panel
        assert "两瓶水停在脚边" in panel
        assert all(instruction not in panel for instruction in ("横移", "Truck left", "起身", "触地"))

    def test_v3_edit_without_saved_stills_projects_only_per_shot_visuals(self):
        v3 = """summary: Later, the cup breaks.
retention_analysis: @[offscreen voice] never appears.
SHOT EXECUTION
[Shot 1] At 00:00.000, [D3]
本镜参考：@[runner]、@[cup]
[Composite camera move] Profile with the table edge in view.
[Action and performance] The runner lifts the cup off the table.
[Environmental response and sound] A knock.
[Shot 2] At 00:02.000, [D4]
[Composite camera move] Stay on the runner's hands.
[Action and performance] The runner holds the intact cup against their chest.
[Spoken dialogue] Keep it safe.
Total duration and ending: Cut on the knock.
"""
        assert segment_storyboard_frame_text(v3) == (
            "[Shot 1]\n本镜参考：@[runner]、@[cup]\n"
            "[Composite camera move] Profile with the table edge in view.\n"
            "[Action and performance] The runner lifts the cup off the table.\n\n"
            "[Shot 2]\n[Composite camera move] Stay on the runner's hands.\n"
            "[Action and performance] The runner holds the intact cup against their chest."
        )

    def test_resolve_previous_storyboard_path_respects_first_item_and_segment_break(self, tmp_path: Path):
        project_path = tmp_path / "demo"
        (project_path / "storyboards").mkdir(parents=True)
        previous_path = project_path / "storyboards" / "scene_E1S01.png"
        previous_path.write_bytes(b"png")

        items = [
            {
                "segment_id": "E1S01",
                "segment_break": False,
                "generated_assets": {"storyboard_image": "storyboards/scene_E1S01.png"},
            },
            {"segment_id": "E1S02", "segment_break": False},
            {"segment_id": "E1S03", "segment_break": True},
        ]

        assert resolve_previous_storyboard_path(project_path, items, "segment_id", "E1S01") is None
        assert resolve_previous_storyboard_path(project_path, items, "segment_id", "E1S02") == previous_path
        assert resolve_previous_storyboard_path(project_path, items, "segment_id", "E1S03") is None

    def test_resolve_previous_storyboard_path_does_not_backtrack(self, tmp_path: Path):
        project_path = tmp_path / "demo"
        (project_path / "storyboards").mkdir(parents=True)
        (project_path / "storyboards" / "scene_E1S01.png").write_bytes(b"png")

        items = [
            {
                "segment_id": "E1S01",
                "segment_break": False,
                "generated_assets": {"storyboard_image": "storyboards/scene_E1S01.png"},
            },
            {
                "segment_id": "E1S02",
                "segment_break": False,
                "generated_assets": {"storyboard_image": "storyboards/scene_E1S02.png"},
            },
            {"segment_id": "E1S03", "segment_break": False},
        ]

        assert resolve_previous_storyboard_path(project_path, items, "segment_id", "E1S03") is None

    def test_previous_storyboard_requires_an_explicit_binding(self, tmp_path: Path):
        project_path = tmp_path / "demo"
        (project_path / "storyboards").mkdir(parents=True)
        previous_path = project_path / "storyboards" / "scene_E1S01.png"
        previous_path.write_bytes(b"residue")
        items = [
            {"segment_id": "E1S01", "generated_assets": {}},
            {"segment_id": "E1S02", "generated_assets": {}},
        ]

        assert resolve_previous_storyboard_path(project_path, items, "segment_id", "E1S02") is None

        items[0]["generated_assets"] = {"storyboard_image": "storyboards/scene_E1S01.png"}
        assert resolve_previous_storyboard_path(project_path, items, "segment_id", "E1S02") == previous_path

    def test_build_storyboard_dependency_plan_groups_contiguous_ranges(self):
        items = [
            {"segment_id": "E1S01", "segment_break": False},
            {"segment_id": "E1S02", "segment_break": False},
            {"segment_id": "E1S03", "segment_break": True},
            {"segment_id": "E1S04", "segment_break": False},
            {"segment_id": "E1S05", "segment_break": False},
        ]

        plans = build_storyboard_dependency_plan(
            items,
            "segment_id",
            ["E1S01", "E1S02", "E1S03", "E1S04"],
            "episode_1.json",
        )

        assert [(plan.resource_id, plan.dependency_resource_id, plan.dependency_index) for plan in plans] == [
            ("E1S01", None, 0),
            ("E1S02", "E1S01", 1),
            ("E1S03", None, 0),
            ("E1S04", "E1S03", 1),
        ]
        assert plans[0].dependency_group == plans[1].dependency_group
        assert plans[2].dependency_group == plans[3].dependency_group
        assert plans[0].dependency_group != plans[2].dependency_group

    def test_build_storyboard_dependency_plan_starts_new_group_when_selection_has_gap(self):
        items = [
            {"scene_id": "E1S01", "segment_break": False},
            {"scene_id": "E1S02", "segment_break": False},
            {"scene_id": "E1S03", "segment_break": False},
            {"scene_id": "E1S04", "segment_break": False},
        ]

        plans = build_storyboard_dependency_plan(
            items,
            "scene_id",
            ["E1S01", "E1S03", "E1S04"],
            "episode_1.json",
        )

        assert [(plan.resource_id, plan.dependency_resource_id) for plan in plans] == [
            ("E1S01", None),
            ("E1S03", None),
            ("E1S04", "E1S03"),
        ]


class TestAdStoryboardItems:
    def test_ad_script_resolves_shots_with_chars_field(self):
        from lib.script.storyboard_sequence import get_storyboard_items

        script = {
            "content_mode": "ad",
            "shots": [{"shot_id": "E1S01", "characters_in_shot": ["主播"]}],
        }
        items, id_field, char_field, scenes_field, props_field = get_storyboard_items(script)
        assert id_field == "shot_id"
        assert char_field == "characters_in_shot"
        assert (scenes_field, props_field) == ("scenes", "props")
        assert items[0]["shot_id"] == "E1S01"


_SCRIPT_BY_KIND = {
    "segments": {"content_mode": "narration", "segments": [{"segment_id": "E1S01"}]},
    "scenes": {"content_mode": "drama", "scenes": [{"scene_id": "E1S01"}]},
    "shots": {"content_mode": "ad", "shots": [{"shot_id": "E1S01"}]},
    "video_units": {"video_units": [{"unit_id": "E1U01"}]},
}


class TestStoryboardSkeletonExhaustiveness:
    """穷尽性断言：get_storyboard_items 的 id_field / char_field 覆盖 SKELETONS 全部键。

    id_field / char_field 直接查 SKELETONS，第五种骨架加入时 _SCRIPT_BY_KIND 未登记即报红；
    原按模式硬编码的 narration/drama 映射断言收敛到此。
    """

    @pytest.mark.parametrize("kind", list(_SCRIPT_BY_KIND))
    def test_get_storyboard_items_fields_match_registry(self, kind):
        from lib.script.script_skeleton import SKELETONS

        assert set(_SCRIPT_BY_KIND) == set(SKELETONS)

        _items, id_field, char_field, scenes_field, props_field = get_storyboard_items(_SCRIPT_BY_KIND[kind])
        assert id_field == SKELETONS[kind].id_field
        assert char_field == SKELETONS[kind].chars_field
        assert (scenes_field, props_field) == ("scenes", "props")


class TestMismatchedScriptStaysEditable:
    """存量失配剧本（分镜图生视频项目下的 video_units 骨架）：生成被拒，编辑/查看仍可用。"""

    def test_storyboard_items_are_empty_without_raising(self):
        from lib.script.storyboard_sequence import get_storyboard_items

        script = {"content_mode": "narration", "video_units": [{"unit_id": "E1U01"}]}
        items, id_field, char_field, _scenes, _props = get_storyboard_items(script)
        assert items == []
        assert (id_field, char_field) == ("unit_id", None)

    def test_edit_core_still_reaches_the_units(self):
        from lib.script.script_editor import resolve_items

        script = {"content_mode": "narration", "video_units": [{"unit_id": "E1U01"}]}
        items, id_field, kind = resolve_items(script)
        assert kind == "video_units"
        assert id_field == "unit_id"
        assert [item["unit_id"] for item in items] == ["E1U01"]


class TestCorruptScriptEntries:
    """磁盘剧本 JSON 的条目数组只保证外层是 list，元素形状由访问处判定。"""

    def test_find_storyboard_item_skips_non_mapping_entries(self):
        from lib.script.storyboard_sequence import find_storyboard_item

        items = ["E1S01", None, {"segment_id": "E1S02"}]

        assert find_storyboard_item(items, "segment_id", "E1S02") == ({"segment_id": "E1S02"}, 2)
        assert find_storyboard_item(items, "segment_id", "E1S01") is None

    def test_resolve_previous_storyboard_path_skips_non_mapping_predecessor(self, tmp_path: Path):
        project_path = tmp_path / "demo"
        (project_path / "storyboards").mkdir(parents=True)

        items = ["broken", {"segment_id": "E1S02", "segment_break": False}]

        assert resolve_previous_storyboard_path(project_path, items, "segment_id", "E1S02") is None
