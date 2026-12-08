"""分镜图任务执行：引用衍生、商品与上一分镜图的分镜图生成后判 current；生成输入不成立时在付费前失败。"""

import asyncio
import json

import pytest

from lib.artifacts.artifact_activation import active_artifact_currency_resolver
from lib.artifacts.artifact_manifest import ArtifactKey, ArtifactStatus
from lib.artifacts.generation_input import project_input_observation, storyboard_image_input
from lib.backends.image_errors import ImageCapabilityError
from lib.generation.task_failure import parse_failure, render_failure
from lib.generation.task_failure_encoding import encode_task_failure_message
from lib.i18n import _, render_generation_input_error
from lib.infra.api_errors import BadRequestError
from lib.project.project_manager import ProjectManager
from lib.script.reference_video.artifact_selection import CurrentReferenceAssets, current_segment_storyboard
from lib.script.reference_video.reference_assets import resolve_reference_assets
from server.services.admission.storyboard_batch import plan_storyboard_image_batch
from server.services.tasks import generation_tasks
from tests.factories import make_display_names
from tests.fakes import use_generation_context, use_project_manager
from tests.integration.server.services.tasks.generation_tasks_support import (
    FakeGenerator,
    ad_pm,
    fake_resolve_ctx,
    persist_active_fake_project,
    prepare_files,
    register_stale_visual_claim,
    seed_current_storyboard,
)

pytestmark = pytest.mark.usefixtures("bound_db_factory")

ITEM_ID = "E1S02"
DERIVATIVE_SHEET = "characters/derivatives/Alice/劲装.png"


def test_segment_boards_inherit_scene_staging_and_only_the_same_scene_board(tmp_path):
    path = prepare_files(tmp_path)
    fixture = ad_pm(path, with_sheet=True)
    fixture.project.update(content_mode="drama", grid_storyboard=True)
    persist_active_fake_project(fixture, generation_mode="reference_video")
    project = fixture.project
    boards = [
        {
            "unit_id": f"E1U{i}",
            "text": "[Shot 1]\n摄影：近景，以书桌前缘作前景。\n故事板定格：他放下信件。\n  灯从右前方照亮纸面。",
            "duration_seconds": 8,
        }
        for i in range(1, 4)
    ]
    script = {
        "video_units": boards,
        "direction": {"scenes": [{"shots": ["a", "b"], "staging": "West window"}, {"shots": ["c"]}]},
    }
    relpath = "storyboards/scene_E1U1.png"
    (path / relpath).write_bytes(b"previous board")
    boards[0]["generated_assets"] = {"storyboard_image": relpath}
    register_stale_visual_claim(path, ArtifactKey.episode_storyboard(1, "E1U1"), relpath)
    resolver = active_artifact_currency_resolver(path, project)
    plan = plan_storyboard_image_batch(
        project=project,
        script=script,
        script_file="episode_1.json",
        episode=1,
        resolver=resolver,
        project_path=path,
        image_limit=(5, "test"),
        requested_ids=["E1U1", "E1U2", "E1U3"],
    )
    assert [(task.unit_id, task.dependency_resource_id) for task in plan.task_specs(source="embedded")] == [
        ("E1U1", None),
        ("E1U2", "E1U1"),
        ("E1U3", None),
    ]
    observation = project_input_observation(path)
    second = storyboard_image_input(project, script, episode=1, resource_id="E1U2", observation=observation)
    third = storyboard_image_input(project, script, episode=1, resource_id="E1U3", observation=observation)
    assert [ref.visual.logical_id for ref in second.references] == ["E1U1"]
    assert "West window" in second.semantics.image_prompt
    assert "灯从右前方" in second.semantics.image_prompt
    assert not third.references

    rolling_args = {
        "project": project,
        "script": script,
        "script_file": "episode_1.json",
        "episode": 1,
        "resolver": resolver,
        "project_path": path,
        "image_limit": (5, "test"),
        "requested_ids": ["E1U2", "E1U3"],
        "reuse_existing": True,
    }
    waiting = plan_storyboard_image_batch(**rolling_args, active_ids=frozenset({"E1U1"}))
    assert waiting.new_task_ids == ["E1U3"]
    assert waiting.preflight.items[0].problem.code == "storyboard_previous_in_progress"
    assert plan_storyboard_image_batch(**rolling_args).new_task_ids == ["E1U2", "E1U3"]

    project["scenes"] = {
        "Street": {"description": "East stair above the drain"},
        "Study": {"description": "South window"},
    }
    boards[0]["text"] += "\n本镜参考：@[Study]"
    boards[1]["text"] += "\n本镜参考：@[Street]"
    cutaway = storyboard_image_input(project, script, episode=1, resource_id="E1U2", observation=observation)
    assert "West window" not in cutaway.semantics.image_prompt
    assert "preceding board" not in cutaway.semantics.image_prompt
    assert "@[Street]" in cutaway.semantics.image_prompt
    assert "East stair above the drain" in cutaway.semantics.image_prompt
    assert "South window" not in cutaway.semantics.image_prompt

    script["direction"]["scenes"][0]["shots"].append("cutaway")
    boards[0]["text"] = boards[0]["text"].replace("[Shot 1]", "[Shot 1] [D1]", 1)

    boards[1]["text"] = "[Shot 1] [D2]\n故事板定格：@[Study] 手按住信。\n[Shot 2] [D3]\n故事板定格：@[Street] 空台阶。"
    mixed = storyboard_image_input(project, script, episode=1, resource_id="E1U2", observation=observation)
    assert "Shared scene staging for panels at @[Study] only." in mixed.semantics.image_prompt
    assert "West window" in mixed.semantics.image_prompt
    assert "East stair above the drain" in mixed.semantics.image_prompt


