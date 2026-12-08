"""Shared narration selection for the workflow plan and TTS tool."""

from collections.abc import Sequence
from typing import Any

from lib.artifacts.artifact_manifest import ArtifactKey
from lib.generation.generation_result import (
    GenerationAction,
    GenerationCandidate,
    GenerationProblem,
    GenerationProblemCode,
)
from lib.script.script_models import get_generated_assets
from lib.speech.narration_delivery import canonical_narration_text
from lib.speech.speech_composition import SpeechAdmission, SpeechMode, admit_script_unit


def _tts_admission_problem(admission: SpeechAdmission) -> GenerationProblem | None:
    """Classify why one unit cannot receive narrator TTS, if it cannot."""

    if not admission.allowed:
        first = admission.problems[0]
        return GenerationProblem(
            code=first.code.value,
            detail=f"unit {admission.unit_id} 发声准入未通过：{first.reason.value}",
            action=(
                GenerationAction.REPLAN_UNIT if first.action.value == "replan_unit" else GenerationAction.FIX_INPUT
            ),
            params={"speech_action": first.action.value},
        )
    if admission.mode is not SpeechMode.NARRATOR_VOICEOVER:
        return GenerationProblem(
            code="tts_not_applicable",
            detail=f"unit {admission.unit_id} 的发声不属于叙述旁白，不产出 TTS",
            action=GenerationAction.NONE,
        )
    if not canonical_narration_text(admission.preparation):
        return GenerationProblem(
            code=GenerationProblemCode.UNIT_REQUEST_INVALID,
            detail=f"unit {admission.unit_id} 没有可合成的旁白文本",
            action=GenerationAction.FIX_INPUT,
        )
    return None


def narration_candidates(
    items: Sequence[dict[str, Any]],
    id_field: str,
    kind: str,
    *,
    episode: int,
    explicit: bool,
) -> tuple[list[GenerationCandidate], dict[str, GenerationProblem]]:
    """Build the addressable TTS units plus the reasons some cannot be generated.

    Units whose speech is not narrator-owned are candidates only when the caller
    named them: a missing-only sweep must not present them as gaps.
    """

    candidates: list[GenerationCandidate] = []
    problems: dict[str, GenerationProblem] = {}
    for item in items:
        resource_id = item.get(id_field)
        if not isinstance(resource_id, str) or not resource_id:
            continue
        problem = _tts_admission_problem(admit_script_unit(kind, item))
        if problem is not None:
            if not explicit:
                continue
            problems[resource_id] = problem
        candidates.append(
            GenerationCandidate(
                unit_id=resource_id,
                artifact_key=ArtifactKey.episode_audio(episode, resource_id),
                artifact_path=get_generated_assets(item).get("narration_audio"),
            )
        )
    return candidates, problems
