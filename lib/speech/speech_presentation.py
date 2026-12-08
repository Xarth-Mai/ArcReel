"""Transport-neutral presentation of one paid video generation unit.

The module is the presentation phase adjacent to :mod:`lib.speech.speech_composition`.
It owns subtitle timing and audio placement, while project/version selection,
media probing, browser playback, and editor serialization remain adapters.
"""

from __future__ import annotations

import base64
import json
import math
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Literal, Protocol
from unicodedata import normalize

from lib.artifacts.artifact_manifest import ArtifactBasis, ArtifactBasisDescriptor
from lib.infra.content_digest import canonical_json_digest, unprefixed
from lib.infra.path_safety import try_safe_join
from lib.speech.narration_delivery import POST_PRODUCTION, USE_TTS
from lib.speech.speech_artifact_provenance import (
    RenditionVariant,
    SelectedMediaEvidence,
    SubtitleUtteranceEvidence,
    build_mechanical_subtitle_basis,
    build_presentation_basis,
    project_subtitle_utterances,
)
from lib.speech.speech_composition import SpeechMode, SpeechOwner, SpeechPreparation
from lib.speech.subtitle_sentences import subtitle_reading_units

MICROSECONDS_PER_SECOND = 1_000_000
MediaSelection = Literal["current", "history"]
MediaCurrency = Literal["current", "stale"]


def presentation_artifact_paths(episode: int, resource_id: str, variant: RenditionVariant) -> tuple[str, str]:
    """Return the canonical persisted subtitle and presentation paths."""

    if type(episode) is not int or episode <= 0:
        raise ValueError("episode must be a positive integer")
    if not resource_id:
        raise ValueError("resource_id must be a non-empty string")
    if variant not in {POST_PRODUCTION, USE_TTS}:
        raise ValueError(f"unsupported rendition variant: {variant!r}")
    token = base64.urlsafe_b64encode(resource_id.encode("utf-8")).decode("ascii").rstrip("=")
    return (
        f"subtitles/episode_{episode}/{token}.{variant}.json",
        f"presentations/episode_{episode}/{token}.{variant}.json",
    )


@dataclass(frozen=True, slots=True)
class PresentationMedia:
    """One immutable selected version used by a presentation."""

    artifact_path: str
    version: int
    selection: MediaSelection
    currency: MediaCurrency
    evidence: SelectedMediaEvidence

    def __post_init__(self) -> None:
        if not self.artifact_path:
            raise ValueError("artifact_path must be a non-empty string")
        if type(self.version) is not int or self.version <= 0:
            raise ValueError("version must be a positive integer")
        if self.selection not in {"current", "history"}:
            raise ValueError("selection must be current or history")
        if self.currency not in {"current", "stale"}:
            raise ValueError("currency must be current or stale")


@dataclass(frozen=True, slots=True)
class SubtitleCue:
    """One contiguous subtitle interval in the source media timeline."""

    start_microseconds: int
    duration_microseconds: int
    text: str
    owner: SpeechOwner
    speaker: str | None

    @property
    def end_microseconds(self) -> int:
        return self.start_microseconds + self.duration_microseconds

    def to_dict(self) -> dict[str, object]:
        return {
            "start_microseconds": self.start_microseconds,
            "duration_microseconds": self.duration_microseconds,
            "text": self.text,
            "owner": self.owner.value,
            "speaker": self.speaker,
        }


class SubtitleTimingPolicy(Protocol):
    """Replaceable timing policy that does not own speech or artifact identity."""

    @property
    def basis_identity(self) -> dict[str, object]:
        raise NotImplementedError

    def distribute(
        self,
        utterances: tuple[SubtitleUtteranceEvidence, ...],
        *,
        boundary_microseconds: int,
    ) -> tuple[SubtitleCue, ...]:
        raise NotImplementedError