def _project_with_derivative_product_and_previous(project_path):
    (project_path / "products" / "保温杯.png").write_bytes(b"product-sheet")
    (project_path / DERIVATIVE_SHEET).parent.mkdir(parents=True, exist_ok=True)
    (project_path / DERIVATIVE_SHEET).write_bytes(b"derivative-sheet")
    fixture = ad_pm(project_path, with_sheet=True)
    fixture.project["characters"]["Alice"]["derivatives"] = {
        "劲装": {"description": "换上劲装", "character_sheet": DERIVATIVE_SHEET}
    }
    fixture.script["shots"][1]["characters_in_shot"] = ["Alice/劲装"]
    fixture.script["shots"][0]["generated_assets"] = {}
    seed_current_storyboard(fixture, "E1S01")
    persist_active_fake_project(fixture)
    register_stale_visual_claim(project_path, ArtifactKey.asset_sheet("character", "Alice/劲装"), DERIVATIVE_SHEET)
    return fixture


def _patch(monkeypatch, pm, generator):
    use_project_manager(monkeypatch, pm)
    use_generation_context(monkeypatch, fake_resolve_ctx(generator))


async def test_generated_storyboard_with_derivative_product_and_previous_is_current(tmp_path, monkeypatch):
    project_path = prepare_files(tmp_path)
    _project_with_derivative_product_and_previous(project_path)
    pm = ProjectManager(tmp_path)
    generator = FakeGenerator(project_path)
    _patch(monkeypatch, pm, generator)

    await generation_tasks.execute_storyboard_task(
        "demo", ITEM_ID, {"script_file": "episode_1.json", "prompt": "queued prompt"}
    )

    sent = [reference["image"].name for reference in generator.image_calls[0]["reference_images"]]
    assert sent == ["0000-保温杯.png", "0001-保温杯_1.jpg", "0002-劲装.png", "0003-祠堂.png", "0004-scene_E1S01.png"]
    resolver = active_artifact_currency_resolver(project_path, pm.load_project("demo"))
    comparison = resolver.compare(
        ArtifactKey.episode_storyboard(1, ITEM_ID), artifact_path=f"storyboards/scene_{ITEM_ID}.png"
    )
    assert comparison.status is ArtifactStatus.CURRENT


