"""State of the "Resource graph" page: every resource of the workspace on a board, a card per top
tag, and the links between them (see core/resource_graph.py).

The data is read here, on the main thread (one query for the links, one pass over the cards) and put
in order on a worker thread. The page shows a loading indicator only when that takes longer than
``delay_ms``. Placing it is quick, so folding a tag does that right away; the cards and rows are
models that only report what changed, so the page keeps (and glides) everything that stays.

What is folded is kept here, not on the page, which is unloaded some time after it was left. How the
tags are sorted is remembered per workspace (``load_sorts`` and ``save_sorts``).
"""
from __future__ import annotations

import threading
from dataclasses import asdict
from typing import Callable, Iterable, Mapping, Sequence

from PySide6.QtCore import Property, QObject, Qt, QTimer, Signal, Slot

from ..core import (
    Area,
    Board,
    BoardCard,
    BoardRow,
    Folding,
    GraphNode,
    GraphResource,
    GraphTag,
    ResourceCard,
    ResourceGraph,
    ResourceId,
    Tag,
    WorkspaceId,
    arrange,
    build_graph,
    lay_out,
    with_ancestors,
)
from ..core.resource_graph import CARD_W, HEADER_H, ORDERS, ROW_H, UNTAGGED
from ..storage import RepositoryError, TodoRepository
from .keyed_list_model import KeyedListModel

LOADING_DELAY_MS = 150


class CardModel(KeyedListModel[BoardCard]):
    ROLES = {"tag": "tag", "key": "key", "name": "name", "tint": "color", "count": "count", "open": "open",
             "byStatus": "by_status", "cardX": "x", "cardY": "y", "cardWidth": "width", "cardHeight": "height",
             "order": "order"}
    KEY = "key"


class RowModel(KeyedListModel[BoardRow]):
    ROLES = {"key": "key", "type": "type", "rowId": "id", "indent": "indent", "rowX": "x", "rowY": "y",
             "name": "name", "tint": "color", "count": "count", "open": "open", "kind": "kind",
             "missing": "missing", "status": "status", "others": "others", "tags": "tags", "byStatus": "by_status",
             "order": "order", "nested": "nested", "last": "last"}
    KEY = "key"

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        value = super().data(index, role)
        return list(value) if isinstance(value, tuple) else value  # (QML can't read a tuple)


