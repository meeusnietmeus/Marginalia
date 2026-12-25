"""The resource graph of a workspace: every resource, the tags it belongs to, and the links between
resources, laid out as a board. No Qt and no storage in here, so it is plain unit-testable logic.

* Every top tag is a card. A card is an outline: its sub-tags, each with its own sub-tags and
  resources indented under it, then the resources with just that tag. A card that gets longer than
  about FLOW rows continues in another column beside the first, like a newspaper, so no card is ever
  a long thin strip; the new column starts with the path of the tag it continues.
  Resources without a tag share an "Untagged" card.
* A resource is listed once, under the most specific tag it has (a sub-tag before the tag above it;
  between equals, the first by name).
* Tags fold. A folded tag stands for everything in it, links included: a link ends at the row that is
  shown for its resource, and links between the same two rows become one, with a count. So the
  picture stays calm however much is in it, and unfolding a tag shows which resources they are.
* With more than BUSY such lines, the board only draws one band per pair of cards until something is
  pointed at; its own lines are always there to be lit.
* The resources of a tag are sorted by when they were added, the newest or the oldest first, or by name:
  a choice per tag (``Folding.orders``). A long list is cut after LIST_CAP rows ("12 more"), so a card never gets
  endless.
* A flowchart that belongs to a document is listed right under it when they have the same home, and
  stays with it whatever the order. When they don't, a line of another kind (``Board.belongs``) joins
  them as long as one of the two is shown itself.
* Cards stand in columns with room between them, where the links run. Cards that link to each other
  a lot are put next to each other. Folding moves what is below it in its own column, and what is on
  its right when the card gets another column; never what comes before it.

Two steps: ``build_graph`` collects what there is (once per change of the data), ``lay_out`` places
what is shown (at every fold; it takes a few milliseconds).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import permutations
from typing import Iterable, Mapping, Sequence

PATH_SEP = " › "  # "Maths › Linear algebra"
UNTAGGED = -1  # the "tag" of the resources without one

CARD_W = 360.0
GUTTER = 130.0  # between two columns: the links run here
INNER_GAP = 34.0  # between the columns inside a long card
CARD_GAP = 34.0  # between two cards in a column
HEADER_H = 48.0  # a card's title
ROW_H = 32.0  # a sub-tag or a resource
CARD_FOOT = 10.0  # room under the last row
FLOW = 22  # rows in a column of a card, more or less
LIST_CAP = 8  # resources listed directly under one tag before "... more"
BUSY = 36  # more lines than this between rows: draw them per pair of cards
ORDERS = ("added", "oldest", "name")  # newest first, oldest first, A to Z: how a tag can be sorted
ASPECT = 1.6  # the board is made about this much wider than high


@dataclass(frozen=True, slots=True)
class GraphTag:
    id: int
    name: str
    parent: int | None = None
    color: int | None = None  # a top-level tag's own colour; None: by position


@dataclass(frozen=True, slots=True)
class GraphResource:
    """What the graph needs to know about a resource."""

    id: int
    name: str
    kind: str
    missing: bool = False
    tags: tuple[str, ...] = ()  # tag names, with the ones above them (for the tag filter)
    own: tuple[int, ...] = ()  # the ids of the tags it was given itself
    status: str = "unopened"  # how far along it is (see resources.STATUSES)
    added: float = 0.0  # when, as a timestamp
    attached: int | None = None  # a flowchart: the document it belongs to


@dataclass(frozen=True, slots=True)
class GraphNode:
    id: int
    name: str
    kind: str
    missing: bool
    tags: tuple[str, ...]
    home: int  # the tag it is listed under (UNTAGGED: none)
    path: str  # ... with the ones above it: "Maths › Linear algebra"
    color: int  # its tag family's colour (index), -1 for none
    degree: int  # how many resources it is linked with
    status: str = "unopened"
    others: tuple[int, ...] = ()  # the colours of the other tag families it is in
    attached: int = -1  # a flowchart: the document it belongs to


@dataclass(frozen=True, slots=True)
class GraphEdge:
    a: int  # the smaller id
    b: int
    a_to_b: bool  # a mentions b
    b_to_a: bool  # b mentions a


@dataclass(frozen=True, slots=True)
class Area:
    """A tag, for the tag list (every tag, in tree order: a tag, then its sub-tags)."""

    tag: int
    name: str
    path: str  # "Maths › Linear algebra"
    depth: int
    color: int
    count: int  # resources with this tag or one below it
    parent: int  # the tag above it; UNTAGGED for a top tag
    has_children: bool


@dataclass(frozen=True, slots=True)
class ResourceGraph:
    nodes: tuple[GraphNode, ...] = ()
    edges: tuple[GraphEdge, ...] = ()
    areas: tuple[Area, ...] = ()
    tops: tuple[int, ...] = ()  # the tags that get a card (they hold something), UNTAGGED last
    children: Mapping[int, tuple[int, ...]] = field(default_factory=dict)  # sub-tags that hold something
    members: Mapping[int, tuple[int, ...]] = field(default_factory=dict)  # resources listed under a tag, newest first
    named: Mapping[int, tuple[int, ...]] = field(default_factory=dict)  # ... the same, by name
    nested: Mapping[int, int] = field(default_factory=dict)  # flowchart -> the document it is listed under
    held: Mapping[int, int] = field(default_factory=dict)  # resources listed in a tag or below it
    statuses: Mapping[int, Mapping[str, int]] = field(default_factory=dict)  # ... per status


# ------------------------------------------------------------------ building
def merge_links(ids: Iterable[int], links: Iterable[tuple[int, int]]) -> tuple[GraphEdge, ...]:
    """The links as edges. ``links`` are (source, target) pairs; a pair and its reverse become one
    edge. Links to something that is not in ``ids`` (another workspace) are dropped."""
    known = set(ids)
    merged: dict[tuple[int, int], list[bool]] = {}
    for source, target in links:
        if source == target or source not in known or target not in known:
            continue
        key = (source, target) if source < target else (target, source)
        directions = merged.setdefault(key, [False, False])
        directions[0 if source < target else 1] = True
    return tuple(GraphEdge(a, b, *merged[a, b]) for a, b in sorted(merged))


def _tag_tree(tags: Sequence[GraphTag]) -> tuple[list[GraphTag], dict[int, int], dict[int, int]]:
    """The tags as a tree: every tag in tree order (a tag, then its sub-tags, by name), each one's
    depth, and the tag above each (UNTAGGED for a top tag). A tag whose parent is unknown is a top
    tag; a loop in damaged data is cut where it closes."""
    by_id = {t.id: t for t in tags}
    children: dict[int, list[GraphTag]] = {}
    roots: list[GraphTag] = []

    def key(t: GraphTag) -> tuple[str, int]:
        return (t.name.casefold(), t.id)

    for t in sorted(tags, key=key):
        if t.parent is None or t.parent not in by_id or t.parent == t.id:
            roots.append(t)
        else:
            children.setdefault(t.parent, []).append(t)
    depth: dict[int, int] = {}
    above: dict[int, int] = {}
    order: list[GraphTag] = []

    def walk(t: GraphTag, d: int, parent: int) -> None:
        if t.id in depth:
            return
        depth[t.id] = d
        above[t.id] = parent
        order.append(t)
        for child in children.get(t.id, []):
            walk(child, d + 1, t.id)

    for root in roots:
        walk(root, 0, UNTAGGED)
    for t in sorted(tags, key=key):  # only in a loop: never reached from a top tag
        walk(t, 0, UNTAGGED)
    return order, depth, above


def build_graph(
    resources: Sequence[GraphResource],
    links: Iterable[tuple[int, int]],
    tags: Sequence[GraphTag] = (),
) -> ResourceGraph:
    """Everything there is to show: who is listed under which tag, and what links to what."""
    by_id = {r.id: r for r in resources}
    edges = merge_links(by_id, links)
    degree = dict.fromkeys(by_id, 0)
    for edge in edges:
        degree[edge.a] += 1
        degree[edge.b] += 1

    order, depth, above = _tag_tree(tags)
    tag_by_id = {t.id: t for t in order}
    top_of: dict[int, int] = {}
    path: dict[int, str] = {}
    for t in order:  # tree order: a parent is always seen before its children
        parent = above[t.id]
        top_of[t.id] = t.id if parent == UNTAGGED else top_of[parent]
        path[t.id] = t.name if parent == UNTAGGED else path[parent] + PATH_SEP + t.name
    top_tags = [t.id for t in order if depth[t.id] == 0]
    own_color = {  # a family shares its top tag's colour: the one it was given, else its position
        t: i if tag_by_id[t].color is None else tag_by_id[t].color for i, t in enumerate(top_tags)
    }
    color_of = {t.id: own_color[top_of[t.id]] for t in order}

    def lineage(tag: int) -> list[int]:
        out = []
        while tag != UNTAGGED:
            out.append(tag)
            tag = above[tag]
        return out

    nodes: list[GraphNode] = []
    listed: dict[int, list[GraphNode]] = {}
    tagged: dict[int, int] = {}
    held: dict[int, int] = {}
    statuses: dict[int, dict[str, int]] = {}
    for r in sorted(resources, key=lambda r: r.id):
        mine = [t for t in r.own if t in tag_by_id]
        home = min(mine, key=lambda t: (-depth[t], tag_by_id[t].name.casefold(), t)) if mine else UNTAGGED
        families = sorted({top_of[t] for t in mine} - {top_of.get(home, UNTAGGED)}, key=top_tags.index)
        node = GraphNode(
            r.id, r.name, r.kind, r.missing, tuple(sorted(r.tags, key=str.casefold)), home,
            path.get(home, "Untagged"), color_of.get(home, -1), degree[r.id], r.status,
            tuple(own_color[t] for t in families),
            r.attached if r.attached in by_id and r.attached != r.id else -1,
        )
        nodes.append(node)
        listed.setdefault(home, []).append(node)
        # the tag list counts every resource that has a tag (or one below it), wherever it is listed
        for t in {t for own in mine for t in lineage(own)}:
            tagged[t] = tagged.get(t, 0) + 1
        for t in lineage(home) or [UNTAGGED]:
            held[t] = held.get(t, 0) + 1
            per = statuses.setdefault(t, {})
            per[r.status] = per.get(r.status, 0) + 1

    home_of = {n.id: n.home for n in nodes}
    parent_of = {n.id: n.attached for n in nodes if n.attached >= 0}
    nested = {i: doc for i, doc in parent_of.items() if home_of[i] == home_of[doc] and doc not in parent_of}

    children: dict[int, list[int]] = {}
    parents = set()
    for t in order:
        if above[t.id] != UNTAGGED:
            parents.add(above[t.id])
            if t.id in held:
                children.setdefault(above[t.id], []).append(t.id)
    tops = [t for t in top_tags if t in held] + ([UNTAGGED] if UNTAGGED in held else [])
    return ResourceGraph(
        tuple(nodes),
        edges,
        tuple(Area(t.id, t.name, path[t.id], depth[t.id], color_of[t.id], tagged.get(t.id, 0),
                   above[t.id], t.id in parents) for t in order),
        tuple(tops),
        {t: tuple(kids) for t, kids in children.items()},
        {t: tuple(sorted((n.id for n in ns), key=lambda i: (by_id[i].added, i), reverse=True))
         for t, ns in listed.items()},
        {t: tuple(n.id for n in sorted(ns, key=lambda n: (n.name.casefold(), n.id))) for t, ns in listed.items()},
        nested,
        held,
        statuses,
    )


# ------------------------------------------------------------- what is shown
@dataclass
class Folding:
    """What the user unfolded, and how tags are sorted. Everything starts folded: just the titles
    of the cards."""

    touched: dict[int, bool] = field(default_factory=dict)  # tag -> open
    full: set[int] = field(default_factory=set)  # tags whose resources are all listed, past the cap
    extra: set[int] = field(default_factory=set)  # resources listed although they are past the cap
    orders: dict[int, str] = field(default_factory=dict)  # tag -> one of ORDERS, when not the first

    def is_open(self, tag: int) -> bool:
        return self.touched.get(tag, False)

    def order_of(self, tag: int) -> str:
        return self.orders.get(tag, ORDERS[0])

    def next_order(self, tag: int) -> None:
        order = ORDERS[(ORDERS.index(self.order_of(tag)) + 1) % len(ORDERS)]
        self.orders.pop(tag, None)
        if order != ORDERS[0]:
            self.orders[tag] = order


@dataclass(frozen=True, slots=True)
class BoardCard:
    tag: int
    key: str  # what a link to its title ends at
    name: str
    color: int
    count: int
    open: bool
    by_status: Mapping[str, int]
    x: float
    y: float
    width: float
    height: float
    order: str = ""  # how its own resources are sorted: one of ORDERS ("": nothing to sort)


@dataclass(frozen=True, slots=True)
class BoardRow:
    key: str  # "t<tag>", "r<resource>", "m<tag>" (the resources past the cap), "p<card>.<column>"
    type: str  # "tag", "resource", "more" or "path" (the tag a new column of the card goes on with)
    id: int
    card: int
    indent: int
    x: float
    y: float  # its top
    name: str
    color: int
    count: int  # a tag: resources in it; a resource: links; "more": how many are left out
    open: bool = False
    kind: str = ""
    missing: bool = False
    status: str = ""
    others: tuple[int, ...] = ()
    tags: tuple[str, ...] = ()
    by_status: Mapping[str, int] = field(default_factory=dict)
    order: str = ""  # a tag: as on a card
    nested: bool = False  # a flowchart, right under the document it belongs to
    last: bool = False  # ... the last one there


@dataclass(frozen=True, slots=True)
class BoardLink:
    a: str  # the keys of the two rows (or card titles) it joins
    b: str
    count: int  # how many links between resources it stands for
    line: str  # as SVG paths, in board units
    heads: str


@dataclass(frozen=True, slots=True)
class Board:
    cards: tuple[BoardCard, ...] = ()
    rows: tuple[BoardRow, ...] = ()
    links: tuple[BoardLink, ...] = ()
    bands: tuple[BoardLink, ...] = ()  # the links per pair of cards, when there are too many lines
    belongs: tuple[BoardLink, ...] = ()  # from a flowchart to its document, when it isn't listed under it
    ports: str = ""  # a dot where links leave a card (an SVG path)
    anchor: Mapping[int, str] = field(default_factory=dict)  # resource -> the row that stands for it
    width: float = 0.0
    height: float = 0.0


def _outline(graph: ResourceGraph, folding: Folding, top: int) -> list[tuple[str, int, int]]:
    """The rows of a card, as (type, id, indent); a "chart" is a flowchart under its document."""
    rows: list[tuple[str, int, int]] = []
    extra = {graph.nested.get(i, i) for i in folding.extra}

    def walk(tag: int, indent: int) -> None:
        for child in graph.children.get(tag, ()):
            rows.append(("tag", child, indent))
            if folding.is_open(child):
                walk(child, indent + 1)
        members, charts = [], {}
        order = folding.order_of(tag)
        everything = (graph.named if order == "name" else graph.members).get(tag, ())
        for m in reversed(everything) if order == "oldest" else everything:
            if m in graph.nested:
                charts.setdefault(graph.nested[m], []).append(m)
            else:
                members.append(m)
        shown = members
        if tag not in folding.full and len(members) > LIST_CAP + 1:  # never "1 more"
            shown = [m for i, m in enumerate(members) if i < LIST_CAP or m in extra]
        for m in shown:
            rows.append(("resource", m, indent))
            rows.extend(("chart", c, indent + 1) for c in charts.get(m, ()))
        if len(members) > LIST_CAP + 1 and (len(shown) < len(members) or tag in folding.full):
            rows.append(("more", tag, indent))

    if folding.is_open(top):
        walk(top, 0)
    return rows


def _flow(outline: list[tuple[str, int, int]]) -> list[list[tuple[str, int, int]]]:
    """The rows of a card in columns of about FLOW. A column preferably ends where a tag does, the
    higher up the better. It only depends on the rows before it (and just after), so folding
    something never moves what is above it."""
    columns = []
    start = 0
    above: list[int] = []  # the tags the row at `start` is in
    while len(outline) - start > FLOW + 4:
        cuts = range(start + FLOW - 6, start + FLOW + 1)
        cut = min(cuts, key=lambda i: (("tag", "resource", "more", "chart").index(outline[i][0]),
                                       outline[i][2] if outline[i][0] == "tag" else 0, -i))
        columns.append((above, outline[start:cut]))
        above = list(above)
        for kind, id_, indent in outline[start:cut]:
            del above[indent:]
            if kind == "tag":
                above.append(id_)
        above = above[: outline[cut][2]]
        start = cut
    columns.append((above, outline[start:]))
    return [([("path", tags[-1], len(tags) - 1)] if tags else []) + rows for tags, rows in columns]


def _card_size(columns: list[list[tuple[str, int, int]]]) -> tuple[float, float]:
    rows = max(map(len, columns))
    return (len(columns) * (CARD_W + INNER_GAP) - INNER_GAP,
            HEADER_H + (rows * ROW_H + CARD_FOOT if rows else 0.0))


def arrange(graph: ResourceGraph, folding: Folding) -> list[list[int]]:
    """Which card goes in which column, top to bottom. Cards that link a lot follow each other, the
    number of columns makes the board fill a wide window best, and columns that link a lot are
    neighbours. The cards count as unfolded for this, so there is room for them when they are."""
    folding = Folding({**folding.touched, **dict.fromkeys(graph.tops, True)}, folding.full, folding.extra)
    if not graph.tops:
        return []
    top_of: dict[int, int] = {}
    for top in graph.tops:
        stack = [top]
        while stack:
            tag = stack.pop()
            stack.extend(graph.children.get(tag, ()))
            for member in graph.members.get(tag, ()):
                top_of[member] = top
    between: dict[tuple[int, int], int] = {}
    for e in graph.edges:
        a, b = top_of[e.a], top_of[e.b]
        if a != b:
            between[a, b] = between[b, a] = between.get((a, b), 0) + 1

    size_of = {t: _card_size(_flow(_outline(graph, folding, t))) for t in graph.tops}
    left = sorted((t for t in graph.tops if t != UNTAGGED), key=lambda t: (-graph.held[t], graph.tops.index(t)))
    order: list[int] = []
    pull = dict.fromkeys(left, 0)
    while left:
        best = max(left, key=lambda t: (pull[t], -left.index(t)))
        left.remove(best)
        order.append(best)
        for t in left:
            pull[t] += between.get((best, t), 0)
    if UNTAGGED in graph.tops:
        order.append(UNTAGGED)

    def fill(count: int) -> tuple[list[list[int]], float]:
        columns: list[list[int]] = [[] for _ in range(count)]
        depth = [0.0] * count
        for t in order:
            i = min(range(count), key=lambda c: (depth[c], c))
            columns[i].append(t)
            depth[i] += size_of[t][1] + CARD_GAP
        return columns, max(depth) - CARD_GAP

    def size(count: int) -> float:
        columns, high = fill(count)
        wide = sum(max(size_of[t][0] for t in column) + GUTTER for column in columns if column) - GUTTER
        return max(wide / ASPECT, high)

    columns = fill(min(range(min(2, len(order)), len(order) + 1), key=lambda c: (size(c), c)))[0]
    columns = [column for column in columns if column]

    def pulls(a: list[int], b: list[int]) -> int:
        return sum(between.get((s, t), 0) for s in a for t in b)

    if 2 < len(columns) <= 6:  # (more: 7! orders and up, and the order they were filled in is fine)
        n = len(columns)
        tie = [[pulls(a, b) for b in columns] for a in columns]
        best_order = min(
            permutations(range(n)),
            key=lambda p: sum(tie[p[i]][p[j]] * (j - i) for i in range(n) for j in range(i + 1, n)),
        )
        columns = [columns[i] for i in best_order]
    return columns


def _head(x: float, y: float, way: int) -> str:
    """An arrow head with its tip at (x, y), pointing right (way 1) or left (-1)."""
    back = x - way * 9
    return f"M{x:.1f} {y:.1f}L{back:.1f} {y - 4.5:.1f}L{back:.1f} {y + 4.5:.1f}Z"


Spot = tuple[float, float, float]  # what a line ends at: its left and right side, and its middle (y)
End = tuple[float, float, int]  # an end of a line, and which way an arrow head points there


def _curve(a: Spot, b: Spot) -> tuple[str, End, End]:
    """The line between two rows: the path and its ends. Side to side when one is beside the other;
    when one is above the other, a bow around their right side."""
    (left_a, right_a, ya), (left_b, right_b, yb) = a, b
    if left_a < right_b and left_b < right_a:
        bow = max(right_a, right_b) + min(GUTTER * 0.95, 26 + abs(yb - ya) * 0.22)
        return (f"M{right_a:.1f} {ya:.1f}C{bow:.1f} {ya:.1f} {bow:.1f} {yb:.1f} {right_b:.1f} {yb:.1f}",
                (right_a, ya, -1), (right_b, yb, -1))
    way = 1 if left_a < left_b else -1
    xa, xb = (right_a, left_b) if way > 0 else (left_a, right_b)
    reach = way * max(min(GUTTER * 0.55, abs(xb - xa)), abs(xb - xa) * 0.42)
    return (f"M{xa:.1f} {ya:.1f}C{xa + reach:.1f} {ya:.1f} {xb - reach:.1f} {yb:.1f} {xb:.1f} {yb:.1f}",
            (xa, ya, -way), (xb, yb, way))


def lay_out(graph: ResourceGraph, folding: Folding, columns: Sequence[Sequence[int]]) -> Board:
    """Place everything that is shown: the cards in their columns, their rows, and the links."""
    node_of = {n.id: n for n in graph.nodes}
    area_of = {a.tag: a for a in graph.areas}
    cards: list[BoardCard] = []
    rows: list[BoardRow] = []
    spot: dict[str, Spot] = {}
    anchor: dict[int, str] = {}
    height = 0.0

    def settle(tag: int, key: str) -> None:
        """Everything in a tag that isn't shown itself ends its links at this row."""
        for member in graph.members.get(tag, ()):
            anchor[member] = key
        for child in graph.children.get(tag, ()):
            settle(child, key)

    def order(tag: int) -> str:
        if not folding.is_open(tag) or sum(m not in graph.nested for m in graph.members.get(tag, ())) < 2:
            return ""
        return folding.order_of(tag)

    def make_row(kind: str, id_: int, top: int, indent: int, x: float, y: float, last: bool) -> BoardRow:
        if kind in ("resource", "chart"):
            n = node_of[id_]
            anchor[id_] = f"r{id_}"
            return BoardRow(f"r{id_}", "resource", id_, top, indent, x, y, n.name, n.color, n.degree,
                            kind=n.kind, missing=n.missing, status=n.status, others=n.others, tags=n.tags,
                            nested=kind == "chart", last=kind == "chart" and last)
        area = area_of.get(id_)
        color = area.color if area else -1
        if kind == "path":  # (the card's own name is above it already)
            path = area.path.split(PATH_SEP, 1)[1] if area else ""
            return BoardRow(f"p{top}.{x:.0f}", kind, id_, top, 0, x, y, path, color, 0)
        if kind == "tag":
            settle(id_, f"t{id_}")
            return BoardRow(f"t{id_}", kind, id_, top, indent, x, y, area.name, color, graph.held[id_],
                            folding.is_open(id_), by_status=graph.statuses[id_], order=order(id_))
        full = id_ in folding.full
        hidden = [] if full else [m for m in graph.members[id_] if anchor[m] != f"r{m}"]
        for m in hidden:
            anchor[m] = f"m{id_}"
        return BoardRow(f"m{id_}", kind, id_, top, indent, x, y, "Show fewer" if full else f"{len(hidden)} more",
                        color, len(hidden), full)

    left = 0.0
    for column in columns:
        y = widest = 0.0
        for top in column:
            area = area_of.get(top)
            flow = _flow(_outline(graph, folding, top))
            card_width, card_height = _card_size(flow)
            key = f"t{top}"
            cards.append(BoardCard(top, key, area.name if area else "Untagged", area.color if area else -1,
                                   graph.held[top], folding.is_open(top), graph.statuses[top],
                                   left, y, card_width, card_height, order(top)))
            spot[key] = (left, left + card_width, y + HEADER_H / 2)
            settle(top, key)
            for c, part in enumerate(flow):
                x = left + c * (CARD_W + INNER_GAP)
                for i, (kind, id_, indent) in enumerate(part):
                    last = i + 1 == len(part) or part[i + 1][0] != "chart"
                    row = make_row(kind, id_, top, indent, x, y + HEADER_H + i * ROW_H, last)
                    rows.append(row)
                    spot[row.key] = (x, x + CARD_W, row.y + ROW_H / 2)
            y += card_height + CARD_GAP
            widest = max(widest, card_width)
        height = max(height, y - CARD_GAP)
        left += widest + GUTTER

    merged: dict[tuple[str, str], list[int]] = {}  # rows -> [links, a mentions b, b mentions a]
    for e in graph.edges:
        a, b = anchor[e.a], anchor[e.b]
        if a == b:
            continue  # inside a folded tag
        forth, back = e.a_to_b, e.b_to_a
        if a > b:
            a, b, forth, back = b, a, back, forth
        found = merged.setdefault((a, b), [0, 0, 0])
        found[0] += 1
        found[1] += forth
        found[2] += back
    links = []
    ports: set[tuple[float, float]] = set()
    for (a, b), (count, forth, back) in merged.items():
        line, end_a, end_b = _curve(spot[a], spot[b])
        links.append(BoardLink(a, b, count, line, (_head(*end_b) if forth else "") + (_head(*end_a) if back else "")))
        ports.update((end_a[:2], end_b[:2]))
    owned: dict[tuple[str, str], int] = {}
    for n in graph.nodes:
        if n.attached >= 0 and n.id not in graph.nested:
            a, b = anchor[n.id], anchor[n.attached]
            if a != b and (a == f"r{n.id}" or b == f"r{n.attached}"):
                owned[a, b] = owned.get((a, b), 0) + 1
    belongs = []
    for (a, b), count in owned.items():
        aside = 7 if (a, b) in merged or (b, a) in merged else 0  # (else a link would hide it)
        ends = [(x1, x2, y + aside) for x1, x2, y in (spot[a], spot[b])]
        belongs.append(BoardLink(a, b, count, _curve(*ends)[0], ""))
    bands: dict[tuple[str, str], int] = {}
    if len(merged) > BUSY:
        card_of = {row.key: f"t{row.card}" for row in rows}
        for (a, b), (count, _, _) in merged.items():
            a, b = sorted((card_of.get(a, a), card_of.get(b, b)))
            if a != b:
                bands[a, b] = bands.get((a, b), 0) + count
    r = 3.0
    dots = "".join(f"M{x - r:.1f} {y:.1f}a{r} {r} 0 1 0 {2 * r} 0a{r} {r} 0 1 0 {-2 * r} 0Z" for x, y in sorted(ports))
    return Board(tuple(cards), tuple(rows), tuple(links),
                 tuple(BoardLink(a, b, n, _curve(spot[a], spot[b])[0], "") for (a, b), n in bands.items()),
                 tuple(belongs), dots, anchor, max(0.0, left - GUTTER), height)
