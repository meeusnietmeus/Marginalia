"""Searching everything in a workspace: resources, notes, questions, highlights, bookmarks, tags and
todos (the text inside documents is in ``storage/text_index.py``).

Every typed word has to match, as a whole word, the start of one or a part of one. When that finds
only a few things, near misses ("eigenvlaue") are added after them, never among them. With more
words, some of them may also match the name of the resource instead: "algebra basis" finds the notes
about a basis in "Linear algebra". No Qt and no storage in here, so it is plain unit-testable logic.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Callable, Iterable, Mapping, Sequence

from .models import ResourceId, Tag
from .labels import label_rows, with_ancestors
from .open_questions import page_label
from .resources import ResourceCard
from .text_match import WORD, Query, Vocabulary, fold

# the filters, in the order they are shown
FILTERS = ("all", "notes", "questions", "highlights", "annotated", "documents", "library", "todos")
FILTER_OF = {
    "note": "notes", "question": "questions", "answer": "questions", "highlight": "highlights",
    "annotated": "annotated", "text": "documents", "resource": "library", "bookmark": "library",
    "tag": "library", "todo": "todos",
}
# what you can do with it: only things in resources to read, or in videos to watch
MEDIA = {"read": ("pdf", "powerpoint", "word", "excel", "file", "web", "link", "flowchart"), "watch": ("video",)}
# your own words first, then what you marked, then what merely stands in a document
WEIGHT = {"resource": 1.0, "tag": 0.95, "bookmark": 0.85, "note": 0.8, "question": 0.8, "answer": 0.76,
          "highlight": 0.7, "todo": 0.7, "annotated": 0.7, "text": 0.5}
FEW = 10  # with fewer results than this, near misses are looked for as well
PAGES_PER_DOCUMENT = 3  # among everything else, a document shows this many of its pages


@dataclass(frozen=True, slots=True)
class SearchRows:
    """What the database has to search in, as plain rows (see ``TodoRepository.search_source``)."""

    # (id, resource_id, page, body, is_question, parent_id, highlight_id, created_at)
    notes: Sequence[tuple] = ()
    highlights: Sequence[tuple] = ()  # (id, resource_id, page, text, color, created_at)
    bookmarks: Sequence[tuple] = ()  # (id, resource_id, page, title, created_at)
    todos: Sequence[tuple] = ()  # (id, text, is_completed, date)


@dataclass(frozen=True, slots=True)
class Entry:
    """One thing that can be found."""

    key: str  # unique: "note:12"
    kind: str  # a key of FILTER_OF
    id: int
    text: str  # what is searched and shown
    resource_id: ResourceId = -1
    page: int = 0  # 0: not about one page
    about: str = ""  # what it belongs to: the question of an answer, the passage of a note
    color: str = ""  # of the highlight
    status: str = ""  # a question: open | answered; a todo: open | done
    when: str = ""  # sorts by age; a todo: its day ("" in the backlog)
    anchor: str = ""  # a node of a flowchart
    highlight: int = -1  # the passage a note is about
    more: int = 0  # pages of the same document that are not shown


@dataclass(frozen=True, slots=True)
class Hit:
    entry: Entry
    score: float


@dataclass(frozen=True, slots=True)
class Results:
    hits: list[Hit] = field(default_factory=list)  # the best first
    counts: dict[str, int] = field(default_factory=dict)  # per filter
    stands_for: dict[str, set[str]] = field(default_factory=dict)  # typed word -> the words it matched
    near: bool = False  # near misses were added


def build_entries(rows: SearchRows, cards: Mapping[ResourceId, ResourceCard], tags: Sequence[Tag],
                  plain: Callable[[str], str] = lambda body: body) -> list[Entry]:
    """Everything that can be found. ``plain`` turns stored text into what was typed (``@{Name}``)."""
    entries = [Entry(f"resource:{c.id}", "resource", c.id, c.name, c.id, when=c.last_used_at.isoformat())
               for c in cards.values()]
    entries += [Entry(f"tag:{r.id}", "tag", r.id, r.name, about=r.path.rpartition(" › ")[0]) for r in label_rows(tags)]

    marked = {r[0]: r for r in rows.highlights if r[1] in cards}
    bodies = {r[0]: plain(r[3]) for r in rows.notes if r[1] in cards}
    answered = {r[5] for r in rows.notes if r[5] is not None}
    attached: dict[int, list[str]] = {}
    for nid, resource_id, page, _, is_question, parent, highlight, created in rows.notes:
        if nid not in bodies:
            continue
        passage = marked.get(highlight)
        about, color, status = "", "", ""
        if parent is not None:
            kind, about = "answer", bodies.get(parent, "")
        else:
            kind = "question" if is_question else "note"
            status = ("answered" if nid in answered else "open") if is_question else ""
            if passage:
                about, color = passage[3], passage[4]
                attached.setdefault(highlight, []).append(bodies[nid])
        entries.append(Entry(f"{kind}:{nid}", kind, nid, bodies[nid], resource_id, page or 0, about, color,
                             status, created, highlight=highlight if passage and parent is None else -1))
    for hid, resource_id, page, text, color, created in marked.values():
        entries.append(Entry(f"highlight:{hid}", "highlight", hid, text, resource_id, page, "", color, "", created))
        if hid in attached:  # found by the passage and by what was written about it
            entries.append(Entry(f"annotated:{hid}", "annotated", hid, "  —  ".join([text, *attached[hid]]),
                                 resource_id, page, "", color, "", created))
    entries += [Entry(f"bookmark:{bid}", "bookmark", bid, title, resource_id, page, when=created)
                for bid, resource_id, page, title, created in rows.bookmarks if resource_id in cards]
    entries += [Entry(f"todo:{tid}", "todo", tid, plain(text), status="done" if done else "open", when=day or "")
                for tid, text, done, day in rows.todos]
    return entries


class SearchIndex:
    def __init__(self) -> None:
        self._slot_of: dict[str, int] = {}  # entry key -> its place in the lists below
        self._entries: list[Entry | None] = []  # None: it was changed or removed
        self._folded: list[str] = []
        self._postings: dict[str, list[int]] = {}  # word -> the slots that have it
        self._words = Vocabulary(())
        self._names: list[tuple[ResourceId, str]] = []
        self._media: dict[ResourceId, str] = {}

    def __len__(self) -> int:
        return len(self._slot_of)

    def set_context(self, cards: Mapping[ResourceId, ResourceCard], tags: Sequence[Tag]) -> None:
        """The names and tags of the resources, which may stand in for some of the typed words."""
        names = {t.id: t.name for t in tags}
        self._names = [
            (c.id, " " + " ".join(WORD.findall(fold(" ".join(
                [c.name] + [names[t] for t in with_ancestors(tags, c.tag_ids) if t in names])))))
            for c in cards.values()
        ]
        self._media = {c.id: medium for c in cards.values() for medium, kinds in MEDIA.items() if c.kind in kinds}

    def update(self, entries: Iterable[Entry], breathe: Callable[[], None] = lambda: None) -> int:
        """Make these the entries. Only what is new or different costs anything; returns how much that
        was. ``breathe`` is called every so often, to let other threads get a word in."""
        gone = set(self._slot_of)
        fresh = []
        for entry in entries:
            slot = self._slot_of.get(entry.key)
            gone.discard(entry.key)
            if slot is None or self._entries[slot] != entry:
                fresh.append(entry)
        for key in gone:
            self._entries[self._slot_of.pop(key)] = None
        if len(self._entries) > 2 * (len(self._slot_of) + len(fresh)) + 1000:  # mostly leftovers: start over
            fresh = [e for e in self._entries if e is not None and e.key not in {f.key for f in fresh}] + fresh
            self._slot_of, self._entries, self._folded, self._postings = {}, [], [], {}
        known = len(self._postings)
        for i, entry in enumerate(fresh):
            if i % 20 == 19:
                breathe()
            old = self._slot_of.get(entry.key)
            if old is not None:
                self._entries[old] = None
            slot = self._slot_of[entry.key] = len(self._entries)
            folded = fold(entry.text)
            self._entries.append(entry)
            self._folded.append(folded)
            for word in set(WORD.findall(folded)):
                self._postings.setdefault(word, []).append(slot)
        if len(self._postings) != known or not len(self._words):
            self._words = Vocabulary(self._postings)
        return len(fresh) + len(gone)

    # ------------------------------------------------------------- searching
    def search(self, query: Query, media: str = "", whole_word: bool = False, already: int = 0) -> Results:
        """Everything that matches, of every filter (see ``pick``). ``already``: how much was found
        elsewhere (with enough, no near misses are looked for)."""
        if query.empty:
            return Results()
        literal = {w: self._words.literal(w, whole_word) for w in query.words}
        scores = self._score(query, literal, media)
        stands_for = {w: set(found) for w, found in literal.items()}
        near = False
        if len(scores) + already < FEW and not whole_word:
            loose = {w: found if w in query.exact else {**self._words.near(w), **found} for w, found in literal.items()}
            if loose != literal:
                for slot, score in self._score(query, loose, media).items():
                    if slot not in scores:
                        scores[slot] = score - 1  # after every real match
                        near = True
                if near:
                    stands_for = {w: set(found) for w, found in loose.items()}
        hits = [Hit(self._entries[slot], score) for slot, score in scores.items()]
        hits.sort(key=lambda h: h.entry.when, reverse=True)  # equally good: the newest first
        hits.sort(key=lambda h: -h.score)
        return Results(hits, count(hits), stands_for, near)

    def _score(self, query: Query, words: Mapping[str, Mapping[str, float]], media: str) -> dict[int, float]:
        found: list[dict[int, float]] = []  # per typed word: slot -> how good
        for stands_for in words.values():
            best: dict[int, float] = {}
            for word, quality in sorted(stands_for.items(), key=lambda item: item[1]):
                best.update(dict.fromkeys(self._postings.get(word, ()), quality))
            found.append(best)
        if not found:  # only symbols: nothing to look up, so go through everything
            found = [dict.fromkeys(range(len(self._entries)), 0.8)]
        in_name: list[set[ResourceId]] = [set() for _ in found]
        if len(words) > 1:
            in_name = [{rid for rid, name in self._names if f" {w}" in name} if w not in query.exact else set()
                       for w in words]
        phrase = " ".join(words) if len(words) > 1 else ""
        first = next(iter(words), "")
        scores: dict[int, float] = {}
        slots = found[0].keys() if len(found) == 1 else set().union(*found)
        for slot in slots:
            entry = self._entries[slot]
            if entry is None or (media and self._media.get(entry.resource_id) != media):
                continue
            total = 0.0
            for best, names in zip(found, in_name):
                quality = best.get(slot)
                if quality is None:
                    if entry.resource_id not in names or entry.kind == "resource":
                        break
                    quality = 0.4
                total += quality
            else:
                folded = self._folded[slot]
                if query.literals and any(piece not in folded for piece in query.literals):
                    continue
                score = total / len(found) * WEIGHT[entry.kind] + 0.1 / (1 + len(folded) / 80)
                if first and folded.startswith(first):
                    score += 0.05
                if phrase and phrase in folded:
                    score += 0.15
                scores[slot] = score
        return scores

    def newest(self, name: str, media: str = "") -> Results:
        """Without a search: everything of one filter, the newest first."""
        hits = [Hit(e, 0.0) for e in self._entries if e is not None and FILTER_OF[e.kind] == name
                and (not media or self._media.get(e.resource_id) == media)]
        hits.sort(key=lambda h: h.entry.when, reverse=True)
        return Results(hits, count(hits))


def count(hits: Iterable[Hit]) -> dict[str, int]:
    counts = dict.fromkeys(FILTERS, 0)
    for hit in hits:
        name = FILTER_OF[hit.entry.kind]
        counts[name] += 1
        counts["all"] += name != "annotated"  # (the highlight itself is in there already)
    return counts


def pick(hits: Sequence[Hit], name: str) -> list[Hit]:
    """The hits a filter shows. Among everything, a document shows only its best pages: the last of
    them says how many more there are."""
    if name != "all":
        return [h for h in hits if FILTER_OF[h.entry.kind] == name]
    pages: dict[ResourceId, int] = {}
    for h in hits:
        if h.entry.kind == "text":
            pages[h.entry.resource_id] = pages.get(h.entry.resource_id, 0) + 1
    shown: dict[ResourceId, int] = {}
    picked = []
    for h in hits:
        if h.entry.kind == "annotated":
            continue
        if h.entry.kind == "text":
            rid = h.entry.resource_id
            shown[rid] = shown.get(rid, 0) + 1
            if shown[rid] > PAGES_PER_DOCUMENT:
                continue
            if shown[rid] == PAGES_PER_DOCUMENT and pages[rid] > PAGES_PER_DOCUMENT:
                h = replace(h, entry=replace(h.entry, more=pages[rid] - PAGES_PER_DOCUMENT))
        picked.append(h)
    return picked


def place_label(entry: Entry, card: ResourceCard | None) -> str:
    """Where in its resource it is: "Page 12", "At 4:05", "Slide 3"; "" for a resource itself."""
    if entry.kind in ("resource", "tag", "todo") or card is None or entry.anchor:
        return ""
    if card.kind == "powerpoint" and entry.page:
        return f"Slide {entry.page}"
    return page_label(entry.page or None, card.kind == "video")