@pytest.mark.parametrize("concurrent_write", [None, "board", "video", "text"])
async def test_native_storyboard_draws_once_and_binds_current_board(tmp_path, monkeypatch, concurrent_write):
    project_path = prepare_files(tmp_path)
    fixture = ad_pm(project_path, with_sheet=True)
    fixture.project.update(content_mode="drama", generation_mode="reference_video", grid_storyboard=True)
    (project_path / "characters" / "Bob.png").write_bytes(b"bob-sheet")
    fixture.project["characters"]["Bob"] = {"description": "站在门边的同伴", "character_sheet": "characters/Bob.png"}
    fixture.script.clear()
    fixture.script.update(
        episode=1,
        content_mode="drama",
        video_units=[
            {
                "unit_id": "E1U01",
                "duration_seconds": 8,
                "text": "\n".join(
                    f"[Shot {i}] 从走廊全景拍 @[画外奖杯]。\n"
                    + (
                        "本镜参考：@[Alice]、@[画外奖杯]\n故事板定格：门内只见 @[Alice] 的侧脸。\n"
                        if i == 1
                        else "本镜参考：@[Bob]\n故事板定格：Bob 停在门边。\n"
                    )
                    + "环境声：海浪声。"
                    for i in range(1, 7)
                ),
            }
        ],
    )
    if concurrent_write:
        fixture.script["video_units"].append(
            {**fixture.script["video_units"][0], "unit_id": "E1U02", "text": "[Shot 1] Bob 站在门边。"},
        )
    persist_active_fake_project(fixture, generation_mode="reference_video")
    register_stale_visual_claim(project_path, ArtifactKey.asset_sheet("character", "Bob"), "characters/Bob.png")
    pm = ProjectManager(tmp_path)
    generator = FakeGenerator(project_path)
    _patch(monkeypatch, pm, generator)
    original_generate = generator.generate_image_async

    async def generate_candidate(**kwargs):
        assert "before_commit" not in kwargs
        if concurrent_write:

            def update_other_unit():
                with pm.locked_script("demo", "episode_1.json", validate=False) as script:
                    pm._set_scene_asset_in_script(script, "E1U02", "storyboard_image", "storyboards/scene_E1U02.png")
                    if concurrent_write == "text":
                        script["video_units"][1]["text"] += "\nChanged action"
                    if concurrent_write == "video":
                        pm._set_scene_asset_in_script(script, "E1U02", "video_clip", "reference_videos/E1U02.mp4")

            await asyncio.to_thread(update_other_unit)
            await kwargs["before_submit"]()
        return await original_generate(**kwargs)

    monkeypatch.setattr(generator, "generate_image_async", generate_candidate)

    async def run():
        return await generation_tasks.execute_storyboard_task(
            "demo", "E1U01", {"script_file": "episode_1.json", "prompt": "queued prompt"}
        )

    if concurrent_write == "text":
        with pytest.raises(ValueError, match="formal artifact input changed"):
            await run()
        assert not generator.image_calls
        return

    result = await run()
    assert "storyboard_review" not in result
    assert len(generator.image_calls) == 1
    assert "3 列 × 2 行" in generator.image_calls[0]["prompt"]
    assert "故事板定格：" in generator.image_calls[0]["prompt"]
    assert "字幕、字卡与说明性叠字交由后期制作" in generator.image_calls[0]["prompt"]
    assert "实体物件文字进入格内" in generator.image_calls[0]["prompt"]
    assert "多人身份对应：Alice对应图1；Bob对应图2。" in generator.image_calls[0]["prompt"]
    assert "[Shot 1]\n故事板定格：门内只见 图1 的侧脸。" in generator.image_calls[0]["prompt"]
    assert "[Shot 2]\n故事板定格：Bob 停在门边。\n本镜参考：图2" in generator.image_calls[0]["prompt"]
    assert "从走廊全景拍" not in generator.image_calls[0]["prompt"]
    assert "画外奖杯" not in generator.image_calls[0]["prompt"]
    assert "海浪声" not in generator.image_calls[0]["prompt"]
    project = pm.load_project("demo")
    script = pm.load_script("demo", "episode_1.json")
    unit = script["video_units"][0]
    assert unit["generated_assets"]["storyboard_image"] == result["file_path"]
    resolved = resolve_reference_assets(project, project_path, unit)
    assert [asset.reference.type for asset in resolved] == ["character", "character", "storyboard"]
    claims = CurrentReferenceAssets(project_path, project).snapshot_selected_claims(resolved)
    assert claims[-1].key == ArtifactKey.episode_storyboard(1, "E1U01")
    resolver = active_artifact_currency_resolver(project_path, project)
    assert current_segment_storyboard(project_path, resolver, 1, unit) == project_path / result["file_path"]
    with pm.locked_script("demo", "episode_1.json", validate=False) as current:
        current["video_units"][0]["text"] = "[Shot 1] Alice 从屋外跑进来。"
    selection = CurrentReferenceAssets(project_path, pm.load_project("demo"))
    assert all(selection.is_available(asset) for asset in resolved[:-1])
    assert not selection.is_available(resolved[-1])
    assert (project_path / result["file_path"]).is_file()
    current_unit = pm.load_script("demo", "episode_1.json")["video_units"][0]
    assert (
        current_segment_storyboard(
            project_path, active_artifact_currency_resolver(project_path, project), 1, current_unit
        )
        is None
    )
    with pytest.raises(ValueError, match="no longer current"):
        selection.snapshot_selected_claims(resolved)


