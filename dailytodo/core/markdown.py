"""Light markdown: ``- bullet``, ``# heading``, ``*italic*``, ``**bold**``, ``$formula$`` and ``code``.

Together with references.py these are the layers every text goes through on its way to the screen (the
picture of it is in qml/DailyTodo/Controls/TextLayers.qml). Code and formulas come before the rest,
or the stars in ``$a*b*c$`` would make it italic.

The stored text keeps the raw markers; this only decides how to *show* it. It works on the pieces
``references.segments`` produced, so bold and italic can wrap a link or a reference too. The markers
are dropped from the shown text and a ``-`` at the start of a line becomes a bullet, so a piece's
``text`` is always exactly what is drawn.

No Qt and no storage in here, so it is plain unit-testable logic.
"""
from __future__ import annotations

import re

_PLACEHOLDER = "￼"  # stands in for a non-text piece (link, resource, tag) while scanning
_BULLET = re.compile(r"^([ \t]*)[-*]( )", re.MULTILINE)
_HEADING = re.compile(r"^(#{1,6} +)(?=\S)", re.MULTILINE)
_BOLD = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*")
# $...$ opens before a non-space, closes after one and not before a digit: "$5 and $6" is prices
_MATH = re.compile(r"\$(?=[^\s$])([^$\n" + _PLACEHOLDER + r"]+?)(?<=[^\s$])\$(?!\d)")
# $$...$$, a formula on its own in other programs
_DISPLAY = re.compile(r"\$\$ *([^$\n" + _PLACEHOLDER + r"]+?) *\$\$")
# ```code``` over several lines, with or without the name of its language
_FENCE = re.compile(r"```(?:[\w+#.-]*\n)?([^`" + _PLACEHOLDER + r"]+?)\n?```")
# `code`: anything but a backtick, on one line
_CODE = re.compile(r"`([^`\n" + _PLACEHOLDER + r"]+)`")
_ITALIC = re.compile(r"\*(?=[^\s*])(.+?)(?<=[^\s*])\*")
BULLET_CHAR = "•"
MARK, UNMARK = "\ue000", "\ue001"  # around what a search found (private characters: nobody types them)
_WHOLE = (_CODE, _DISPLAY, _MATH, _BOLD)


def cut_at(text: str, position: int) -> int:
    """Where to cut ``text`` instead of at ``position``, so that no formula, code or bold part is cut
    in half: before it."""
    for pattern in _WHOLE:
        for match in pattern.finditer(text):
            if match.start() < position < match.end():
                position = match.start()
    return position


def mark(text: str, spans: list[tuple[int, int]]) -> str:
    """``text`` with these parts marked as found, for ``split_marks`` to see after the other layers."""
    parts, at = [], 0
    for start, end in spans:
        parts += [text[at:start], MARK, text[start:end], UNMARK]
        at = end
    return "".join(parts) + text[at:]


def split_marks(pieces: list[dict]) -> list[dict]:
    """Take the marks out again: every piece gets "marked", and is split where that changes. Code and
    formulas stay whole, and are marked when anything in them is."""
    out: list[dict] = []
    on = False
    for piece in pieces:
        runs: list[tuple[str, bool]] = []
        for part in re.split(f"([{MARK}{UNMARK}])", piece["text"]):
            if part in (MARK, UNMARK):
                on = part == MARK
            elif part:
                runs.append((part, on))
        if {piece["type"], piece.get("inner")} & {"code", "math"} and runs:
            runs = [("".join(t for t, _ in runs), any(m for _, m in runs))]
        out += [{**piece, "text": t, "marked": m} for t, m in runs]
    return out


def style_pieces(pieces: list[dict]) -> list[dict]:
    """Give every piece "bold" / "italic" flags and a "heading" level (0: none), drop the markers
    and turn ``- `` into a bullet."""
    flat: list[str] = []
    owner: list[tuple[int, int]] = []  # flat index -> (piece index, offset inside its text)
    for index, piece in enumerate(pieces):
        if piece["type"] == "text":
            for offset, char in enumerate(piece["text"]):
                flat.append(char)
                owner.append((index, offset))
        else:
            flat.append(_PLACEHOLDER)
            owner.append((index, 0))
    text = "".join(flat)

    # code and formulas are taken out first and left alone by everything else: start -> (type, text)
    atoms: dict[int, tuple[str, str]] = {}
    in_atom = [False] * len(text)
    scan = text
    for kind, pattern in (("code", _FENCE), ("code", _CODE), ("math", _DISPLAY), ("math", _MATH)):
        for match in pattern.finditer(scan):
            atoms[match.start()] = (kind, match.group(1))
            for i in range(match.start(), match.end()):
                in_atom[i] = True
        # what is taken can't be taken again (`$x$` inside code stays code)
        scan = "".join(_PLACEHOLDER if taken else c for c, taken in zip(text, in_atom))

    removed = [False] * len(text)
    bold = [False] * len(text)
    italic = [False] * len(text)

    for match in _BULLET.finditer(text):
        if not in_atom[match.start() + len(match.group(1))]:
            flat[match.start() + len(match.group(1))] = BULLET_CHAR
    heading = [0] * len(text)
    for match in _HEADING.finditer(text):
        if not in_atom[match.start()]:
            end = text.find("\n", match.start())
            for i in range(match.start(), len(text) if end < 0 else end):
                heading[i] = match.group(1).count("#")
                removed[i] = i < match.end()
                bold[i] = True

    # emphasis never crosses a line: scan each line on its own
    line_start = 0
    for line in text.split("\n"):
        line_range = list(range(line_start, line_start + len(line)))
        _mark(text, [i for i in line_range if not in_atom[i]], _BOLD, 2, removed, bold)
        # bold's markers are gone, so they can't pair up as italic ones
        _mark(text, [i for i in line_range if not removed[i] and not in_atom[i]], _ITALIC, 1, removed, italic)
        line_start += len(line) + 1

    out: list[dict] = []
    for i, char in enumerate(flat):
        if in_atom[i]:
            if i in atoms:  # code or a formula is one piece; its other characters are skipped
                out.append({"type": atoms[i][0], "text": atoms[i][1], "id": -1, "missing": False,
                            "url": "", "bold": bold[i], "italic": italic[i], "heading": heading[i]})
            continue
        if removed[i]:
            continue
        index, _ = owner[i]
        piece = pieces[index]
        flags = (bold[i], italic[i], heading[i])
        if piece["type"] != "text":
            out.append({**piece, "bold": flags[0], "italic": flags[1], "heading": flags[2]})
        elif out and out[-1]["type"] == "text" and out[-1]["_src"] == index \
                and (out[-1]["bold"], out[-1]["italic"], out[-1]["heading"]) == flags:
            out[-1]["text"] += char
        else:
            out.append({**piece, "text": char, "bold": flags[0], "italic": flags[1], "heading": flags[2], "_src": index})
    for piece in out:
        piece.pop("_src", None)
    return out


def _mark(text: str, indexes: list[int], pattern: re.Pattern, width: int, removed: list[bool],
          styled: list[bool]) -> None:
    """Style every match of ``pattern`` in the characters at ``indexes`` and mark the ``width``
    markers on each side of it as removed."""
    shown = "".join(text[i] for i in indexes)
    for match in pattern.finditer(shown):
        start, end = match.start(), match.end()
        for k in list(range(start, start + width)) + list(range(end - width, end)):
            removed[indexes[k]] = True
        for k in range(start + width, end - width):
            styled[indexes[k]] = True
