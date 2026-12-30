"""The tables of the central database, and how those of older versions become them.

``init_schema`` runs at every start: it makes what isn't there yet and adds what an older version
didn't have, so a database can be opened by any later version.
"""
from __future__ import annotations

import sqlite3

from ..core.resources import suggest_name

DEFAULT_WORKSPACES = ("Personal", "Work", "Side projects")  # seeded into an empty database

WORKSPACES_SCHEMA = """
CREATE TABLE IF NOT EXISTS workspaces (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT    NOT NULL UNIQUE
);
"""


def _create_todos(table: str) -> str:
    return f"""
CREATE TABLE {table} (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    text         TEXT    NOT NULL,
    is_completed INTEGER NOT NULL DEFAULT 0 CHECK (is_completed IN (0, 1)),
    date         TEXT,                       -- ISO format: YYYY-MM-DD; NULL = backlog
    workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    priority     INTEGER NOT NULL DEFAULT 0 CHECK (priority IN (0, 1)),
    in_progress  INTEGER NOT NULL DEFAULT 0 CHECK (in_progress IN (0, 1))
);
"""


RESOURCES_SCHEMA = """
CREATE TABLE IF NOT EXISTS resources (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT    NOT NULL CHECK (length(trim(name)) > 0),
    uri          TEXT    NOT NULL,           -- web link, custom protocol, or absolute file path
    created_at   TEXT    NOT NULL,           -- ISO 8601, UTC
    last_used_at TEXT    NOT NULL,           -- ISO 8601, UTC; for "most recently used" ordering
    status       TEXT    NOT NULL DEFAULT 'unopened',  -- unopened | opened | in_progress | finished
    workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    -- a flowchart: the document it is about (its content is in its own file, see core/flowchart.py)
    attached_to  INTEGER REFERENCES resources(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS idx_resources_workspace ON resources(workspace_id);
"""

TAGS_SCHEMA = """
CREATE TABLE IF NOT EXISTS tags (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT    NOT NULL,
    workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    -- the tag this one is a sub-tag of; if that tag goes, its sub-tags move up (see delete_tag)
    parent_id    INTEGER REFERENCES tags(id) ON DELETE SET NULL,
    -- a top-level tag's colour, an index into the palette (NULL: automatic)
    color        INTEGER,
    UNIQUE (workspace_id, name)
);
CREATE TABLE IF NOT EXISTS resource_tags (
    resource_id INTEGER NOT NULL REFERENCES resources(id) ON DELETE CASCADE,
    tag_id      INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (resource_id, tag_id)
);
CREATE INDEX IF NOT EXISTS idx_resource_tags_tag ON resource_tags(tag_id);
"""

HIGHLIGHTS_SCHEMA = """
CREATE TABLE IF NOT EXISTS highlights (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    resource_id INTEGER NOT NULL REFERENCES resources(id) ON DELETE CASCADE,
    page        INTEGER NOT NULL CHECK (page > 0),          -- 1-based
    text        TEXT    NOT NULL,                            -- the highlighted words, for quoting
    rects       TEXT    NOT NULL,                            -- JSON [[x, y, w, h], ...] in PDF points
    created_at  TEXT    NOT NULL,                            -- ISO 8601, UTC
    color       TEXT    NOT NULL DEFAULT 'yellow'            -- see HIGHLIGHT_COLORS
);
CREATE INDEX IF NOT EXISTS idx_highlights_resource ON highlights(resource_id, page);
"""

BOOKMARKS_SCHEMA = """
CREATE TABLE IF NOT EXISTS bookmarks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    resource_id INTEGER NOT NULL REFERENCES resources(id) ON DELETE CASCADE,
    page        INTEGER NOT NULL CHECK (page > 0),          -- 1-based
    title       TEXT    NOT NULL CHECK (length(trim(title)) > 0),
    created_at  TEXT    NOT NULL                             -- ISO 8601, UTC
);
CREATE INDEX IF NOT EXISTS idx_bookmarks_resource ON bookmarks(resource_id, page);
"""

NOTES_SCHEMA = """
CREATE TABLE IF NOT EXISTS notes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    resource_id INTEGER NOT NULL REFERENCES resources(id) ON DELETE CASCADE,
    page        INTEGER CHECK (page IS NULL OR page > 0),   -- 1-based; NULL = whole resource
    body        TEXT    NOT NULL CHECK (length(trim(body)) > 0),
    is_question INTEGER NOT NULL DEFAULT 0 CHECK (is_question IN (0, 1)),
    -- an answer is a note whose parent is a question; deleting the question deletes its answers
    parent_id   INTEGER REFERENCES notes(id) ON DELETE CASCADE,
    created_at  TEXT    NOT NULL,            -- ISO 8601, UTC
    updated_at  TEXT    NOT NULL,            -- ISO 8601, UTC
    -- the highlighted passage this note is about; removing the highlight keeps the note
    highlight_id INTEGER REFERENCES highlights(id) ON DELETE SET NULL,
    CHECK (NOT (is_question = 1 AND parent_id IS NOT NULL))     -- answers are not questions
);
CREATE INDEX IF NOT EXISTS idx_notes_resource_page ON notes(resource_id, page);
"""

