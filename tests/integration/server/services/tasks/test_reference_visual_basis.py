"""Tests for reference_visual_basis."""

from __future__ import annotations

from pathlib import Path

from lib.artifacts.video_visual_provenance import resolve_video_aspect_ratio
from lib.script.reference_video.prompt_render import render_video_unit_prompt, resolve_reference_audio_paths
from lib.script.reference_video.request_projection import resolve_reference_assets
from lib.script.reference_video.voice_settings import VoiceRenderSettings
from tests.factories import make_video_request_facts
from tests.integration.server.services.tasks.reference_video_tasks_support import (
    load_project_and_unit,
    write_project,
)


def test_reference_visual_basis_hashes_only_audio_sent_for_the_unit(tmp_path: Path) -> None:
    from server.services.tasks.reference_video_tasks import (
        _reference_audio_bindings,
        materialized_reference_video_visual_basis_digest,
    )

    proj_dir = write_project(tmp_path)
    project, unit = load_project_and_unit(proj_dir, "E1U1")
    project["characters"]["张三"].update(
        {
            "voice_style": "低沉男声",
            "reference_audio": "characters/refs_audio/张三.wav",
        }
    )
    project["characters"]["李四"] = {
        "description": "x",
        "character_sheet": "characters/张三.png",
        "voice_style": "清亮女声",
        "reference_audio": "characters/refs_audio/李四.wav",
    }
    unit["text"] = "@[张三] 站在门口。\n@[张三]：{出发。}"
    audio_dir = proj_dir / "characters" / "refs_audio"
    audio_dir.mkdir(parents=True)
    used_audio = audio_dir / "张三.wav"
    unrelated_audio = audio_dir / "李四.wav"
    used_audio.write_bytes(b"used-v1")
    unrelated_audio.write_bytes(b"unrelated-v1")
    request_facts = make_video_request_facts(
        route="reference_video",
        generation_type="r2v",
        provider_id="ark",
        model_id="doubao-seedance-2-0-260128",
        resolution="1080p",
        supported_durations=(4, 8, 12),
        allowed_durations=(4, 8, 12),
        max_reference_images=9,
        audio_switch_controllable=True,
        voice_consistency="native",
        max_reference_audio_count=3,
    )
    request_assets = resolve_reference_assets(project, proj_dir, unit)

    paths = resolve_reference_audio_paths(project, proj_dir)
    rendered = render_video_unit_prompt(
        unit, project, VoiceRenderSettings.from_request_facts(request_facts, audio_ready=paths)
    )
    speakers = [name for name, _ in _reference_audio_bindings(rendered, per_image=False)]

    def digest() -> str:
        return materialized_reference_video_visual_basis_digest(
            rendered_prompt=rendered.prompt,
            aspect_ratio=resolve_video_aspect_ratio(project),
            reference_images=[asset.path for asset in request_assets],
            request_assets=request_assets,
            reference_audio_files=[paths[name] for name in speakers],
            reference_audio_speakers=speakers,
            reference_audio_targets=None,
            request_facts=request_facts,
        )

    original = digest()
    unrelated_audio.write_bytes(b"unrelated-v2")
    after_unrelated_change = digest()
    used_audio.write_bytes(b"used-v2")
    after_used_change = digest()

    assert after_unrelated_change == original
    assert after_used_change != original
