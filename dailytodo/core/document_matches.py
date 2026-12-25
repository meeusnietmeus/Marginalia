"""Finding what was typed in the text of one document (Ctrl+F in a PDF's tab).

Unlike the search over everything (``search_index.py``) this looks for exactly what was typed, spaces
and all, as a reader expects of Ctrl+F. Capitals, accents, the kind of quotes and dashes, and where a
line ends don't matter. No Qt and no storage in here, so it is plain unit-testable logic.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Sequence

Span = tuple[int, int]

_LINE_END_HYPHEN = re.compile(r"(?<=[^\W\d_])[-\u00ad\u2010\u0002\ufffe]\s*\n\s*(?=[^\W\d_])")
_GAP = re.compile(r"[\s\x00]+")
_LIGATURES = {"ffi": "ffi|\ufb03|\ufb00i|f\ufb01", "ffl": "ffl|\ufb04|\ufb00l|f\ufb02", "ff": "ff|\ufb00",
              "fi": "fi|\ufb01", "fl": "fl|\ufb02"}  # letters a PDF may hold as one character


class _Same(dict):
    """Letter -> the letter it is looked for as. Always one for one, so places in the text stay put."""

    def __missing__(self, code: int) -> str:
        letter = chr(code).lower()
        plain = "".join(c for c in unicodedata.normalize("NFKD", letter) if not unicodedata.combining(c))
        self[code] = plain if len(plain) == 1 else letter if len(letter) == 1 else chr(code)
        return self[code]


_SAME = _Same({ord(c): "'" for c in "\u2018\u2019\u201b\u2032"} | {ord(c): '"' for c in "\u201c\u201d\u201e\u2033"}
              | {ord(c): "-" for c in "\u2010\u2011\u2012\u2013\u2014\u2212"})


def fold_letters(text: str) -> str:
    """Lower case, without accents, and exactly as long as ``text``."""
    return text.lower() if text.isascii() else text.translate(_SAME)


def pattern(typed: str, whole_word: bool = False) -> re.Pattern[str] | None:
    """What to look for in text that went through ``fold_letters``; None: nothing was typed."""
    wanted = " ".join(fold_letters(typed).split())
    if not wanted:
        return None
    found = re.escape(wanted)
    found = found.replace(r"\-", "-?")  # (a hyphen at the end of a line is gone from the text)
    if found.strip("-?") == "":
        found = re.escape(wanted)
    found = re.sub("ffi|ffl|ff|fi|fl", lambda m: f"(?:{_LIGATURES[m.group()]})", found)
    if whole_word:
        found = (r"(?<!\w)" if re.match(r"\w", wanted) else "") + found + (r"(?!\w)" if re.search(r"\w$", wanted) else "")
    return re.compile(found)


def find(wanted: re.Pattern[str], folded: str) -> list[Span]:
    return [m.span() for m in wanted.finditer(folded)]


def clean_with_places(raw: str) -> tuple[str, list[int]]:
    """The text of a page as ``storage/text_index.clean_text`` makes it (on one line, words that were
    split at the end of a line whole), and for each letter where it was in ``raw``."""
    letters: list[str] = []
    places: list[int] = []
    at = 0
    for start, end in [m.span() for m in _LINE_END_HYPHEN.finditer(raw)] + [(len(raw), len(raw))]:
        letters += raw[at:start]
        places += range(at, start)
        at = end
    text = "".join(letters)
    out: list[str] = []
    kept: list[int] = []
    at = 0
    for match in _GAP.finditer(text):
        out.append(text[at:match.start()])
        kept += places[at:match.start()]
        if 0 < match.start() and match.end() < len(text):
            out.append(" ")
            kept.append(places[match.start()])
        at = match.end()
    out.append(text[at:])
    kept += places[at:]
    return "".join(out), kept


def around(text: str, span: Span, before: int = 34, after: int = 110) -> tuple[str, Span]:
    """A line of ``text`` around a match, cut between words, and where the match is in it."""
    start, end = max(0, span[0] - before), min(len(text), span[1] + after)
    if start:
        start = text.find(" ", start, span[0]) + 1 or start
    if end < len(text):
        cut = text.rfind(" ", span[1], end)
        end = cut if cut > 0 else end
    head = "… " if start else ""
    shift = len(head) - start
    return head + text[start:end] + (" …" if end < len(text) else ""), (span[0] + shift, span[1] + shift)


def merge_lines(boxes: Sequence[Sequence[float]]) -> list[list[float]]:
    """Boxes of single letters ([x, y, width, height], in reading order) as one box per line."""
    lines: list[list[float]] = []
    for x, y, width, height in boxes:
        if width <= 0 and height <= 0:
            continue
        line = lines[-1] if lines else None
        if line and x >= line[0] - 1 and y < line[1] + line[3] + 1 and line[1] < y + height + 1:
            right, bottom = max(line[0] + line[2], x + width), max(line[1] + line[3], y + height)
            line[1] = min(line[1], y)
            line[2], line[3] = right - line[0], bottom - line[1]
        else:
            lines.append([x, y, width, height])
    return lines
