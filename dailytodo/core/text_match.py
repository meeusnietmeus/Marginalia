"""Matching what was typed against words: exactly, as the start of a word, inside one, or nearly.

Works on *folded* words (lower case, without accents) and is made to be quick in plain Python: the
words of an index are kept as one big string, so looking for a piece of a word is a search in that
string (done in C) and only the few words that could be a near miss are compared letter by letter.
No Qt and no storage in here, so it is plain unit-testable logic.
"""
from __future__ import annotations

import html
import re
import unicodedata
from dataclasses import dataclass
from typing import Iterable, Mapping, Sequence

# how good a match is
EXACT, PREFIX, INSIDE, NEAR, NEARER = 1.0, 0.8, 0.5, 0.25, 0.35
WORD = re.compile(r"[^\W_]+")
_PIECE = re.compile(r'"([^"]*)"?|(\S+)')
_ORDINARY = re.compile(r"[\w\s.,;:!?'’\"()\-/…]*")  # punctuation that doesn't matter in a search
MAX_WORDS = 400  # words of the index one typed word may stand for (the commonest are kept out last)


def fold(text: str) -> str:
    """Lower case and without accents: "Café" is found by "cafe" and the other way round."""
    text = text.lower()
    if text.isascii():
        return text
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


@dataclass(frozen=True, slots=True)
class Query:
    """What was typed: every word and every literal has to match."""

    words: tuple[str, ...]  # folded
    literals: tuple[str, ...] = ()  # folded; "in quotes", or with symbols in it (c++, x^2)
    exact: frozenset[str] = frozenset()  # words that come from a literal: never a near miss

    @property
    def empty(self) -> bool:
        return not self.words and not self.literals


def parse_query(typed: str) -> Query:
    words: list[str] = []
    literals: list[str] = []
    exact: set[str] = set()
    for match in _PIECE.finditer(typed):
        quoted, bare = match.groups()
        piece = " ".join(fold(quoted if bare is None else bare).split())
        found = WORD.findall(piece)
        if quoted is not None or not _ORDINARY.fullmatch(piece):
            if piece:
                literals.append(piece)
                exact.update(found)
        words += found
    return Query(tuple(dict.fromkeys(words)), tuple(dict.fromkeys(literals)), frozenset(exact))


def allowed_typos(word: str) -> int:
    """Short words have too many neighbours to guess at; a number is never a typo."""
    if len(word) < 4 or word.isdigit():
        return 0
    return 1 if len(word) < 8 else 2


def distance(typed: str, word: str, limit: int) -> tuple[int, int]:
    """(typos between ``typed`` and ``word``, typos between it and the best start of ``word``): a
    letter too many, missing, wrong, or two swapped. Anything over ``limit`` is just "too many"."""
    before: list[int] = []
    row = list(range(len(word) + 1))
    for i, a in enumerate(typed, 1):
        new = [i] + [0] * len(word)
        for j, b in enumerate(word, 1):
            best = row[j - 1] if a == b else 1 + min(row[j - 1], row[j], new[j - 1])
            if a != b and i > 1 and j > 1 and a == word[j - 2] and typed[i - 2] == b:
                best = min(best, before[j - 2] + 1)
            new[j] = best
        if min(new) > limit:
            return limit + 1, limit + 1
        before, row = row, new
    return row[-1], min(row)