async def test_previous_storyboard_is_named_when_it_exceeds_the_limit(tmp_path, monkeypatch):
    project_path = prepare_files(tmp_path)
    _project_with_derivative_product_and_previous(project_path)
    pm = ProjectManager(tmp_path)
    generator = FakeGenerator(project_path)
    _patch(monkeypatch, pm, generator)
    use_generation_context(monkeypatch, fake_resolve_ctx(generator, image_max_reference_images=2))

    with pytest.raises(ImageCapabilityError) as caught:
        await generation_tasks.execute_storyboard_task(
            "demo", ITEM_ID, {"script_file": "episode_1.json", "prompt": "queued prompt"}
        )
    assert caught.value.params["previous_storyboard"] in caught.value.params["names"]
    assert not generator.image_calls


async def test_every_gap_is_reported_before_the_provider_is_resolved(tmp_path, monkeypatch):
    project_path = prepare_files(tmp_path)
    fixture = _project_with_derivative_product_and_previous(project_path)
    fixture.script["shots"][1]["characters_in_shot"] = ["Alice/劲装", "Bob"]
    persist_active_fake_project(fixture)
    (project_path / "products" / "refs" / "保温杯_1.jpg").unlink()
    (project_path / DERIVATIVE_SHEET).unlink()
    pm = ProjectManager(tmp_path)
    lane_requests: list[dict] = []
    generator = FakeGenerator(project_path)
    _patch(monkeypatch, pm, generator)
    use_generation_context(monkeypatch, fake_resolve_ctx(generator, seen_lane_requests=lane_requests))

    with pytest.raises(BadRequestError) as refused:
        await generation_tasks.execute_storyboard_task(
            "demo", ITEM_ID, {"script_file": "episode_1.json", "prompt": "queued prompt"}
        )

    assert refused.value.key == "asset_original_missing"
    assert refused.value.params["missing_text"] == "product: 保温杯, character: Alice/劲装, Bob"
    assert refused.value.params["gaps"] == [
        {"code": "asset_original_missing", "asset_type": "product", "name": "保温杯"},
        {"code": "reference_asset_missing", "asset_type": "character", "name": "Alice/劲装"},
        {"code": "reference_asset_unregistered", "asset_type": "character", "name": "Bob"},
    ]
    stored = encode_task_failure_message(refused.value)
    assert parse_failure(stored) == ("asset_original_missing", json.loads(json.dumps(refused.value.params)))

    def translate(key, **params):
        return _(key, locale="zh", **params)

    detail = render_generation_input_error(refused.value.key, refused.value.params, translate, make_display_names())
    assert detail == render_failure(stored, translate, make_display_names())
    assert "原图读不到：商品「保温杯」" in detail
    assert "角色「Alice/劲装」缺少可用资产图" in detail
    assert "未登记的资产名：Bob" in detail
    assert lane_requests == []
    assert generator.image_calls == []