# Which resource mentions which (forward references only: x -> y when a note of x mentions y; y
# does not get x -> y back). Kept up to date whenever the notes of x are written, so the graph
# of a resource never has to read the notes themselves.
LINKS_SCHEMA = """
CREATE TABLE IF NOT EXISTS resource_links (
    source_id INTEGER NOT NULL REFERENCES resources(id) ON DELETE CASCADE,
    target_id INTEGER NOT NULL REFERENCES resources(id) ON DELETE CASCADE,
    PRIMARY KEY (source_id, target_id),                  -- a mention counts once
    CHECK (source_id <> target_id)
);
CREATE INDEX IF NOT EXISTS idx_resource_links_target ON resource_links(target_id);
"""

NOTES_PARENT_INDEX = "CREATE INDEX IF NOT EXISTS idx_notes_parent ON notes(parent_id);"

TODOS_INDEX = "CREATE INDEX IF NOT EXISTS idx_todos_workspace_date ON todos(workspace_id, date);"

# Databases from before workspaces existed: every todo moves into the first default workspace.
# (SQLite can't add a NOT NULL foreign key column in place, so the table is rebuilt.)
MIGRATE_TODOS = f"""
BEGIN;
INSERT OR IGNORE INTO workspaces (name) VALUES ('{DEFAULT_WORKSPACES[0]}');
{_create_todos("todos_new")}
INSERT INTO todos_new (id, text, is_completed, date, workspace_id)
    SELECT id, text, is_completed, date,
           (SELECT id FROM workspaces WHERE name = '{DEFAULT_WORKSPACES[0]}')
    FROM todos;
DROP TABLE todos;
ALTER TABLE todos_new RENAME TO todos;
COMMIT;
"""


def init_schema(conn: sqlite3.Connection) -> None:
    """(The caller commits.)"""
    conn.executescript(WORKSPACES_SCHEMA)
    columns = _columns(conn, "todos")
    if columns and "workspace_id" not in columns:
        conn.executescript(MIGRATE_TODOS)
    conn.executescript(_create_todos("IF NOT EXISTS todos"))
    _migrate_todos(conn)
    conn.execute(TODOS_INDEX)
    conn.executescript(RESOURCES_SCHEMA)
    _migrate_resources(conn)
    conn.executescript(TAGS_SCHEMA)
    _add_missing(conn, "tags", {
        "parent_id": "INTEGER REFERENCES tags(id) ON DELETE SET NULL",
        "color": "INTEGER",
    })
    conn.executescript(HIGHLIGHTS_SCHEMA)
    _add_missing(conn, "highlights", {"color": "TEXT NOT NULL DEFAULT 'yellow'"})
    conn.executescript(BOOKMARKS_SCHEMA)
    conn.executescript(LINKS_SCHEMA)
    conn.executescript(NOTES_SCHEMA)
    _add_missing(conn, "notes", {
        "is_question": "INTEGER NOT NULL DEFAULT 0 CHECK (is_question IN (0, 1))",
        "parent_id": "INTEGER REFERENCES notes(id) ON DELETE CASCADE",
        "highlight_id": "INTEGER REFERENCES highlights(id) ON DELETE SET NULL",
    })
    conn.execute(NOTES_PARENT_INDEX)
    if not conn.execute("SELECT 1 FROM workspaces").fetchone():
        conn.executemany("INSERT INTO workspaces (name) VALUES (?)", [(n,) for n in DEFAULT_WORKSPACES])


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    """Empty when there is no such table."""
    return {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}


def _add_missing(conn: sqlite3.Connection, table: str, columns: dict[str, str]) -> set[str]:
    """Give a table of an older version the columns ({name: definition}) it didn't have. Returns
    the names of those that were added."""
    missing = columns.keys() - _columns(conn, table)
    for name, definition in columns.items():
        if name in missing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")
    return missing


def _migrate_todos(conn: sqlite3.Connection) -> None:
    """Todos created before the backlog existed have a NOT NULL date; the backlog needs it
    optional. SQLite cannot relax a column in place, so the table is rebuilt."""
    date_column = next(r for r in conn.execute("PRAGMA table_info(todos)") if r["name"] == "date")
    if date_column["notnull"]:
        conn.executescript(
            "BEGIN;"
            + _create_todos("todos_new")
            + "INSERT INTO todos_new (id, text, is_completed, date, workspace_id)"
            " SELECT id, text, is_completed, date, workspace_id FROM todos;"
            "DROP TABLE todos;"
            "ALTER TABLE todos_new RENAME TO todos;"
            "COMMIT;"
        )
    _add_missing(conn, "todos", {
        "priority": "INTEGER NOT NULL DEFAULT 0 CHECK (priority IN (0, 1))",
        "in_progress": "INTEGER NOT NULL DEFAULT 0 CHECK (in_progress IN (0, 1))",
    })


def _migrate_resources(conn: sqlite3.Connection) -> None:
    if "updated_at" in _columns(conn, "resources"):
        conn.execute("ALTER TABLE resources RENAME COLUMN updated_at TO last_used_at")
    added = _add_missing(conn, "resources", {
        "name": "TEXT NOT NULL DEFAULT ''",
        "status": "TEXT NOT NULL DEFAULT 'unopened'",
        "attached_to": "INTEGER REFERENCES resources(id) ON DELETE SET NULL",
    })
    if "name" in added:
        for row in conn.execute("SELECT id, uri FROM resources").fetchall():
            conn.execute("UPDATE resources SET name = ? WHERE id = ?", (suggest_name(row["uri"]), row["id"]))
    if "status" in added:  # what was opened before there was a status counts as opened
        conn.execute("UPDATE resources SET status = 'opened' WHERE last_used_at <> created_at")
