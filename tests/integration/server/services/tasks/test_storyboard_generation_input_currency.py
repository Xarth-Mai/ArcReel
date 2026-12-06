"""分镜图任务执行：引用衍生、商品与上一分镜图的分镜图生成后判 current；生成输入不成立时在付费前失败。"""

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from openai import UnprocessableEntityError
from PIL import Image

from lib.artifacts.artifact_activation import active_artifact_currency_resolver
from lib.artifacts.artifact_manifest import ArtifactKey, ArtifactStatus
from lib.backends.image_errors import ImageCapabilityError
from lib.generation.generation_result import GenerationAction, problem_from_task_failure
from lib.generation.task_failure import parse_failure, render_failure
from lib.generation.task_failure_encoding import encode_task_failure_message
from lib.i18n import _, render_generation_input_error
from lib.infra.api_errors import BadRequestError
from lib.project.project_manager import ProjectManager
from lib.script.production_context import ContextBuilder
from lib.script.reference_video.artifact_selection import CurrentReferenceAssets, current_segment_storyboard
from lib.script.reference_video.reference_assets import resolve_reference_assets
from lib.script.script_plan_validation import EpisodePlanSource
from server.services.tasks import generation_tasks
from server.services.tasks.formal_image_commit import StoryboardReviewRejected
from server.services.tasks.segment_storyboard_review import (
    StoryboardCellReview,
    StoryboardReview,
    review_segment_storyboard,
)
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


async def test_storyboard_review_sends_current_shot_and_episode_context_without_unrelated_shots(tmp_path):
    board = tmp_path / "board.png"
    Image.new("RGB", (80, 60)).save(board)
    original = "书房光从门缝照进走廊。\n女孩看向门内。"
    direction = {
        "arc": "从屋内的争执切到走廊的观察者",
        "scenes": [
            {"title": "走廊", "staging": "女孩在门左侧", "shots": ["侧脸看向门内"]},
            {"title": "后院", "staging": "确立一道围墙", "shots": ["无关远景的详细运镜"]},
        ],
    }
    context = ContextBuilder.build(
        tmp_path, {}, 1, {"direction": direction}, source=EpisodePlanSource(original, "source/episode_1.txt")
    )
    text = MagicMock()
    text.generate = AsyncMock(
        return_value=MagicMock(
            text=StoryboardReview(
                cells=[StoryboardCellReview(shot=1, verdict="pass", expected="女孩看向门内", observed="视线对准门")]
            ).model_dump_json()
        )
    )
    await review_segment_storyboard(
        project_path=tmp_path,
        plan="[Shot 1] 侧脸看向门内。相邻镜头从书房内的争执结束。",
        shot_count=1,
        board=board,
        assets=(),
        context=context,
        text=text,
    )
    request = text.generate.await_args.args[0]
    assert original in request.prompt
    assert "[Shot 1] 侧脸看向门内" in request.prompt
    assert "相邻镜头从书房内的争执结束" in request.prompt
    assert "后院（D2–D2）" in request.prompt
    assert "无关远景的详细运镜" not in request.prompt
    assert "episode/1/confirmed_direction" in request.context_revisions
    assert len(request.images) == 1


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