@dataclass(frozen=True, slots=True)
class MechanicalSubtitleTiming:
    """Allocate a real media boundary across sentences by reading-unit proportion."""

    policy_version: int = 2

    def __post_init__(self) -> None:
        if type(self.policy_version) is not int or self.policy_version <= 0:
            raise ValueError("policy_version must be a positive integer")

    @property
    def basis_identity(self) -> dict[str, object]:
        return {
            "kind": "mechanical-sentence-reading-units",
            "version": self.policy_version,
        }

    def distribute(
        self,
        utterances: tuple[SubtitleUtteranceEvidence, ...],
        *,
        boundary_microseconds: int,
    ) -> tuple[SubtitleCue, ...]:
        if type(boundary_microseconds) is not int or boundary_microseconds <= 0:
            raise ValueError("boundary_microseconds must be a positive integer")
        if not utterances:
            return ()
        weights = tuple(subtitle_reading_units(utterance.text) for utterance in utterances)
        total_weight = sum(weights)

        cues: list[SubtitleCue] = []
        cumulative = 0
        for utterance, weight in zip(utterances, weights, strict=True):
            start = boundary_microseconds * cumulative // total_weight
            cumulative += weight
            end = boundary_microseconds * cumulative // total_weight
            if end <= start:
                raise ValueError("media boundary is too short for its subtitle utterances")
            cues.append(
                SubtitleCue(
                    start_microseconds=start,
                    duration_microseconds=end - start,
                    text=utterance.text,
                    owner=utterance.owner,
                    speaker=utterance.speaker,
                )
            )
        return tuple(cues)


@dataclass(frozen=True, slots=True)
class RecordedSpeechTiming:
    """Word times measured from the selected audio guide the original subtitle text."""

    words: tuple[tuple[int, int, str], ...]

    @classmethod
    def read(cls, project_path: Path, media: SelectedMediaEvidence) -> RecordedSpeechTiming | None:
        token = unprefixed(media.content_digest)
        path = try_safe_join(project_path, f"subtitles/timing/{token}.json")
        if path is None:
            return None
        try:
            rows = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        if not isinstance(rows, list) or not all(
            isinstance(row, list)
            and len(row) == 3
            and type(row[0]) is int
            and type(row[1]) is int
            and 0 <= row[0] < row[1]
            and isinstance(row[2], str)
            for row in rows
        ):
            raise ValueError("invalid recorded speech timing")
        return cls(tuple((start, end, text) for start, end, text in rows))

    @property
    def basis_identity(self) -> dict[str, object]:
        return {"kind": "recorded-word-times", "version": 1, "words": canonical_json_digest(self.words)}

    def distribute(
        self,
        utterances: tuple[SubtitleUtteranceEvidence, ...],
        *,
        boundary_microseconds: int,
    ) -> tuple[SubtitleCue, ...]:
        def letters(text: str) -> str:
            return "".join(char for char in normalize("NFKC", text).casefold() if char.isalnum())

        recognized: list[str] = []
        timing: list[tuple[int, int]] = []
        for start, end, word in self.words:
            text = letters(word)
            if end > boundary_microseconds:
                continue
            recognized.append(text)
            timing.extend([(start, end)] * len(text))
        intended = [letters(utterance.text) for utterance in utterances]
        matches = {
            planned + offset: heard + offset
            for planned, heard, length in SequenceMatcher(
                None, "".join(intended), "".join(recognized), autojunk=False
            ).get_matching_blocks()
            for offset in range(length)
        }
        cues: list[SubtitleCue] = []
        offset = 0
        for utterance, text in zip(utterances, intended, strict=True):
            positions = [matches[index] for index in range(offset, offset + len(text)) if index in matches]
            offset += len(text)
            if not positions or len(positions) != len(text) or positions[-1] - positions[0] + 1 != len(positions):
                continue
            start, end = timing[positions[0]][0], timing[positions[-1]][1]
            if cues:
                start = max(start, cues[-1].end_microseconds)
            if end > start:
                cues.append(SubtitleCue(start, end - start, utterance.text, utterance.owner, utterance.speaker))
        return tuple(cues)


