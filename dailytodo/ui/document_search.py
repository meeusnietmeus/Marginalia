"""Ctrl+F in a PDF: every match in the document, and where the matches are on the pages in view.

(Not Qt's PdfSearchModel by itself: that reads one page every tenth of a second, on the window's
thread, and starts over with every letter typed.) All the work is done on a thread that lives while
the search is open. The text of the pages comes from the index of the search over everything
(``storage/text_index.py``) when that has it, which takes milliseconds; otherwise the pages are read
here, beginning with the one that is showing, and matches come in as they are found. *Where* a match
is on its page takes some 10 to 30 ms per page to find out, so that is only done for pages on screen.
"""
from __future__ import annotations

import os
import re
import sqlite3
import threading
import time
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import Property, QAbstractListModel, QEventLoop, QModelIndex, QObject, Qt, Signal, Slot

from ..core.document_matches import Span, around, clean_with_places, find, fold_letters, merge_lines, pattern
from ..core.text_match import marked_html
from ..storage.text_index import TextIndex

REPORT_EVERY = 0.15  # seconds between reports while pages are being read
LET_GO_AFTER = 5.0  # seconds without work after which the file is closed (it may have to be replaced)
ONE_BY_ONE = 40  # matches per page measured one at a time, when the quick way doesn't work out
TICKS = 300  # different places for marks along the scroll bar


@dataclass(frozen=True, slots=True)
class Query:
    number: int
    text: str
    whole_word: bool
    page: int  # where the reader is: reading starts here


@dataclass(frozen=True, slots=True)
class Found:
    query: Query
    pages: list[tuple[int, list[Span]]]  # by page (1-based); only pages with matches
    texts: dict[int, str]
    unread: list[int]  # pages that have not been looked at yet
    ticks: list[float]  # where in the document (0 - 1) there are matches


def _ticks(pages: list[tuple[int, list[Span]]], texts: dict[int, str], page_count: int) -> list[float]:
    return sorted({round((page - 1 + a / max(1, len(texts[page]))) / page_count * TICKS) / TICKS
                   for page, spans in pages for a, _ in spans})


class _Reader:
    """The work, on the thread of the search. Knows nothing of queries that were overtaken."""

    def __init__(self, path: str, text_index: Path | None):
        self._path = path
        self._index = text_index
        self._stamp: tuple[float, int] | None = None
        self._document = None
        self._model = None
        self.texts: dict[int, str] = {}  # as in the index: on one line
        self._folded: dict[int, str] = {}
        self.unread: list[int] = []
        self.page_count = 0

    def close(self) -> None:
        if self._document is not None:
            self._model.setDocument(None)
            self._document.close()
            self._document = self._model = None

    @property
    def is_open(self) -> bool:
        return self._document is not None

    def _open(self):
        if self._document is None:
            from PySide6.QtPdf import QPdfDocument, QPdfSearchModel

            self._document = QPdfDocument()
            self._document.load(self._path)
            self._model = QPdfSearchModel()
            self._model.setDocument(self._document)
        return self._document

    def catch_up(self) -> None:
        """Start over when the file is not the one that was read."""
        try:
            stat = os.stat(self._path)
            stamp = stat.st_mtime, stat.st_size
        except OSError:
            stamp = None
        if stamp is not None and stamp == self._stamp:
            return
        self.close()
        self._stamp = stamp
        self.texts, self._folded = {}, {}  # (new ones: the old may still be in use)
        self.page_count = max(0, self._open().pageCount()) if stamp else 0
        known = self._from_index()
        if known is None:
            self.unread = list(range(1, self.page_count + 1))
        else:
            self.unread = []
            for page in range(1, self.page_count + 1):
                self._add(page, known.get(page, ""))

    def _from_index(self) -> dict[int, str] | None:
        if self._index is None or self._stamp is None or not self._index.exists():
            return None
        try:
            index = TextIndex(self._index)
            try:
                return index.pages(self._path, self._stamp)
            finally:
                index.close()
        except (sqlite3.Error, OSError):
            return None

    def _add(self, page: int, text: str) -> None:
        self.texts[page] = text
        self._folded[page] = fold_letters(text)

    def read_next(self, near: int) -> int:
        """Read one more page: from ``near`` to the end, then the ones before it."""
        at = bisect_left(self.unread, near)
        page = self.unread.pop(at if at < len(self.unread) else 0)
        self._add(page, clean_with_places(self._open().getAllText(page - 1).text())[0])
        return page

    def find(self, wanted: re.Pattern[str], page: int) -> list[Span]:
        return find(wanted, self._folded[page])

    def places(self, wanted: re.Pattern[str], page: int) -> list[list[list[float]]]:
        """For every match on a page its boxes: [x, y, width, height] in points, one per line."""
        document = self._open()
        raw = document.getAllText(page - 1).text()
        text, at = clean_with_places(raw)
        spans = [(at[a], at[b - 1] + 1) for a, b in find(wanted, fold_letters(text))]
        # Asking for one stretch of text takes as long as reading the page, so let Qt look for the
        # text of the match: that gives the boxes of all of them in one go, in the same order.
        boxes: dict[int, list[list[float]]] = {}
        for same in dict.fromkeys(" ".join(raw[a:b].lower().split()) for a, b in spans):
            starts = [m.start() for m in re.finditer(r"\s+".join(map(re.escape, same.split())), raw, re.IGNORECASE)]
            self._model.setSearchString(same)
            results = self._model.resultsOnPage(page - 1)
            if len(results) == len(starts):
                for start, result in zip(starts, results):
                    boxes[start] = merge_lines([(r.x(), r.y(), r.width(), r.height()) for r in result.rectangles()])
        places, measured = [], 0
        for a, b in spans:
            if a not in boxes and measured < ONE_BY_ONE:
                measured += 1
                bounds = [p.boundingRect() for p in document.getSelectionAtIndex(page - 1, a, b - a).bounds()]
                boxes[a] = merge_lines([(r.x(), r.y(), r.width(), r.height()) for r in bounds])
            places.append(boxes.get(a, []))
        return places


