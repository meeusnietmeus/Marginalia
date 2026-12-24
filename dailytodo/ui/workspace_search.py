"""State of the search overlay: what was typed, what was found, and going there.

Nothing here makes the window wait. A thread of its own reads the database (over a connection of its
own), keeps the index (``core/search_index.py``) and answers; while it is busy only the newest
question is kept. The text inside documents is read by a helper process (``text_worker.py``) and
looked up by the same thread (``storage/text_index.py``).
"""
from __future__ import annotations

import sqlite3
import threading
import time
from dataclasses import dataclass, replace
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable, Mapping, Sequence

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from ..core import ResourceCard, ResourceId, SearchRows, Tag, time_ago, to_edit_text
from ..core.search_index import FEW, FILTERS, MEDIA, Entry, Hit, Results, SearchIndex, build_entries, count, pick, place_label
from ..core.text_match import Query, marked_html, parse_query, snippet
from ..storage.text_index import PageHits, TextIndex
from ..text_worker import TextIndexer
from .keyed_list_model import KeyedListModel

PAGE = 60  # results at a time; more are added when the end of the list comes near
RECENT = 8  # resources offered before anything is typed
START_DELAY_MS = 4000  # reading documents waits until the app has settled
MARKS = 12  # matches lit up on a page that was opened


@dataclass(frozen=True, slots=True)
class ResultRow:
    key: str
    kind: str
    text: str  # styled: the matches are coloured
    resource: str  # the name of its resource ("" for a tag or todo)
    resource_kind: str
    missing: bool
    place: str
    about: str
    color: str
    status: str
    more: int


class ResultModel(KeyedListModel[ResultRow]):
    ROLES = {"key": "key", "kind": "kind", "body": "text", "resource": "resource", "resourceKind": "resource_kind",
             "missing": "missing", "place": "place", "about": "about", "tint": "color", "status": "status",
             "more": "more"}
    KEY = "key"


@dataclass(frozen=True, slots=True)
class Snapshot:
    """The workspace as it was when the overlay opened. The parts are never changed, only replaced."""

    rows: Callable[[], SearchRows]  # called on the search thread
    cards: Mapping[ResourceId, ResourceCard]
    tags: Sequence[Tag]
    names: Callable[[str, int], str | None]
    documents: Mapping[ResourceId, str]  # the files whose text can be searched


@dataclass(frozen=True, slots=True)
class Request:
    number: int
    text: str
    filter: str
    media: str
    whole_word: bool
    limit: int
    colour: str


@dataclass(frozen=True, slots=True)
class Answer:
    request: Request
    rows: list[ResultRow]
    entries: dict[str, Entry]
    counts: dict[str, int]
    near: bool
    typed: bool  # there was something to search for
    stands_for: dict[str, set[str]]
    literals: tuple[str, ...]


