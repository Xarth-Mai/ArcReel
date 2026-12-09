"""Narration-audio basis and TTS artifact registration.

This module owns the transport-neutral contract between one unit's narrator text
and that unit's formal narration-audio artifact.  Video
generation does not read it: narration delivery never affects a video request.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Mapping
from pathlib import Path

from lib.artifacts.artifact_manifest import (
    ArtifactBasis,
    ArtifactKey,
    ArtifactManifest,
    ArtifactManifestEntry,
    ProjectArtifactManifestAdapter,
)
from lib.project.asset_types import normalize_asset_bucket, normalize_asset_name
from lib.project.resource_paths import resource_relative_path
from lib.speech.audio_utils import confirmed_voice_clone
from lib.speech.character_voice import uses_native_drama_audio
from lib.speech.narration_config import (
    POST_PRODUCTION,
    USE_TTS,
    NarrationConfigError,
    NarrationDelivery,
    TtsSynthesisSettings,
    project_narration_delivery,
    require_project_tts_generation,
    tts_group_fields,
)
from lib.speech.speech_composition import SpeechMode, SpeechOwner, SpeechPreparation


def character_tts_settings(
    project: Mapping[str, object], preparation: SpeechPreparation | None
) -> TtsSynthesisSettings:
    """Resolve only an explicitly bound character voice for paid synthesis."""
    if uses_native_drama_audio(project):
        raise NarrationConfigError("native_drama_tts_disabled")
    if project_narration_delivery(project) != USE_TTS:
        raise NarrationConfigError("narration_delivery_post_production")
    speaker = narration_speaker(preparation) if preparation is not None else None
    if speaker is None:
        raise NarrationConfigError("character_tts_binding_required")
    character = normalize_asset_bucket(project.get("characters")).get(speaker)
    if not isinstance(character, dict) or not character.get("tts_backend") or not character.get("tts_voice"):
        raise NarrationConfigError("character_tts_binding_required")
    return require_project_tts_generation(
        {
            "narration_delivery": project.get("narration_delivery"),
            "audio_backend": character["tts_backend"],
            "narration_voice": character["tts_voice"],
            "narration_speed": project.get("narration_speed"),
        }
    )


def narration_speaker(preparation: SpeechPreparation) -> str | None:
    speakers = {
        normalize_asset_name(u.speaker) if u.speaker else None
        for u in preparation.utterances
        if u.owner is SpeechOwner.NARRATOR
    }
    return next(iter(speakers)) if len(speakers) == 1 else None


def character_tts_claim(
    project_path: Path,
    project: Mapping[str, object],
    preparation: SpeechPreparation,
) -> dict[str, str]:
    speaker = narration_speaker(preparation)
    character = normalize_asset_bucket(project.get("characters")).get(speaker) if speaker is not None else None
    fingerprint = confirmed_voice_clone(project_path, character) if isinstance(character, dict) else None
    if speaker is None or fingerprint is None:
        raise NarrationConfigError("character_tts_binding_required")
    return {"character_id": speaker, "voice_clone_digest": fingerprint}


def canonical_narration_text(preparation: SpeechPreparation) -> str:
    """Return the exact canonical narrator text consumed by synthesis and its basis."""

    parts: list[str] = []
    for utterance in preparation.utterances:
        if utterance.owner is not SpeechOwner.NARRATOR:
            continue
        normalized = unicodedata.normalize("NFC", utterance.text.replace("\r\n", "\n").replace("\r", "\n"))
        stripped = normalized.strip()
        if stripped:
            parts.append(stripped)
    return "\n".join(parts)


def build_narration_audio_basis(
    preparation: SpeechPreparation,
    *,
    settings: TtsSynthesisSettings | None = None,
    voice_clone_digest: str | None = None,
) -> ArtifactBasis:
    """Build the minimum formal basis for one unit's paid TTS artifact."""

    if preparation.problems:
        raise ValueError("cannot build narration audio basis from blocked speech preparation")
    if preparation.mode is not SpeechMode.NARRATOR_VOICEOVER:
        raise ValueError("narration audio basis requires narrator voiceover")
    text = canonical_narration_text(preparation)
    if not text:
        raise ValueError("narration audio basis requires non-empty narrator text")
    return build_narration_audio_basis_from_canonical_text(
        text, speaker=narration_speaker(preparation), settings=settings, voice_clone_digest=voice_clone_digest
    )


def build_narration_audio_basis_from_canonical_text(
    text: str,
    *,
    speaker: str | None = None,
    settings: TtsSynthesisSettings | None = None,
    voice_clone_digest: str | None = None,
) -> ArtifactBasis:
    """Build a TTS basis from already-canonical synthesis facts.

    Version restore uses this seam to verify persisted execution facts without
    reconstructing a synthetic script unit or duplicating the basis schema.
    """

    if not text:
        raise ValueError("empty narration text")
    if settings is not None:
        if not speaker:
            raise ValueError("paid character TTS basis requires its speaker")
        inputs = {"text": text, "speaker": speaker, **tts_group_fields(settings)}
        if voice_clone_digest is not None:
            inputs["voice_clone_digest"] = voice_clone_digest
        return ArtifactBasis.build(
            "narration-delivery/tts-audio",
            kind_version=4 if voice_clone_digest is not None else 3,
            inputs=inputs,
        )
    return ArtifactBasis.build("narration-delivery/tts-audio", kind_version=2, inputs={"text": text})


def register_narration_audio_transactionally(
    *,
    project_path: Path,
    episode: int,
    preparation: SpeechPreparation,
    settings: TtsSynthesisSettings | None = None,
    voice_clone_digest: str | None = None,
) -> ArtifactBasis:
    """Register a TTS basis while preserving the prior entry on failure."""

    artifact_path = resource_relative_path("audio", preparation.unit_id)
    key = ArtifactKey.episode_audio(episode, preparation.unit_id)
    basis = build_narration_audio_basis(preparation, settings=settings, voice_clone_digest=voice_clone_digest)
    adapter = ProjectArtifactManifestAdapter(project_path)
    previous = adapter.get_entry(key)
    expected = ArtifactManifestEntry(artifact_path=artifact_path, basis_digest=basis.digest)
    try:
        ArtifactManifest(adapter).register(key, artifact_path=artifact_path, basis=basis)
    except BaseException:
        try:
            current = adapter.get_entry(key)
            if current == expected:
                if previous is None:
                    adapter.delete_entry(key)
                else:
                    adapter.put_entry(key, previous)
        except BaseException as rollback_error:
            raise RuntimeError("TTS basis registration failed and rollback was incomplete") from rollback_error
        raise
    return basis


__all__ = [
    "POST_PRODUCTION",
    "USE_TTS",
    "NarrationDelivery",
    "TtsSynthesisSettings",
    "build_narration_audio_basis",
    "build_narration_audio_basis_from_canonical_text",
    "canonical_narration_text",
    "register_narration_audio_transactionally",
]
