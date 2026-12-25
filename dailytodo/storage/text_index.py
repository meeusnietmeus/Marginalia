"""The text inside documents (the pages of PDFs, the nodes of flowcharts), to search in.

It has a file of its own next to the database (``todos.search.db``): it only holds what can be read
from the documents again, so it is not backed up and losing it costs nothing but some time. The
text is kept compressed and indexed by SQLite's FTS5 without a second copy of it, which comes to
about 3 kB per page. Written by the helper process (see ``text_worker.py``), read by the search.
Everything is indexed *folded* (see ``core/text_match.py``), so both sides agree on what a word is.
"""
from __future__ import annotations

import json
import re
import sqlite3
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Mapping, Sequence

from ..core.text_match import Query, Vocabulary, fold

VERSION = 1
SCHEMA = """
CREATE TABLE IF NOT EXISTS docs (
    id    INTEGER PRIMARY KEY,
    path  TEXT    NOT NULL UNIQUE,
    mtime REAL    NOT NULL,
    size  INTEGER NOT NULL,
    done  INTEGER NOT NULL DEFAULT 0,          -- 0: being read, or reading it went wrong
    tries INTEGER NOT NULL DEFAULT 0           -- a file that keeps failing is left alone until it changes
);
CREATE TABLE IF NOT EXISTS pages (
    id     INTEGER PRIMARY KEY,                -- the rowid in page_text
    doc_id INTEGER NOT NULL,
    page   INTEGER NOT NULL,                   -- 1-based
    anchor TEXT    NOT NULL DEFAULT '',        -- a flowchart: the id of the node
    text   BLOB    NOT NULL                    -- zlib
);
CREATE INDEX IF NOT EXISTS idx_pages_doc ON pages(doc_id);
CREATE VIRTUAL TABLE IF NOT EXISTS page_text USING fts5(
    text, content='', contentless_delete=1, detail=none, tokenize="unicode61 remove_diacritics 0");
CREATE VIRTUAL TABLE IF NOT EXISTS page_words USING fts5vocab(page_text, 'row');
"""
MAX_TRIES = 2
LOOK_AT = 300  # pages taken from the index for one search, the best first
READ_WHOLE = 120  # ... of which the text is looked at for the words standing together

_LINE_END_HYPHEN = re.compile(r"(?<=[^\W\d_])[-\u00ad\u2010\u0002\ufffe]\s*\n\s*(?=[^\W\d_])")


