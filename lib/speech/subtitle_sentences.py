"""Pure sentence splitting and reading-unit weighting for subtitle drafts.

Text that contains CJK characters follows the Chinese rule (cut after ``。！？…``),
including any foreign words embedded in it; all other text follows the Latin rule
(cut at ``.!?`` followed by whitespace, so abbreviations may be cut early).
"""

from __future__ import annotations

import re

from lib.infra.text_metrics import count_reading_units

_ZH_TERMINATORS = "。！？…"
_ZH_CLOSERS = "”’」』）】》)"
_ZH_SENTENCE = re.compile(
    rf"[{_ZH_TERMINATORS}]*[^{_ZH_TERMINATORS}]+[{_ZH_TERMINATORS}]*[{_ZH_CLOSERS}]*",
)
_LATIN_BOUNDARY = re.compile(r"(?<=[.!?])\s+")
_ZH_CLAUSE_BOUNDARY = re.compile(r"(?<=[，、；：])(?![”’」』）】》)])")
_LATIN_CLAUSE_BOUNDARY = re.compile(r"(?<=[,;:])\s+")


def _is_chinese(text: str) -> bool:
    return count_reading_units(text, "zh") > 0


def split_sentences(text: str) -> tuple[str, ...]:
    """Split ``text`` into trimmed sentences that keep their closing punctuation."""

    if _is_chinese(text):
        matches = list(_ZH_SENTENCE.finditer(text))
        pieces = [match.group() for match in matches]
        if matches:
            pieces[-1] += text[matches[-1].end() :]
    else:
        pieces = _LATIN_BOUNDARY.split(text)
    sentences = tuple(piece.strip() for piece in pieces if piece.strip())
    return sentences or (text.strip(),)


def subtitle_reading_units(text: str) -> int:
    """Return the timing weight of one sentence: Chinese counts characters, others count words."""

    language = "zh" if _is_chinese(text) else "en"
    return max(count_reading_units(text, language), 1)


def split_subtitle_cues(text: str) -> tuple[str, ...]:
    """Break long lines at existing clause boundaries while keeping short lines intact."""
    chinese = _is_chinese(text)
    limit = 18 if chinese else 12
    minimum = 6 if chinese else 4
    boundary = _ZH_CLAUSE_BOUNDARY if chinese else _LATIN_CLAUSE_BOUNDARY
    cues: list[str] = []
    for sentence in split_sentences(text):
        if subtitle_reading_units(sentence) <= limit:
            cues.append(sentence)
            continue
        current = ""
        for clause in boundary.split(sentence):
            joined = (current + ("" if chinese or not current else " ") + clause).strip()
            if (
                current
                and subtitle_reading_units(joined) > limit
                and subtitle_reading_units(current) >= minimum
                and subtitle_reading_units(clause) >= minimum
            ):
                cues.append(current)
                current = clause.strip()
            else:
                current = joined
        if current:
            cues.append(current)
    return tuple(cues)