class Searcher:
    """The work itself, without Qt or threads. Use it on one thread."""

    def __init__(self, text_index: Path | None = None, now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self.index = SearchIndex()
        self._text_path = text_index
        self._text: TextIndex | None = None
        self._now = now
        self._cards: Mapping[ResourceId, ResourceCard] = {}
        self._documents: dict[str, ResourceId] = {}

    def refresh(self, snapshot: Snapshot, breathe: Callable[[], None] = lambda: None) -> None:
        self._cards = snapshot.cards
        self._documents = {path: rid for rid, path in snapshot.documents.items()}
        plain = lambda body: to_edit_text(body, snapshot.names) if "{" in body else body  # noqa: E731
        self.index.set_context(snapshot.cards, snapshot.tags)
        self.index.update(build_entries(snapshot.rows(), snapshot.cards, snapshot.tags, plain), breathe)

    def _pages(self, query: Query, media: str, whole_word: bool, near: bool = False) -> PageHits:
        if self._text_path is None:
            return PageHits()
        paths = [p for p, rid in self._documents.items()
                 if rid in self._cards and (not media or self._cards[rid].kind in MEDIA[media])]
        try:
            if self._text is None:
                self._text = TextIndex(self._text_path)
            return self._text.search(query, paths, whole_word, near)
        except (sqlite3.Error, OSError):  # e.g. busy: the rest can still be found
            return PageHits()

    def find(self, query: Query, media: str = "", whole_word: bool = False) -> Results:
        """Everything that matches, the best first."""
        pages = self._pages(query, media, whole_word)
        results = self.index.search(query, media, whole_word, already=pages.total)
        hits = results.hits + self._page_hits(pages, 0.42)
        stands_for = {w: set(s) | set(pages.stands_for.get(w, ())) for w, s in results.stands_for.items()}
        near = results.near
        total = pages.total
        if len(hits) < FEW and not whole_word and self._documents:
            loose = self._pages(query, media, False, near=True)
            known = {h.entry.key for h in hits}
            extra = [h for h in self._page_hits(loose, 0.42 - 1) if h.entry.key not in known]
            if extra:
                near, total = True, loose.total
                hits += extra
                stands_for = {w: s | set(loose.stands_for.get(w, ())) for w, s in stands_for.items()}
        hits.sort(key=lambda h: -h.score)
        counts = count(hits)
        beyond = max(0, total - counts["documents"])  # the commonest words: not all pages were looked at
        counts["documents"] += beyond
        counts["all"] += beyond
        return Results(hits, counts, stands_for, near)

    def _page_hits(self, pages: PageHits, score: float) -> list[Hit]:
        return [
            Hit(Entry(f"text:{self._documents[h.path]}:{h.page}", "text", self._documents[h.path], h.text,
                      self._documents[h.path], h.page, anchor=h.anchor),
                score + (0.15 if h.together else 0) - i * 0.0004)
            for i, h in enumerate(pages.hits)
        ]

    def answer(self, request: Request) -> Answer:
        query = parse_query(request.text)
        if query.empty:
            hits = []
            if request.filter == "all":  # what was open last
                hits = [h for h in self.index.newest("library", request.media).hits
                        if h.entry.kind == "resource" and not self._missing(h.entry)][:RECENT]
            elif request.filter != "documents":
                hits = self.index.newest(request.filter, request.media).hits
            results = Results(hits)
        else:
            results = self.find(query, request.media, request.whole_word)
            hits = pick(results.hits, request.filter)
        shown = hits[:request.limit]
        return Answer(
            request, [self._row(h.entry, results, query, request.colour) for h in shown],
            {h.entry.key: h.entry for h in shown}, results.counts, results.near, not query.empty,
            results.stands_for, query.literals)

    def _missing(self, entry: Entry) -> bool:
        card = self._cards.get(entry.resource_id)
        return card is not None and card.missing

    def _row(self, entry: Entry, results: Results, query: Query, colour: str) -> ResultRow:
        card = self._cards.get(entry.resource_id)
        text, spans = snippet(entry.text, results.stands_for, query.literals)
        place = place_label(entry, card)
        if entry.kind == "resource" and card is not None:
            place = time_ago(card.last_used_at, self._now())
        elif entry.kind == "todo":
            place = "Backlog"
            if entry.when:
                day = date.fromisoformat(entry.when)
                place = f"{day:%a} {day.day} {day:%b}" + ("" if day.year == self._now().year else f" {day.year}")
        return ResultRow(
            entry.key, entry.kind, marked_html(text, spans, colour), card.name if card else "",
            card.kind if card else "", self._missing(entry), place, " ".join(entry.about.split())[:200],
            entry.color, entry.status, entry.more)


class Breather:
    """Call it often: every few milliseconds of work it sleeps for a moment, so that the window's
    thread gets the interpreter."""

    def __init__(self) -> None:
        self._since = time.perf_counter()

    def __call__(self) -> None:
        if time.perf_counter() - self._since > 0.006:
            time.sleep(0.001)
            self._since = time.perf_counter()


def locate(path: str, page: int, stands_for: Mapping[str, set[str]], literals: Sequence[str]) -> list[list[float]]:
    """Where the matches stand on a page of a PDF: [x, y, width, height] in points, one per line."""
    from PySide6.QtPdf import QPdfDocument

    from ..core.text_match import spans_in

    document = QPdfDocument()
    if document.load(path) != QPdfDocument.Error.None_ or not 1 <= page <= document.pageCount():
        return []
    spans = spans_in(document.getAllText(page - 1).text(), stands_for, literals)
    rects: list[list[float]] = []
    for start, end in spans[:MARKS]:
        line: list[float] | None = None
        for polygon in document.getSelectionAtIndex(page - 1, start, end - start).bounds():
            box = polygon.boundingRect()
            if line is not None and abs(box.center().y() - line[1] - line[3] / 2) < max(line[3], box.height()) * 0.7:
                right, bottom = max(line[0] + line[2], box.right()), max(line[1] + line[3], box.bottom())
                line[0], line[1] = min(line[0], box.x()), min(line[1], box.y())
                line[2], line[3] = right - line[0], bottom - line[1]
            else:
                line = [box.x(), box.y(), box.width(), box.height()]
                rects.append(line)
    return rects


class WorkspaceSearch(QObject):
    error = Signal(str)
    answered = Signal()  # there are other results
    indexingChanged = Signal()
    openedChanged = Signal()
    # Going to a result. (resource id, {page, noteId, highlightId, nodeId, isGlobal, isQuestion}): the
    # tab about to open should show this; sent before the tab is asked for.
    placeChosen = Signal(int, "QVariantMap")
    todoChosen = Signal(int)
    located = Signal(int, int, "QVariantList")  # (resource id, page, rects): the matches on that page
    _answer = Signal(object)
    _progress = Signal(int, int)

    def __init__(self, snapshot: Callable[[], Snapshot], open_resource: Callable[[ResourceId, int], None],
                 show_tag: Callable[[int], None], text_index: Path | None = None, parent: QObject | None = None):
        super().__init__(parent)
        self._snapshot = snapshot
        self._open_resource = open_resource
        self._show_tag = show_tag
        self._model = ResultModel(self)
        self._latest: Answer | None = None
        self._request: Request | None = None
        self._number = 0
        self._searcher = Searcher(text_index)
        self._documents: dict[ResourceId, str] = {}
        self._reading = (0, 0)
        self._indexer = TextIndexer(text_index, self._progress.emit) if text_index is not None else None
        self._wake = threading.Condition()
        self._jobs: dict[str, object] = {}
        self._thread: threading.Thread | None = None
        self._answer.connect(self._show)
        self._progress.connect(self._on_progress)
        self._sync = QTimer(self)
        self._sync.setSingleShot(True)
        self._sync.setInterval(START_DELAY_MS)
        self._sync.timeout.connect(self._get_ready)

    # ------------------------------------------------------------ for QML
    @Property(QObject, constant=True)
    def results(self) -> ResultModel:
        return self._model

    @Property("QVariantMap", notify=answered)
    def counts(self) -> dict:
        """Per filter how many matches there are ({} while nothing is typed)."""
        return self._latest.counts if self._latest else {}

    @Property(bool, notify=answered)
    def near(self) -> bool:
        """Some results are only near misses."""
        return bool(self._latest and self._latest.near)

    @Property(str, notify=answered)
    def answeredText(self) -> str:
        """What the results are for (what was typed may be a moment ahead of it)."""
        return self._latest.request.text if self._latest else ""

    @Property(bool, notify=answered)
    def ready(self) -> bool:
        return self._latest is not None

    @Property(int, notify=indexingChanged)
    def documentsLeft(self) -> int:
        """How many documents are still being read."""
        return self._reading[1] - self._reading[0]

    @Slot()
    def opened(self) -> None:
        """The overlay opens: catch up with whatever changed."""
        snapshot = self._snapshot()
        self._latest = None
        self._request = None
        self._model.set_rows([])
        self.answered.emit()
        self._put("refresh", snapshot)
        self._read_documents(snapshot)

    @Slot(str, str, str, bool, str)
    def run(self, text: str, name: str, media: str, whole_word: bool, colour: str) -> None:
        """Search. The answer comes with ``answered``; a newer call overtakes an older one."""
        self._ask(Request(0, text, name if name in FILTERS else "all", media if media in MEDIA else "",
                          whole_word, PAGE, colour))

    @Slot()
    def loadMore(self) -> None:
        if self._request and self._latest and len(self._latest.rows) >= self._request.limit \
                and self._latest.request == self._request:
            self._ask(replace(self._request, limit=self._request.limit + 2 * PAGE))

    @Slot(str, result=bool)
    def choose(self, key: str) -> bool:
        """Go to a result: the exact place of it. False when it isn't there any more."""
        entry = self._latest.entries.get(key) if self._latest else None
        if entry is None:
            return False
        if entry.kind == "tag":
            self._show_tag(entry.id)
        elif entry.kind == "todo":
            self.todoChosen.emit(entry.id)
        else:
            place = {"page": entry.page, "nodeId": entry.anchor}
            if entry.kind in ("note", "question", "answer"):
                place |= {"noteId": entry.id, "highlightId": entry.highlight, "isGlobal": entry.page == 0,
                          "isQuestion": entry.kind != "note"}
            elif entry.kind in ("highlight", "annotated"):
                place["highlightId"] = entry.id
            if entry.kind != "resource":
                self.placeChosen.emit(entry.resource_id, place)
            self._open_resource(entry.resource_id, 0 if entry.anchor else entry.page)
            path = self._documents.get(entry.resource_id)
            if entry.kind == "text" and not entry.anchor and path:
                self._put("locate", (entry.resource_id, path, entry.page, self._latest.stands_for, self._latest.literals))
        return True

    # ------------------------------------------------------------ for the app
    def documents_changed(self) -> None:
        """Resources came or went, or it is another workspace: get ready for the next search, in a while."""
        self._sync.start()

    def forget(self, resource_id: ResourceId) -> None:
        path = self._documents.pop(resource_id, None)
        if self._indexer is not None and path and path not in self._documents.values():
            self._indexer.forget([path])

    def stop(self) -> None:
        self._sync.stop()
        if self._indexer is not None:
            self._indexer.stop()

    # ------------------------------------------------------------ inside
    def _get_ready(self) -> None:
        """With most of the work done beforehand, the overlay has its results at once."""
        snapshot = self._snapshot()
        self._put("refresh", snapshot)
        self._read_documents(snapshot)

    def _read_documents(self, snapshot: Snapshot) -> None:
        if self._indexer is not None:
            documents = snapshot.documents
            self._documents.update(documents)
            self._indexer.sync(documents.values())

    def _on_progress(self, done: int, total: int) -> None:
        self._reading = (done, total)
        self.indexingChanged.emit()
        if done == total and self._request is not None:  # more can be found now
            self._ask(self._request)

    def _ask(self, request: Request) -> None:
        self._number += 1
        self._request = replace(request, number=self._number)
        self._put("search", self._request)

    def _put(self, name: str, job: object) -> None:
        with self._wake:
            self._jobs[name] = job  # one of each: the newest
            self._wake.notify()
            if self._thread is None:
                self._thread = threading.Thread(target=self._work, daemon=True)
                self._thread.start()

    def _work(self) -> None:
        while True:
            with self._wake:
                self._wake.wait_for(lambda: self._jobs)
                name = next(n for n in ("refresh", "search", "locate") if n in self._jobs)
                job = self._jobs.pop(name)
            try:
                if name == "refresh":
                    self._searcher.refresh(job, Breather())
                elif name == "search":
                    self._answer.emit(self._searcher.answer(job))
                else:
                    resource_id, path, page, stands_for, literals = job
                    self.located.emit(resource_id, page, locate(path, page, stands_for, literals))
            except RuntimeError:  # the app is closing: this object is gone
                return
            except Exception as exc:  # noqa: BLE001 (this thread has to go on)
                try:
                    self.error.emit(f"Couldn't search: {exc}")
                except RuntimeError:
                    return

    def _show(self, answer: Answer) -> None:
        if self._request is None or answer.request.number != self._request.number:
            return  # something else was typed since
        self._latest = answer
        self._model.set_rows(answer.rows)
        self.answered.emit()