class MatchModel(QAbstractListModel):
    """Every match with the text around it. Rows are only made up when they are looked at, so it
    doesn't matter how many there are."""

    ROLES = {Qt.ItemDataRole.UserRole + 1: b"page", Qt.ItemDataRole.UserRole + 2: b"line"}

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._pages: list[tuple[int, list[Span]]] = []
        self._texts: dict[int, str] = {}
        self._before: list[int] = [0]  # how many matches there are before each page
        self._colour = "#ffd23f"

    def set_found(self, found: Found | None, colour: str) -> None:
        before = [0]
        for _, spans in found.pages if found else ():
            before.append(before[-1] + len(spans))
        self.beginResetModel()
        self._pages, self._texts = (found.pages, found.texts) if found else ([], {})
        self._before, self._colour = before, colour
        self.endResetModel()

    @property
    def count(self) -> int:
        return self._before[-1]

    def place(self, row: int) -> tuple[int, int]:
        """(page, which match on it) of a row."""
        i = bisect_right(self._before, row) - 1
        return self._pages[i][0], row - self._before[i]

    def row(self, page: int, nth: int) -> int:
        i = bisect_left(self._pages, page, key=lambda p: p[0])
        if i < len(self._pages) and self._pages[i][0] == page and nth < len(self._pages[i][1]):
            return self._before[i] + nth
        return -1

    def first_from(self, page: int, start: int) -> int:
        """The first match at or after a place in the text, or -1."""
        i = bisect_left(self._pages, page, key=lambda p: p[0])
        if i < len(self._pages) and self._pages[i][0] == page:
            nth = bisect_left(self._pages[i][1], start, key=lambda s: s[0])
            return self._before[i] + nth if self._before[i] + nth < self.count else -1
        return self._before[i] if i < len(self._pages) else -1

    def span(self, row: int) -> Span:
        i = bisect_right(self._before, row) - 1
        return self._pages[i][1][row - self._before[i]]

    # ---- for the view ----
    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else self.count

    def roleNames(self) -> dict:
        return self.ROLES

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or role not in self.ROLES or index.row() >= self.count:
            return None
        page, _ = self.place(index.row())
        if self.ROLES[role] == b"page":
            return page
        text, span = around(self._texts[page], self.span(index.row()))
        return marked_html(text, [span], self._colour)