@dataclass(frozen=True, slots=True)
class VideoPresentationTrack:
    media: PresentationMedia
    start_microseconds: int
    duration_microseconds: int
    audio_enabled: bool
    gain: float

    def to_dict(self) -> dict[str, object]:
        return {
            **_media_dict(self.media),
            "start_microseconds": self.start_microseconds,
            "duration_microseconds": self.duration_microseconds,
            "audio_enabled": self.audio_enabled,
            "gain": self.gain,
        }


@dataclass(frozen=True, slots=True)
class NarrationPresentationTrack:
    media: PresentationMedia
    start_microseconds: int
    duration_microseconds: int
    gain: float

    def to_dict(self) -> dict[str, object]:
        return {
            **_media_dict(self.media),
            "start_microseconds": self.start_microseconds,
            "duration_microseconds": self.duration_microseconds,
            "gain": self.gain,
        }


@dataclass(frozen=True, slots=True)
class SpeechPresentation:
    """Single source consumed by browser, download, and editing adapters."""

    unit_id: str
    variant: RenditionVariant
    speech_mode: SpeechMode
    selection: MediaSelection
    currency: MediaCurrency
    video: VideoPresentationTrack
    narration_audio: NarrationPresentationTrack | None
    subtitles: tuple[SubtitleCue, ...]
    subtitle_basis: ArtifactBasis
    presentation_basis: ArtifactBasis
    timing: Literal["mechanical", "recorded"] = "mechanical"
    subtitles_adjustable: bool = True
    provenance: Literal["verified"] = "verified"

    def subtitle_artifact_dict(self) -> dict[str, object]:
        return {
            "schema_version": 1,
            "unit_id": self.unit_id,
            "variant": self.variant,
            "timing": self.timing,
            "adjustable": self.subtitles_adjustable,
            "basis": ArtifactBasisDescriptor.from_basis(self.subtitle_basis).to_dict(),
            "cues": [cue.to_dict() for cue in self.subtitles],
        }

    def subtitles_webvtt(self) -> str:
        return subtitles_webvtt(self.subtitles)

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": 1,
            "provenance": self.provenance,
            "unit_id": self.unit_id,
            "variant": self.variant,
            "speech_mode": self.speech_mode.value,
            "selection": self.selection,
            "currency": self.currency,
            "video": self.video.to_dict(),
            "narration_audio": self.narration_audio.to_dict() if self.narration_audio is not None else None,
            "subtitles": [cue.to_dict() for cue in self.subtitles],
            "subtitle_basis": ArtifactBasisDescriptor.from_basis(self.subtitle_basis).to_dict(),
            "presentation_basis": ArtifactBasisDescriptor.from_basis(self.presentation_basis).to_dict(),
            "timing": self.timing,
            "subtitles_adjustable": self.subtitles_adjustable,
            "subtitles_webvtt": self.subtitles_webvtt(),
        }