@pytest.mark.parametrize(
    ("repair_succeeds", "all_failed", "concurrent_write", "repair_case"),
    [
        (True, False, None, None),
        (False, False, None, None),
        (True, True, None, None),
        (True, False, "board", None),
        (True, False, "video", None),
        (True, False, "text", None),
        (False, False, None, "script"),
        (False, False, None, "assets"),
        (True, False, None, "provider_rejects_prior"),
        (False, False, None, "provider_rejects_request"),
        (True, False, None, "full_reference_capacity"),
        (True, False, None, "edit_after_approval"),
    ],
)
async def test_native_storyboard_task_reviews_and_repairs_before_binding(
    tmp_path, monkeypatch, repair_succeeds, all_failed, concurrent_write, repair_case
):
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
                    f"[Shot {i}] Alice 看向门边的 Bob。\n本镜参考：@[Alice]、@[Bob]\n"
                    "故事板定格：Alice 脸转向门。\n环境声：海浪声。"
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
    if repair_case == "full_reference_capacity":
        use_generation_context(monkeypatch, fake_resolve_ctx(generator, image_max_reference_images=2))
    candidate = tmp_path / "candidate.png"
    submissions = []
    candidate_inputs = []
    original_generate = generator.generate_image_async

    async def generate_candidate(**kwargs):
        submissions.append(kwargs)
        if repair_case in {"provider_rejects_prior", "provider_rejects_request"} and len(submissions) == 2:
            assert len(kwargs["reference_images"]) == 3
            raise UnprocessableEntityError(
                "This model cannot run the current setup.",
                response=httpx.Response(422, request=httpx.Request("POST", "https://example.test/images")),
                body={"code": "unsupported_capability" if repair_case == "provider_rejects_prior" else "bad_input"},
            )
        size, color = ((60, 40), "red") if len(submissions) == 1 else ((90, 40), "blue")
        await asyncio.to_thread(Image.new("RGB", size, color).save, candidate)
        candidate_inputs.append(await asyncio.to_thread(candidate.read_bytes))
        await kwargs.pop("before_commit")(candidate)
        return await original_generate(**kwargs)

    async def review_candidate(**kwargs):
        if concurrent_write and len(submissions) == 1:

            def update_other_unit():
                with pm.locked_script("demo", "episode_1.json", validate=False) as script:
                    pm._set_scene_asset_in_script(script, "E1U02", "storyboard_image", "storyboards/scene_E1U02.png")
                    if concurrent_write == "text":
                        script["video_units"][1]["text"] += "\nChanged action"
                    if concurrent_write == "video":
                        pm._set_scene_asset_in_script(script, "E1U02", "video_clip", "reference_videos/E1U02.mp4")

            await asyncio.to_thread(update_other_unit)
        assert kwargs["board"] == candidate
        assert "海浪声" in kwargs["plan"]
        if len(submissions) > 1:
            assert kwargs["preserved_shots"] == (() if all_failed else (1, 3, 4, 5, 6))
            assert await asyncio.to_thread(kwargs["prior_board"].read_bytes) == candidate_inputs[0]

            def read_pixels():
                with Image.open(candidate) as board:
                    return [board.getpixel((x, 10)) for x in (10, 30, 50)]

            expected_pixels = [(0, 0, 255)] * 3
            assert await asyncio.to_thread(read_pixels) == expected_pixels
        repair = len(submissions) == 1 or not repair_succeeds
        return StoryboardReview(
            cells=[
                StoryboardCellReview(
                    shot=shot,
                    verdict=(
                        "repair"
                        if repair and (shot == 2 or all_failed)
                        else {3: "non_blocking", 4: "static_unverifiable"}.get(shot, "pass")
                    ),
                    expected="看向门",
                    observed="看向桌面" if shot == 2 and repair else "看向门",
                    reason="视线目标错误",
                    correction="让角色看向门",
                    repair_stage=repair_case if shot == 2 and repair_case in {"script", "assets"} else "storyboard",
                )
                for shot in range(1, 7)
            ]
        )

    monkeypatch.setattr(generator, "generate_image_async", generate_candidate)
    monkeypatch.setattr(generation_tasks, "storyboard_review_generator", AsyncMock(return_value=object()))
    monkeypatch.setattr(generation_tasks, "review_segment_storyboard", review_candidate)

    async def run():
        return await generation_tasks.execute_storyboard_task(
            "demo", "E1U01", {"script_file": "episode_1.json", "prompt": "queued prompt"}
        )

    if concurrent_write == "text":
        with pytest.raises(ValueError, match="formal artifact input changed"):
            await run()
        assert len(submissions) == 1
        return

    if repair_case in {"script", "assets"}:
        with pytest.raises(StoryboardReviewRejected) as caught:
            await run()
        problem = problem_from_task_failure(encode_task_failure_message(caught.value))
        assert problem.code == "storyboard_review_rejected"
        assert problem.action is GenerationAction.FIX_INPUT
        assert problem.params["cells"][1]["repair_stage"] == repair_case
        assert len(submissions) == 1
        assert not pm.load_script("demo", "episode_1.json")["video_units"][0].get("generated_assets")
        return

    if repair_case == "provider_rejects_request":
        with pytest.raises(UnprocessableEntityError):
            await run()
        assert len(submissions) == 2
        assert not pm.load_script("demo", "episode_1.json")["video_units"][0].get("generated_assets")
        return

    if not repair_succeeds:
        with pytest.raises(StoryboardReviewRejected, match="让角色看向门") as caught:
            await run()
        problem = problem_from_task_failure(encode_task_failure_message(caught.value))
        assert problem.action is GenerationAction.FIX_INPUT
        assert problem.params["cells"][1]["repair_stage"] == "storyboard"
        assert len(submissions) == 2
        assert not generator.image_calls
        assert not pm.load_script("demo", "episode_1.json")["video_units"][0].get("generated_assets")
        return

    result = await run()
    assert len(submissions) == (3 if repair_case == "provider_rejects_prior" else 2)
    assert len(generator.image_calls) == 1
    assert "3 列 × 2 行" in generator.image_calls[0]["prompt"]
    assert "故事板定格：" in generator.image_calls[0]["prompt"]
    assert "字幕、字卡与说明性叠字交由后期制作" in generator.image_calls[0]["prompt"]
    assert "实体物件文字进入格内" in generator.image_calls[0]["prompt"]
    assert "多人身份对应：Alice对应图1；Bob对应图2。" in generator.image_calls[0]["prompt"]
    assert "海浪声" not in generator.image_calls[0]["prompt"]
    assert "Shot 2: 让角色看向门" in submissions[1]["prompt"]
    if all_failed or repair_case in {"provider_rejects_prior", "full_reference_capacity"}:
        assert submissions[-1]["reference_images"] == submissions[0]["reference_images"]
        assert "按下列实际审查意见修正各格" in submissions[-1]["prompt"]
    else:
        assert generator.image_reference_bytes[0][-1] == candidate_inputs[0]
    assert [attempt["cells"][1]["verdict"] for attempt in result["storyboard_review"]] == ["repair", "pass"]
    assert [cell["verdict"] for cell in result["storyboard_review"][-1]["cells"][2:4]] == [
        "non_blocking",
        "static_unverifiable",
    ]
    project = pm.load_project("demo")
    script = pm.load_script("demo", "episode_1.json")
    unit = script["video_units"][0]
    assert unit["generated_assets"]["storyboard_image"] == result["file_path"]
    resolved = resolve_reference_assets(project, project_path, unit)
    assert [asset.reference.type for asset in resolved] == ["character", "character", "storyboard"]
    claims = CurrentReferenceAssets(project_path, project).snapshot_selected_claims(resolved)
    assert claims[-1].key == ArtifactKey.episode_storyboard(1, "E1U01")
    if repair_case == "edit_after_approval":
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
    assert "原图读不到：product: 保温杯" in detail
    assert "参考素材缺失或文件不可用：character: Alice/劲装" in detail
    assert "未登记的资产名：Bob" in detail
    assert lane_requests == []
    assert generator.image_calls == []