class DocumentSearch(QObject):
    changed = Signal()  # there are other matches
    currentChanged = Signal()  # another match is the current one: go there
    marksReady = Signal(int)  # it is known where the matches are on this page (0: forget them all)
    _report = Signal(object)
    _measured = Signal(int, int, object)

    def __init__(self, path: str, text_index: Path | None = None, parent: QObject | None = None):
        super().__init__(parent)
        self._path = path
        self._text_index = text_index
        self._matches = MatchModel(self)
        self._found: Found | None = None
        self._number = 0
        self._colour = ""
        self._from = (1, 0)  # the first match at or after this (page, place in its text) is the current one
        self._current = (0, 0)  # (page, which match on it); page 0: none
        self._marks: dict[int, tuple[str, list[list[list[float]]]]] = {}
        self._asked: set[int] = set()
        self._wake = threading.Condition()
        self._query: Query | None = None  # what the thread should do next ...
        self._pages_wanted: list[int] = []
        self._running: object | None = None  # the thread goes on for as long as this is its own
        self._report.connect(self._show)
        self._measured.connect(self._keep_marks)

    # ------------------------------------------------------------ for QML
    @Property(QObject, constant=True)
    def matches(self) -> MatchModel:
        return self._matches

    @Property(int, notify=changed)
    def count(self) -> int:
        return self._matches.count

    @Property(bool, notify=changed)
    def searching(self) -> bool:
        """There may be more: not every page has been looked at."""
        return self._query is not None and self._query.text.strip() != "" and (
            self._found is None or self._found.query.number != self._query.number or bool(self._found.unread))

    @Property("QVariantList", notify=changed)
    def ticks(self) -> list:
        """Where in the document (0 - 1) there are matches."""
        return self._found.ticks if self._found else []

    @Property(int, notify=currentChanged)
    def current(self) -> int:
        """The row of the current match, or -1."""
        return self._matches.row(*self._current) if self._current[0] else -1

    @Property(int, notify=currentChanged)
    def currentPage(self) -> int:
        return self._current[0]

    @Slot(int)
    def open(self, page: int) -> None:
        """The search bar opens: get the text ready, from the page that is showing."""
        self._from = (page, 0)
        if self._running is None:
            self._running = object()
            self._query = Query(self._number, "", False, page)
            threading.Thread(target=self._work, args=(self._running,), daemon=True).start()

    @Slot()
    def close(self) -> None:
        """The search bar closes: let go of the document and its text."""
        with self._wake:
            self._running = None
            self._query = None
            self._pages_wanted = []
            self._wake.notify()
        self._number += 1
        self._clear()

    @Slot()
    def dispose(self) -> None:
        self.close()
        self.deleteLater()

    @Slot(str, bool, int, str)
    def run(self, text: str, whole_word: bool, page: int, colour: str) -> None:
        """Look for ``text``. ``page``: the page the reader scrolled to since the last jump, or 0."""
        if self._running is None:
            return
        if page > 0:
            self._from = (page, 0)
        self._number += 1
        self._colour = colour
        with self._wake:
            self._query = Query(self._number, text, whole_word, self._from[0])
            self._pages_wanted = []
            self._wake.notify()
        if text.strip() == "":
            self._clear()
        else:
            self.changed.emit()  # (searching)

    @Slot(int)
    def step(self, by: int) -> None:
        """To the next (1) or previous (-1) match, around the ends."""
        if self._matches.count == 0 or self._found.query.number != self._number:
            return  # nothing, or another search was typed since: its first match comes by itself
        self.choose((self.current + by) % self._matches.count if self.current >= 0 else 0)

    @Slot(int)
    def choose(self, row: int) -> None:
        if 0 <= row < self._matches.count:
            self._current = self._matches.place(row)
            self._from = (self._current[0], self._matches.span(row)[0])
            self.currentChanged.emit()

    @Slot(int, result=str)
    def marksOn(self, page: int) -> str:
        """The matches on a page as an SVG path in points. "" when there are none, or when they aren't
        measured yet: then ``marksReady`` tells when they are."""
        if page in self._marks:
            return self._marks[page][0]
        if self._matches.row(page, 0) >= 0 and page not in self._asked:
            self._asked.add(page)
            with self._wake:
                self._pages_wanted.append(page)
                self._wake.notify()
        return ""

    @Slot(result="QVariantList")
    def currentBoxes(self) -> list:
        """Where the current match is on its page ([] while that isn't measured)."""
        page, nth = self._current
        self.marksOn(page)
        boxes = self._marks.get(page, ("", []))[1]
        return boxes[nth] if nth < len(boxes) else []

    # ------------------------------------------------------------ answers
    def _clear(self) -> None:
        self._found = None
        self._current = (0, 0)
        self._marks, self._asked = {}, set()
        self._matches.set_found(None, "")
        self.changed.emit()
        self.currentChanged.emit()
        self.marksReady.emit(0)

    def _show(self, found: Found) -> None:
        if found.query.number != self._number or found.query.text.strip() == "" or self._running is None:
            return  # something else was typed since
        another = self._found is None or self._found.query.number != self._number
        self._found = found
        self._matches.set_found(found, self._colour)
        if another:
            self._current = (0, 0)
            self._marks, self._asked = {}, set()
        moved = another
        if self._current[0] == 0 and self._matches.count:
            row = self._matches.first_from(*self._from)
            unread = found.unread[bisect_left(found.unread, self._from[0]):]  # the ones after where we are
            if row >= 0 and (not unread or self._matches.place(row)[0] < unread[0]):
                self._current = self._matches.place(row)
            elif row < 0 and not unread:  # none from here on: around to the beginning
                self._current = self._matches.place(0)
            moved = moved or self._current[0] > 0
        self.changed.emit()
        self.currentChanged.emit() if moved else None
        if another:
            self.marksReady.emit(0)

    def _keep_marks(self, number: int, page: int, places: list) -> None:
        if number == self._number and self._running is not None:
            path = "".join(f"M{x:.1f} {y:.1f}h{w:.1f}v{h:.1f}h{-w:.1f}z" for lines in places for x, y, w, h in lines)
            self._marks[page] = (path, places)
            self.marksReady.emit(page)

    # ------------------------------------------------------------ the thread
    def _work(self, me: object) -> None:
        events = QEventLoop()  # noqa: F841 (Qt's search model starts a timer, which needs one to exist)
        reader = _Reader(self._path, self._text_index)
        query: Query | None = None
        wanted: re.Pattern[str] | None = None
        pages: dict[int, list[Span]] = {}
        reported = 0.0
        try:
            while True:
                with self._wake:
                    def work() -> bool:
                        return self._running is not me or self._query is not query or self._pages_wanted or reader.unread

                    if not self._wake.wait_for(work, LET_GO_AFTER if reader.is_open else None):
                        reader.close()
                        continue
                    if self._running is not me:
                        return
                    fresh = self._query is not query
                    query = self._query
                    page = self._pages_wanted.pop() if self._pages_wanted and not fresh else 0
                if fresh:
                    reader.catch_up()
                    wanted, pages = pattern(query.text, query.whole_word), {}
                    for i, number in enumerate(sorted(reader.texts) if wanted else ()):
                        if spans := reader.find(wanted, number):
                            pages[number] = spans
                        if i % 25 == 24 and self._query is not query:
                            break  # overtaken
                elif page:
                    if wanted is not None:
                        self._measured.emit(query.number, page, reader.places(wanted, page))
                    continue
                else:
                    number = reader.read_next(query.page)
                    if wanted is not None and (spans := reader.find(wanted, number)):
                        pages[number] = spans
                    # the first match right away, the rest every now and then
                    if reader.unread and time.monotonic() - reported < REPORT_EVERY and len(pages) != 1:
                        continue
                if self._query is query and wanted is not None:
                    reported = time.monotonic()
                    found = sorted(pages.items())
                    self._report.emit(Found(query, found, reader.texts, list(reader.unread),
                                            _ticks(found, reader.texts, reader.page_count)))
        except RuntimeError:  # the app is closing: this object is gone
            pass
        finally:
            reader.close()