def materialize_speech_presentation(
    preparation: SpeechPreparation,
    *,
    variant: RenditionVariant,
    video: PresentationMedia,
    provider_audio_enabled: bool,
    narration_audio: PresentationMedia | None = None,
    timing: SubtitleTimingPolicy | None = None,
    subtitle_sentences_prepared: bool = False,
) -> SpeechPresentation:
    """Materialize one validated presentation from selected real media."""

    if preparation.problems or preparation.mode is None:
        raise ValueError("presentation requires an admitted speech preparation")
    if variant not in {POST_PRODUCTION, USE_TTS}:
        raise ValueError(f"unsupported rendition variant: {variant!r}")
    if variant == USE_TTS and preparation.mode is not SpeechMode.NARRATOR_VOICEOVER:
        raise ValueError("use_tts presentation requires narrator voiceover")
    if variant == USE_TTS and narration_audio is None:
        raise ValueError("use_tts presentation requires narration audio")
    if variant == POST_PRODUCTION and narration_audio is not None:
        raise ValueError("post_production presentation cannot include narration audio")

    video_duration = _duration_microseconds(video.evidence.actual_duration_seconds)
    narration_duration: int | None = None
    if narration_audio is not None:
        narration_duration = _duration_microseconds(narration_audio.evidence.actual_duration_seconds)

    timing_adapter = timing or MechanicalSubtitleTiming()
    utterances = project_subtitle_utterances(preparation, subtitle_sentences_prepared=subtitle_sentences_prepared)
    subtitle_boundary = narration_duration if narration_duration is not None else video_duration
    assert subtitle_boundary is not None
    subtitles = timing_adapter.distribute(utterances, boundary_microseconds=subtitle_boundary)
    subtitle_basis = build_mechanical_subtitle_basis(
        preparation,
        variant=variant,
        video=video.evidence,
        narration_audio=narration_audio.evidence if narration_audio is not None else None,
        timing_policy=timing_adapter.basis_identity,
        subtitle_sentences_prepared=subtitle_sentences_prepared,
    )
    presentation_basis = build_presentation_basis(
        variant=variant,
        video=video.evidence,
        subtitle=subtitle_basis,
        narration_audio=narration_audio.evidence if narration_audio is not None else None,
        provider_audio_enabled=provider_audio_enabled,
    )
    sources = (video,) if narration_audio is None else (video, narration_audio)
    selection: MediaSelection = "history" if any(source.selection == "history" for source in sources) else "current"
    currency: MediaCurrency = "stale" if any(source.currency == "stale" for source in sources) else "current"
    return SpeechPresentation(
        unit_id=preparation.unit_id,
        variant=variant,
        speech_mode=preparation.mode,
        selection=selection,
        currency=currency,
        video=VideoPresentationTrack(
            media=video,
            start_microseconds=0,
            duration_microseconds=video_duration,
            audio_enabled=provider_audio_enabled,
            gain=1.0 if provider_audio_enabled else 0.0,
        ),
        narration_audio=(
            NarrationPresentationTrack(
                media=narration_audio,
                start_microseconds=0,
                duration_microseconds=narration_duration,
                gain=1.0,
            )
            if narration_audio is not None and narration_duration is not None
            else None
        ),
        subtitles=subtitles,
        subtitle_basis=subtitle_basis,
        presentation_basis=presentation_basis,
        timing="recorded" if isinstance(timing_adapter, RecordedSpeechTiming) else "mechanical",
    )


def _duration_microseconds(seconds: float) -> int:
    if not math.isfinite(seconds) or seconds <= 0:
        raise ValueError("media duration must be positive and finite")
    duration = round(float(seconds) * MICROSECONDS_PER_SECOND)
    if duration <= 0:
        raise ValueError("media duration is below one microsecond")
    return duration


def _media_dict(media: PresentationMedia) -> dict[str, object]:
    return {
        "artifact_path": media.artifact_path,
        "version": media.version,
        "selection": media.selection,
        "currency": media.currency,
        "basis": media.evidence.basis.to_dict(),
        "content_digest": media.evidence.content_digest,
        "actual_duration_seconds": media.evidence.actual_duration_seconds,
    }


def subtitles_webvtt(cues: tuple[SubtitleCue, ...]) -> str:
    lines = ["WEBVTT", ""]
    for index, cue in enumerate(cues, start=1):
        lines.extend(
            (
                str(index),
                f"{_vtt_timestamp(cue.start_microseconds)} --> {_vtt_timestamp(cue.end_microseconds)}",
                _webvtt_cue_text(cue.text),
                "",
            )
        )
    return "\n".join(lines)


def _webvtt_cue_text(text: str) -> str:
    return "\n".join(line for line in text.split("\n") if line.strip())


def _vtt_timestamp(microseconds: int) -> str:
    milliseconds = microseconds // 1_000
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    seconds, millis = divmod(remainder, 1_000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{millis:03d}"


__all__ = [
    "MechanicalSubtitleTiming",
    "MediaCurrency",
    "MediaSelection",
    "NarrationPresentationTrack",
    "PresentationMedia",
    "SpeechPresentation",
    "SubtitleCue",
    "SubtitleTimingPolicy",
    "VideoPresentationTrack",
    "materialize_speech_presentation",
    "presentation_artifact_paths",
    "subtitles_webvtt",
]