def clean_text(text: str) -> str:
    """The text of a page on one line, with words that were split at the end of a line whole."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return " ".join(_LINE_END_HYPHEN.sub("", text).replace("\x00", " ").split())


def _connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path, timeout=10)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version != VERSION:
            if version:
                conn.executescript("DROP TABLE IF EXISTS page_words; DROP TABLE IF EXISTS page_text;"
                                   "DROP TABLE IF EXISTS pages; DROP TABLE IF EXISTS docs;")
            conn.executescript(SCHEMA + f"PRAGMA user_version = {VERSION};")
    except sqlite3.Error:
        conn.close()
        raise
    return conn


def _open(path: Path) -> sqlite3.Connection:
    try:
        return _connect(path)
    except sqlite3.OperationalError:  # busy, or no such folder
        raise
    except sqlite3.DatabaseError:  # damaged: it can all be read again
        for suffix in ("", "-wal", "-shm"):
            Path(str(path) + suffix).unlink(missing_ok=True)
        return _connect(path)


@dataclass(frozen=True, slots=True)
class PageHit:
    path: str
    page: int
    anchor: str
    text: str
    together: bool  # the words stand next to each other, in the order they were typed


@dataclass(frozen=True, slots=True)
class PageHits:
    hits: list[PageHit] = field(default_factory=list)  # the best first
    total: int = 0
    per_path: dict[str, int] = field(default_factory=dict)  # how many of ``hits`` each document has
    stands_for: dict[str, dict[str, float]] = field(default_factory=dict)  # typed word -> words found


class TextIndex:
    """One connection: use it on the thread that made it."""

    def __init__(self, path: Path):
        self._conn = _open(path)
        self._words: Vocabulary | None = None
        self._words_version = -1

    def close(self) -> None:
        self._conn.close()

    # ------------------------------------------------------------- writing
    def stale(self, files: Mapping[str, tuple[float, int]]) -> list[str]:
        """Which of these files (path -> modified, size) still have to be read."""
        known = {p: (m, s, done, tries) for p, m, s, done, tries in
                 self._conn.execute("SELECT path, mtime, size, done, tries FROM docs")}
        return [path for path, stamp in files.items()
                if path not in known or known[path][:2] != stamp
                or (not known[path][2] and known[path][3] < MAX_TRIES)]

    def start(self, path: str, mtime: float, size: int) -> int:
        """About to read a file. Noted first: a file that brings the reader down is not tried forever."""
        with self._conn:
            row = self._conn.execute("SELECT id, mtime, size, tries FROM docs WHERE path = ?", (path,)).fetchone()
            if row is None:
                return self._conn.execute(
                    "INSERT INTO docs (path, mtime, size, tries) VALUES (?, ?, ?, 1)", (path, mtime, size)).lastrowid
            tries = row[3] + 1 if (row[1], row[2]) == (mtime, size) else 1
            self._conn.execute("UPDATE docs SET mtime = ?, size = ?, done = 0, tries = ? WHERE id = ?",
                               (mtime, size, tries, row[0]))
            return row[0]

    def store(self, doc_id: int, pages: Iterable[tuple[int, str, str]]) -> None:
        """Replace what is known of a document with these (page, anchor, text)."""
        with self._conn:
            self._drop_pages(doc_id)
            for page, anchor, text in pages:
                text = clean_text(text)
                if not text:
                    continue
                row = self._conn.execute("INSERT INTO pages (doc_id, page, anchor, text) VALUES (?, ?, ?, ?)",
                                         (doc_id, page, anchor, zlib.compress(text.encode("utf-8", "replace"))))
                self._conn.execute("INSERT INTO page_text (rowid, text) VALUES (?, ?)", (row.lastrowid, fold(text)))
            self._conn.execute("UPDATE docs SET done = 1 WHERE id = ?", (doc_id,))

    def _drop_pages(self, doc_id: int) -> None:
        self._conn.execute("DELETE FROM page_text WHERE rowid IN (SELECT id FROM pages WHERE doc_id = ?)", (doc_id,))
        self._conn.execute("DELETE FROM pages WHERE doc_id = ?", (doc_id,))

    def forget(self, paths: Iterable[str]) -> None:
        with self._conn:
            for path in paths:
                row = self._conn.execute("SELECT id FROM docs WHERE path = ?", (path,)).fetchone()
                if row:
                    self._drop_pages(row[0])
                    self._conn.execute("DELETE FROM docs WHERE id = ?", row)

    # ------------------------------------------------------------- reading
    def pages(self, path: str, stamp: tuple[float, int]) -> dict[int, str] | None:
        """The text of every page of a document that has any; None when it wasn't read (in this version)."""
        row = self._conn.execute("SELECT id FROM docs WHERE path = ? AND mtime = ? AND size = ? AND done = 1",
                                 (path, *stamp)).fetchone()
        if row is None:
            return None
        return {page: zlib.decompress(text).decode("utf-8") for page, text in
                self._conn.execute("SELECT page, text FROM pages WHERE doc_id = ?", row)}

    def _vocabulary(self) -> Vocabulary:
        # (data_version changes when another connection wrote, total_changes when this one did)
        version = hash((self._conn.execute("PRAGMA data_version").fetchone()[0], self._conn.total_changes))
        if self._words is None or version != self._words_version:
            self._words = Vocabulary(w for w, in self._conn.execute("SELECT term FROM page_words"))
            self._words_version = version
        return self._words

    def search(self, query: Query, paths: Sequence[str], whole_word: bool = False, near: bool = False) -> PageHits:
        """The pages of these documents with every word of ``query``, the best first. ``near``: also
        with words that look like the ones typed."""
        if not query.words or not paths:
            return PageHits()
        words = self._vocabulary()
        stands_for: dict[str, dict[str, float]] = {}
        for word in query.words:
            # one or two letters are the start of far too much
            found = words.literal(word, whole_word or len(word) < 3)
            if near and not whole_word and word not in query.exact:
                found = {**words.near(word), **found}
            if not found:
                return PageHits()
            stands_for[word] = found
        match = " AND ".join("(" + " OR ".join(f'"{w}"' for w in found) + ")" for found in stands_for.values())
        where = ("FROM page_text f JOIN pages p ON p.id = f.rowid JOIN docs d ON d.id = p.doc_id"
                 " WHERE f.page_text MATCH ? AND d.path IN (SELECT value FROM json_each(?))")
        wanted = (match, json.dumps(list(paths)))
        rows = self._conn.execute(
            f"SELECT d.path, p.page, p.anchor, p.text {where} ORDER BY f.rank LIMIT {LOOK_AT}", wanted).fetchall()
        total = len(rows) if len(rows) < LOOK_AT else self._conn.execute(f"SELECT count(*) {where}", wanted).fetchone()[0]

        phrase = " ".join(query.words) if len(query.words) > 1 else ""
        hits = []
        for i, (path, page, anchor, packed) in enumerate(rows):
            text = zlib.decompress(packed).decode("utf-8")
            together = False
            if query.literals or (phrase and i < READ_WHOLE):
                folded = fold(text)
                if any(literal not in folded for literal in query.literals):
                    total -= 1
                    continue
                together = phrase != "" and phrase in folded
            hits.append(PageHit(path, page, anchor, text, together))
        hits.sort(key=lambda h: not h.together)
        per_path: dict[str, int] = {}
        for hit in hits:
            per_path[hit.path] = per_path.get(hit.path, 0) + 1
        return PageHits(hits, total, per_path, stands_for)