class Vocabulary:
    """The distinct words of an index."""

    def __init__(self, words: Iterable[str]):
        self._words = set(words)
        self._blob = "\n" + "\n".join(sorted(self._words)) + "\n"

    def __len__(self) -> int:
        return len(self._words)

    def _containing(self, part: str) -> set[str]:
        blob, found, at = self._blob, set(), 0
        while (at := blob.find(part, at)) >= 0:
            start = blob.rfind("\n", 0, at) + 1 if part[0] != "\n" else at + 1
            end = blob.index("\n", at + 1)
            found.add(blob[start:end])
            at = end
        return found

    def literal(self, word: str, whole_word: bool = False) -> dict[str, float]:
        """The words ``word`` stands for, with how good each is."""
        found: dict[str, float] = {}
        if not whole_word:
            if len(word) > 2 or not word.isascii():  # "an" is in half of all words
                found = dict.fromkeys(self._containing(word), INSIDE)
            found.update(dict.fromkeys(self._containing("\n" + word), PREFIX))
        if word in self._words:
            found[word] = EXACT
        if len(found) > MAX_WORDS:  # the best, then the shortest (closest to what was typed)
            best = sorted(found, key=lambda w: (-found[w], len(w), w))[:MAX_WORDS]
            found = {w: found[w] for w in best}
        return found

    def near(self, word: str) -> dict[str, float]:
        """The words ``word`` could be a mistyped (start) of. A word with k typos still has one of
        its k + 1 parts intact, so only the words with such a part are looked at."""
        limit = allowed_typos(word)
        if limit == 0:
            return {}
        candidates: set[str] = set()
        size = len(word) / (limit + 1)
        for i in range(limit + 1):
            candidates |= self._containing(word[round(i * size):round((i + 1) * size)])
        if limit == 1:  # (two swapped letters can touch both halves)
            for i in range(len(word) - 1):
                candidates |= self._containing(
                    "\n" + word[:i] + word[i + 1] + word[i] + word[i + 2:]) if word[i] != word[i + 1] else set()
        found = {}
        letters = set(word)
        for candidate in candidates:
            if (len(candidate) < len(word) - limit or word in candidate
                    or len(letters.difference(candidate)) > limit):
                continue
            typos = min(distance(word, candidate[:len(word) + limit], limit))
            if typos <= limit:
                found[candidate] = NEARER if typos == 1 else NEAR
        return found


# ------------------------------------------------------------------ showing where it matched
def spans_in(text: str, stands_for: Mapping[str, Iterable[str]], literals: Sequence[str]) -> list[tuple[int, int]]:
    """Where the matches are. ``stands_for``: typed word -> the words of the index it matched."""
    sets = {typed: frozenset(words) for typed, words in stands_for.items()}
    spans = []
    for match in WORD.finditer(text):
        word = fold(match.group())
        best = None
        for typed, words in sets.items():
            if word not in words:
                continue
            at = word.find(typed)
            if at < 0 or len(word) != len(match.group()):
                best = match.span()  # a near miss: all of it
                break
            span = (match.start() + at, match.start() + at + len(typed))
            if best is None or span[1] - span[0] > best[1] - best[0]:
                best = span
        if best:
            spans.append(best)
    lowered = text.lower()
    for literal in literals:
        at = lowered.find(literal)
        while at >= 0:
            spans.append((at, at + len(literal)))
            at = lowered.find(literal, at + len(literal))
    merged: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


def snippet(text: str, stands_for: Mapping[str, Iterable[str]], literals: Sequence[str] = (),
            length: int = 220) -> tuple[str, list[tuple[int, int]]]:
    """The part of ``text`` with the most different matches in it (on one line, "…" where it was cut),
    and where in it they are."""
    text = " ".join(text.split())
    spans = spans_in(text, stands_for, literals)
    if len(text) <= length:
        return text, spans
    start = 0
    if spans and spans[-1][1] > length:
        def worth(first: int) -> tuple[int, int]:
            inside = [text[a:b].lower() for a, b in spans[first:first + 40] if b <= spans[first][0] + length * 0.7]
            return len(set(inside)), len(inside)

        first = max(range(min(len(spans), 200)), key=lambda i: (worth(i), -i))
        start = max(0, spans[first][0] - length // 5)
        if start > 0:
            start = text.find(" ", start, spans[first][0]) + 1 or spans[first][0]
    end = min(len(text), start + length)
    if end < len(text):
        end = max(text.rfind(" ", start, end), max((b for _, b in spans if b <= end), default=0), start + 1)
    head, tail = "… " if start else "", " …" if end < len(text) else ""
    shift = len(head) - start
    return (head + text[start:end] + tail,
            [(a + shift, b + shift) for a, b in spans if a >= start and b <= end])


def marked_html(text: str, spans: Sequence[tuple[int, int]], colour: str) -> str:
    """``text`` as styled text, with the matches in ``colour``."""
    parts, at = [], 0
    for start, end in spans:
        parts += [html.escape(text[at:start]), f'<b><font color="{colour}">', html.escape(text[start:end]), "</font></b>"]
        at = end
    return "".join(parts) + html.escape(text[at:])
