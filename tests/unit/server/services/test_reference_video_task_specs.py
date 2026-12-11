from typing import Any


def _refused_problems(refused: list[Any]) -> dict[str, tuple[str, str]]:
    """Map each refused ticket's unit ID to its ``(code, action)`` pair."""

    return {ticket.unit_id: (problem.code, problem.action.value) for ticket in refused for problem in ticket.problems}


def test_build_reference_specs_routes_through_guard() -> None:
    """参考生视频 prompt 只用于统一结构守卫，不冻结进任务 payload。"""
    from server.services.media.videos import _build_reference_specs

    units = [
        {
            "unit_id": "E1U1",
            "text": "@张三 推门",
        }
    ]
    specs, _refused = _build_reference_specs(units=units, script_filename="episode_1.json", skip_ids=None)
    assert len(specs) == 1
    assert specs[0].task_type == "reference_video"
    assert specs[0].resource_id == "E1U1"
    assert "prompt" not in specs[0].payload
    assert specs[0].payload["script_file"] == "episode_1.json"


def test_build_reference_specs_skips_blank_prompt() -> None:
    """正文全空白的 unit 被跳过并告警，不漏到执行层（结构校验上移到守卫点）。"""
    from server.services.media.videos import _build_reference_specs

    units = [
        {"unit_id": "E1U1", "text": "   \n"},
        {"unit_id": "E1U2", "text": "@李四 转身"},
    ]
    specs, refused = _build_reference_specs(units=units, script_filename="episode_1.json", skip_ids=None)
    assert [s.resource_id for s in specs] == ["E1U2"]
    assert _refused_problems(refused) == {"E1U1": ("generation_unit_request_invalid", "fix_input")}


def test_build_reference_specs_skips_mixed_speech_without_aborting_batch() -> None:
    from server.services.media.videos import _build_reference_specs

    units = [
        {
            "unit_id": "E1U1",
            "text": "@[张三]：{快走。}\n{风吹过旷野。}",
        },
        {"unit_id": "E1U2", "text": "@李四 转身"},
    ]

    specs, refused = _build_reference_specs(
        units=units,
        script_filename="episode_1.json",
        skip_ids=None,
    )

    assert [spec.resource_id for spec in specs] == ["E1U2"]
    assert _refused_problems(refused) == {"E1U1": ("mixed_speech", "replan_unit")}


def test_screening_keeps_bad_unit_ids_out_of_spec_building() -> None:
    """unit_id 为空或键缺失（Agent 裸写 JSON 可致）在筛查处按位置记名拒收，健康的 unit 照常构造。"""
    from server.services.admission.video_batch_admission import screen_script_entries
    from server.services.media.videos import _build_reference_specs

    entries = [
        {"unit_id": "", "text": "@张三 推门"},
        {"text": "@王五 起身"},
        {"unit_id": "E1U2", "text": "@李四 转身"},
    ]
    units, tickets = screen_script_entries(entries, requested_ids=None)

    assert [ticket.unit_id for ticket in tickets] == ["video_units[0]", "video_units[1]"]
    specs, refused = _build_reference_specs(units=units, script_filename="episode_1.json", skip_ids=None)
    assert [s.resource_id for s in specs] == ["E1U2"]
    assert refused == []


def test_build_reference_specs_handles_a_non_string_text() -> None:
    """text 为显式 null 的畸形 unit 不应崩溃整批，且不得把 'None' 注入 prompt。"""
    from server.services.media.videos import _build_reference_specs

    units = [
        {"unit_id": "E1U1", "text": None},
        {"unit_id": "E1U2", "text": "@李四 转身"},
    ]
    specs, refused = _build_reference_specs(units=units, script_filename="episode_1.json", skip_ids=None)
    assert [s.resource_id for s in specs] == ["E1U2"]
    assert all("None" not in (s.payload.get("prompt") or "") for s in specs)
    assert _refused_problems(refused) == {"E1U1": ("generation_unit_request_invalid", "fix_input")}