class ResourceGraphModel(QObject):
    error = Signal(str)
    changed = Signal()  # there is other data (or the first)
    laidOut = Signal()  # something moved: other data, or a tag was folded
    loadingChanged = Signal()
    _computed = Signal(int, object)  # (build number, ResourceGraph | Exception), from the worker

    def __init__(
        self,
        repo: TodoRepository,
        workspace_id: Callable[[], WorkspaceId],
        cards: Callable[[], Mapping[ResourceId, ResourceCard]],
        tags: Callable[[], Sequence[Tag]],
        parent: QObject | None = None,
        delay_ms: int = LOADING_DELAY_MS,
        compute: Callable[..., ResourceGraph] = build_graph,
        load_sorts: Callable[[], str] = lambda: "",  # the tags not sorted newest first (see _read_sorts)
        save_sorts: Callable[[str], None] = lambda sorts: None,
    ):
        super().__init__(parent)
        self._repo = repo
        self._workspace_id = workspace_id
        self._resource_cards = cards
        self._tags = tags
        self._compute = compute
        self._load_sorts = load_sorts
        self._save_sorts = save_sorts
        self._sorts_of: WorkspaceId | None = None  # the workspace whose sorting is loaded
        self._graph: ResourceGraph | None = None
        self._folding = Folding()
        self._columns: list[list[int]] = []
        self._board = Board()
        self._node_of: dict[int, GraphNode] = {}
        self._area_of: dict[int, Area] = {}
        self._neighbours: dict[int, list[int]] = {}
        self._row_of: dict[str, BoardRow] = {}
        self._rows_in: dict[int, list[BoardRow]] = {}
        self._card_model = CardModel(self)
        self._row_model = RowModel(self)
        self._input = None  # what the current graph was built from
        self._build = 0  # number of the newest build; older answers are ignored
        self._computing = False
        self._loading = False
        self._delay = QTimer(self)
        self._delay.setSingleShot(True)
        self._delay.setInterval(delay_ms)
        self._delay.timeout.connect(self._show_loading)
        self._computed.connect(self._apply)

    # ---------------------------------------------------------- what there is
    @Property(bool, notify=loadingChanged)
    def loading(self) -> bool:
        """True while a build has been running for longer than the delay."""
        return self._loading

    @Property(bool, notify=changed)
    def built(self) -> bool:
        return self._graph is not None

    @Property("QVariantList", notify=changed)
    def nodes(self) -> list:
        return [_plain(n) for n in self._graph.nodes] if self._graph else []

    @Property("QVariantList", notify=changed)
    def edges(self) -> list:
        return [asdict(e) for e in self._graph.edges] if self._graph else []

    @Property("QVariantList", notify=changed)
    def areas(self) -> list:
        return [asdict(a) for a in self._graph.areas] if self._graph else []

    @Property(int, notify=changed)
    def untagged(self) -> int:
        """How many resources have no tag."""
        return self._graph.held.get(UNTAGGED, 0) if self._graph else 0

    # ---------------------------------------------------------- what is shown
    @Property(QObject, constant=True)
    def cards(self) -> CardModel:
        return self._card_model

    @Property(QObject, constant=True)
    def rows(self) -> RowModel:
        return self._row_model

    @Property("QVariantList", notify=laidOut)
    def links(self) -> list:
        return [asdict(link) for link in self._board.links]

    @Property("QVariantList", notify=laidOut)
    def bands(self) -> list:
        """The links per pair of cards, to draw instead of ``links`` when there are too many."""
        return [asdict(link) for link in self._board.bands]

    @Property("QVariantList", notify=laidOut)
    def belongs(self) -> list:
        """From flowcharts to their documents, where the one isn't listed under the other."""
        return [asdict(link) for link in self._board.belongs]

    @Property(str, notify=laidOut)
    def ports(self) -> str:
        return self._board.ports

    @Property(float, notify=laidOut)
    def boardWidth(self) -> float:
        return self._board.width

    @Property(float, notify=laidOut)
    def boardHeight(self) -> float:
        return self._board.height

    @Property(float, constant=True)
    def rowWidth(self) -> float:
        return CARD_W

    @Property(float, constant=True)
    def headerHeight(self) -> float:
        return HEADER_H

    @Property(float, constant=True)
    def rowHeight(self) -> float:
        return ROW_H

    @Slot(float, float, result="QVariantMap")
    def rowAt(self, x: float, y: float) -> dict:
        """What is at a point of the board: {type: "card" (a title), "tag", "resource" or "more", key,
        id, x, y, height ...}, or nothing."""
        for card in self._board.cards:
            if card.x <= x < card.x + card.width and card.y <= y < card.y + card.height:
                if y < card.y + HEADER_H:
                    return _title(card)
                for row in self._rows_in.get(card.tag, []):
                    if row.x <= x < row.x + CARD_W and row.y <= y < row.y + ROW_H and row.type != "path":
                        return self._row(row)
                return {}
        return {}

    @Slot(int, result="QVariantList")
    def neighbours(self, resource_id: int) -> list:
        """The resources a resource is linked with, by name."""
        return [_plain(self._node_of[i]) for i in self._neighbours.get(resource_id, [])]

    @Slot("QVariantList", result="QVariantMap")
    def boxOf(self, resource_ids: list) -> dict:
        """The part of the board that shows these resources (or the folded tags they are in)."""
        rows = [self._row_of[self._board.anchor[int(i)]] for i in resource_ids if int(i) in self._board.anchor]
        return _box([(r["x"], r["y"], r["width"], r["height"]) for r in rows])

    @Slot(int, result="QVariantMap")
    def boxOfTag(self, tag: int) -> dict:
        """The part of the board a tag takes up: its card, or its row with what is unfolded under it."""
        card = next((c for c in self._board.cards if c.tag == tag), None)
        if card:
            return _box([(card.x, card.y, card.width, card.height)])
        return _box([(r.x, r.y, CARD_W, ROW_H) for r in self._under(f"t{tag}")])

    def _under(self, key: str) -> list[BoardRow]:
        """A row and the ones unfolded under it."""
        at = self._row_of.get(key)
        if not at or at["type"] == "card":
            return []
        rows = self._rows_in[at["card"]]
        start = next(i for i, r in enumerate(rows) if r.key == key)
        end = start + 1
        while at["type"] == "tag" and end < len(rows) and (rows[end].indent > at["indent"] or rows[end].type == "path"):
            end += 1
        return rows[start:end]

    # --------------------------------------------------------------- folding
    @Slot(int)
    def toggle(self, tag: int) -> None:
        """Fold or unfold a tag."""
        if self._graph:
            self._folding.touched[tag] = not self._folding.is_open(tag)
            self._place()

    @Slot(int)
    def toggleMore(self, tag: int) -> None:
        """List all the resources of a tag, or just the first ones again."""
        if tag in self._folding.full:
            self._folding.full.discard(tag)
            if self._graph:
                self._folding.extra.difference_update(self._graph.members.get(tag, ()))
        else:
            self._folding.full.add(tag)
        self._place()

    @Slot(int)
    def cycleSort(self, tag: int) -> None:
        """Sort a tag's own resources the next way: newest first, oldest first, by name."""
        if self._graph:
            self._folding.next_order(tag)
            self._save_sorts(_write_sorts(self._folding.orders))
            self._place()

    @Slot(bool)
    def setAllOpen(self, open_: bool) -> None:
        """Unfold every tag, or fold them all, cards included; the cards are arranged anew for it."""
        if not self._graph:
            return
        self._folding = Folding(dict.fromkeys(self._graph.held, True) if open_ else {}, orders=self._folding.orders)
        self._columns = arrange(self._graph, self._folding)
        self._place()

    @Property(bool, notify=laidOut)
    def allOpen(self) -> bool:
        return self._graph is not None and all(self._folding.is_open(t) for t in self._graph.held)

    @Property(bool, notify=laidOut)
    def canFold(self) -> bool:
        """Is there anything to fold?"""
        return self._graph is not None and bool(self._graph.held)

    @Slot("QVariantList")
    def reveal(self, resource_ids: list) -> None:
        """Unfold whatever hides these resources."""
        if not self._graph:
            return
        for i in map(int, resource_ids):
            if node := self._node_of.get(i):
                self._open_down_to(node.home)
                self._folding.extra.add(i)
        self._place()

    @Slot(int)
    def revealTag(self, tag: int) -> None:
        """Unfold a tag and the ones above it."""
        if self._graph and tag in self._graph.held:
            self._open_down_to(tag)
            self._place()

    def _open_down_to(self, tag: int) -> None:
        self._folding.touched[tag] = True
        while (area := self._area_of.get(tag)) and area.parent != UNTAGGED:
            tag = area.parent
            self._folding.touched[tag] = True

    # -------------------------------------------------------------- building
    @Slot()
    def rebuild(self) -> None:
        """Build the graph again, unless nothing it is made of has changed."""
        try:
            links = self._repo.list_workspace_links(self._workspace_id())
        except RepositoryError as exc:
            self.error.emit(f"Couldn't load the links: {exc}")
            return
        if self._sorts_of != self._workspace_id():
            self._sorts_of = self._workspace_id()
            self._folding.orders = _read_sorts(self._load_sorts())
        tags = self._tags()
        names = {t.id: t.name for t in tags}
        graph_tags = tuple(GraphTag(t.id, t.name, t.parent_id, t.color) for t in tags)
        resources = []
        for c in self._resource_cards().values():
            # the tag filter also finds what is tagged with a sub-tag
            every = {names[t] for t in with_ancestors(tags, c.tag_ids) if t in names}
            resources.append(
                GraphResource(c.id, c.name, c.kind, c.missing,
                              tuple(sorted(every, key=str.casefold)), tuple(c.tag_ids), c.status,
                              c.created_at.timestamp(), c.attached_to)
            )
        signature = (tuple(resources), tuple(links), graph_tags)
        if signature == self._input:
            return
        self._input = signature
        self._build += 1
        number = self._build
        self._computing = True
        self._delay.start()
        threading.Thread(
            target=self._work, args=(number, resources, links, graph_tags), daemon=True
        ).start()

    def _work(self, number: int, resources: list, links: list, tags: tuple) -> None:
        try:
            result: object = self._compute(resources, links, tags)
        except Exception as exc:  # shown to the user; the worker must not die silently
            result = exc
        self._computed.emit(number, result)

    def _apply(self, number: int, result: object) -> None:
        if number != self._build:
            return  # a newer build is on its way
        self._computing = False
        self._delay.stop()
        self._set_loading(False)
        if isinstance(result, Exception):
            self._input = None
            self.error.emit(f"Couldn't build the graph: {result}")
            return
        graph: ResourceGraph = result  # type: ignore[assignment]
        self._graph = graph
        self._node_of = {n.id: n for n in graph.nodes}
        self._area_of = {a.tag: a for a in graph.areas}
        self._neighbours = {}
        for e in graph.edges:
            self._neighbours.setdefault(e.a, []).append(e.b)
            self._neighbours.setdefault(e.b, []).append(e.a)
        for others in self._neighbours.values():
            others.sort(key=lambda i: (self._node_of[i].name.casefold(), i))
        if sorted(graph.tops) != sorted(t for column in self._columns for t in column):
            self._columns = arrange(graph, self._folding)  # (the same cards stay where they are)
        self._place()
        self.changed.emit()

    def _place(self) -> None:
        if not self._graph:
            return
        self._board = board = lay_out(self._graph, self._folding, self._columns)
        self._rows_in = {}
        self._row_of = {c.key: _title(c) for c in board.cards}
        for row in board.rows:
            self._rows_in.setdefault(row.card, []).append(row)
            self._row_of[row.key] = self._row(row)
        self._card_model.set_rows(board.cards)
        self._row_model.set_rows(board.rows)
        self.laidOut.emit()

    @staticmethod
    def _row(row: BoardRow) -> dict:
        return _plain(row) | {"width": CARD_W, "height": ROW_H}

    def _show_loading(self) -> None:
        if self._computing:
            self._set_loading(True)

    def _set_loading(self, loading: bool) -> None:
        if loading != self._loading:
            self._loading = loading
            self.loadingChanged.emit()


