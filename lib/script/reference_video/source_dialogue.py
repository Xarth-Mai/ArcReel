"""Source-anchored speech handoff for the scene-first director."""

import re
import unicodedata
from collections.abc import Mapping, Sequence
from typing import Any, Literal, NamedTuple, cast

from pydantic import BaseModel, Field

from lib.project.asset_types import asset_name_comparison_key
from lib.script.reference_video.draft_validation import format_dialogue_line, normative_lines, source_anchor_lines

Delivery = Literal["dialogue", "native_inner_monologue", "offscreen_dialogue", "flashback_voice", "character_voiceover"]


class Quotation(NamedTuple):
    line: int
    text: str
    speaker: str = ""
    delivery: Delivery = "dialogue"


class SourceQuotation(BaseModel):
    quote: int = Field(ge=1)
    speaker: str = Field(min_length=1)
    delivery: Delivery
    story_function: str = Field(min_length=1)


class SourceDialogue(BaseModel):
    locked: list[SourceQuotation]


class DirectorShotCorrection(BaseModel):
    number: int = Field(ge=1)
    text: str = Field(min_length=1)


class DirectorDialogueRepair(BaseModel):
    shots: list[DirectorShotCorrection] = Field(min_length=1)


_SCRIPT_CUE = re.compile(r"([^:：。！？]{1,30}?)\s*(?:[（(]([^）)]+)[）)])?\s*[:：]\s*(\S.*?)\s*")
_SCRIPT_DELIVERY: dict[str, Delivery] = {
    "": "dialogue",
    "画内": "dialogue",
    "画外": "offscreen_dialogue",
    "画外对白": "offscreen_dialogue",
    "o.s.": "offscreen_dialogue",
    "心声": "native_inner_monologue",
    "内心独白": "native_inner_monologue",
    "回忆声音": "flashback_voice",
    "旁白": "character_voiceover",
    "画外音": "character_voiceover",
    "v.o.": "character_voiceover",
}


_SCRIPT_LEGACY_CUE = {"inner_monologue": "native_inner_monologue", "voiceover": "character_voiceover"}


def source_quotations(
    source: str, *, screenplay: bool = False, characters: Mapping[str, Any] | None = None
) -> list[Quotation]:
    names = {asset_name_comparison_key(name): name for name in characters or {}}
    owners: dict[str, set[str]] = {}
    for name, data in (characters or {}).items():
        if isinstance(data, Mapping) and isinstance(aliases := data.get("aliases"), list):
            for alias in aliases:
                if isinstance(alias, str):
                    owners.setdefault(asset_name_comparison_key(alias), set()).add(name)
    for alias, matches in owners.items():
        if len(matches) == 1:
            names.setdefault(alias, next(iter(matches)))
    indexed = []
    for number, line in enumerate(source_anchor_lines(source), 1):
        if screenplay:
            if marks := [mark for mark in normative_lines(line) if mark[1]]:
                indexed.extend(
                    Quotation(
                        number,
                        text,
                        names.get(speaker, speaker),
                        cast(Delivery, _SCRIPT_LEGACY_CUE.get(delivery, delivery)),
                    )
                    for delivery, speaker, text in marks
                )
                continue
            if cue := _SCRIPT_CUE.fullmatch(line.strip()):
                speaker = names.get(asset_name_comparison_key(cue[1]))
                text = cue[3]
                if (text.startswith("“") and text.endswith("”")) or (text.startswith('"') and text.endswith('"')):
                    text = text[1:-1]
                if speaker and (delivery := _SCRIPT_DELIVERY.get((cue[2] or "").strip().casefold())) and text:
                    indexed.append(Quotation(number, text, speaker, delivery))
                    continue
        quotes = [match[1] or match[2] for match in re.finditer(r'“([^”]+)”|"([^"]+)"', line)]
        if screenplay and not quotes and (cue := _SCRIPT_CUE.fullmatch(line.strip())):
            quotes = [cue[3]]
        indexed.extend(Quotation(number, quote) for quote in quotes if quote.strip())
    return indexed


def render_locked_dialogue(
    quotes: Sequence[Quotation], locks: Sequence[SourceQuotation]
) -> list[tuple[str, str, str, int, str]]:
    ids = [lock.quote for lock in locks]
    if ids != sorted(set(ids)) or any(number > len(quotes) for number in ids):
        raise ValueError("原文对白编号必须存在且按原文顺序唯一登记")
    selected = {lock.quote: lock for lock in locks}
    result = []
    for number, quote in enumerate(quotes, 1):
        if quote.speaker:
            result.append((quote.delivery, quote.speaker, quote.text, quote.line, "Preserve scripted speech"))
        elif lock := selected.get(number):
            result.append((lock.delivery, lock.speaker, quote.text, quote.line, lock.story_function))
    return result


def trace_locked_dialogue(
    shots: Sequence[str], locks: Sequence[tuple[str, str, str, int, str]]
) -> tuple[list[tuple[str, str, str, int, str]], list[dict], list[dict]]:
    actual = [(number, mark) for number, shot in enumerate(shots, 1) for mark in normative_lines(shot)]
    cursor = 0
    missing = []
    coverage = []
    matched = set()
    for lock in locks:
        delivery, speaker, exact, source_line, purpose = lock
        expected = unicodedata.normalize("NFC", exact)
        for start in range(cursor, len(actual)):
            remaining = expected
            for index in range(start, len(actual)):
                _, (route, owner, phrase) = actual[index]
                if (route, owner) != (delivery, speaker) or not phrase or not remaining.startswith(phrase):
                    break
                remaining = remaining[len(phrase) :]
                if not remaining:
                    cursor = index + 1
                    matched.update(range(start, cursor))
                    coverage.append(
                        {
                            "source_line": source_line,
                            "required": True,
                            "fact": purpose,
                            "shots": list(dict.fromkeys(number for number, _ in actual[start:cursor])),
                            "evidence": format_dialogue_line((delivery, speaker, exact)),
                        }
                    )
                    break
            if not remaining:
                break
        else:
            missing.append(lock)
    locked_texts = {unicodedata.normalize("NFC", lock[2]) for lock in locks}
    if not locked_texts or len(matched) == len(actual):
        return missing, coverage, []
    extras = []
    for start in range(len(actual)):
        phrase = ""
        route, owner, _ = actual[start][1]
        for index in range(start, len(actual)):
            _, (next_route, next_owner, words) = actual[index]
            if index in matched or (next_route, next_owner) != (route, owner):
                break
            phrase += words
            if phrase in locked_texts:
                extras.append(
                    {
                        "shots": list(dict.fromkeys(shot for shot, _ in actual[start : index + 1])),
                        "cue": format_dialogue_line((route, owner, phrase)),
                    }
                )
            if not any(text.startswith(phrase) and text != phrase for text in locked_texts):
                break
    return missing, coverage, extras