def _write_sorts(orders: Mapping[int, str]) -> str:
    """{3: "name", 8: "oldest"} as "3,8:oldest" (a tag by itself: by name, once the only other order)."""
    return ",".join(str(t) if order == "name" else f"{t}:{order}" for t, order in sorted(orders.items()))


def _read_sorts(text: str) -> dict[int, str]:
    orders = {}
    for part in text.split(","):
        tag, _, order = part.partition(":")
        if tag.removeprefix("-").isdecimal() and (order or "name") in ORDERS:
            orders[int(tag)] = order or "name"
    return orders


def _plain(item: object) -> dict:
    """A dataclass as something QML can read (lists instead of tuples)."""
    return {k: list(v) if isinstance(v, tuple) else v for k, v in asdict(item).items()}  # type: ignore[call-overload]


def _title(card: BoardCard) -> dict:
    return _plain(card) | {"type": "card", "id": card.tag, "card": card.tag, "height": HEADER_H}


def _box(parts: Iterable[tuple[float, float, float, float]]) -> dict:
    """Around (x, y, width, height) boxes: {x, y, width, height}, or nothing."""
    parts = list(parts)
    if not parts:
        return {}
    left, top = min(p[0] for p in parts), min(p[1] for p in parts)
    return {"x": left, "y": top, "width": max(p[0] + p[2] for p in parts) - left,
            "height": max(p[1] + p[3] for p in parts) - top}
