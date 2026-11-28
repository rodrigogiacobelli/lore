"""Unit tests for the v7 -> v8 migration.

Workflow: conceptual-workflows-schema-migrations
  (lore codex show conceptual-workflows-schema-migrations)

v8 rewrites the ``agent`` ``mission_type`` token to ``subagent``: before v8
``agent`` meant a mission handed to a worker subagent, and from v8 it means a
mission the agent running the doctrine does itself
(decisions-043-execution-style-belongs-to-the-doctrine). No column changes.

Nothing is mocked: every test opens a real hand-built v7 database.
"""

from __future__ import annotations

import sqlite3

import pytest

from lore.migrations import v7_to_v8

V7_SCHEMA = """
CREATE TABLE lore_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
INSERT INTO lore_meta (key, value) VALUES ('schema_version', '7');

CREATE TABLE quests (
    id           TEXT PRIMARY KEY,
    title        TEXT NOT NULL
);

CREATE TABLE missions (
    id               TEXT PRIMARY KEY,
    quest_id         TEXT REFERENCES quests(id),
    title            TEXT NOT NULL,
    description      TEXT NOT NULL DEFAULT '',
    status           TEXT NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'in_progress', 'blocked', 'closed')),
    priority         INTEGER NOT NULL DEFAULT 2 CHECK (priority BETWEEN 0 AND 4),
    doctrine_mission TEXT,
    block_reason     TEXT,
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL,
    closed_at        TEXT,
    deleted_at       TEXT,
    mission_type     TEXT
);
"""


@pytest.fixture()
def v7(tmp_path):
    """A real v7 database holding one row of each interesting shape."""
    conn = sqlite3.connect(str(tmp_path / "v7.db"))
    conn.row_factory = sqlite3.Row
    conn.executescript(V7_SCHEMA)
    conn.execute("INSERT INTO quests (id, title) VALUES ('q-aaaa', 'Q')")
    rows = [
        ("q-aaaa/m-1111", "agent", "open"),
        ("q-aaaa/m-2222", "constable", "open"),
        ("q-aaaa/m-3333", "human", "open"),
        ("q-aaaa/m-4444", None, "open"),
        ("q-aaaa/m-5555", "agent", "closed"),
        ("q-aaaa/m-6666", "review", "open"),
        ("q-aaaa/m-7777", "Agent", "open"),
    ]
    for mission_id, mission_type, status in rows:
        conn.execute(
            "INSERT INTO missions (id, quest_id, title, status, priority, "
            "doctrine_mission, created_at, updated_at, mission_type) "
            "VALUES (?, 'q-aaaa', 'M', ?, 2, 'tdd-implementation/red', "
            "'2026-01-01', '2026-01-01', ?)",
            (mission_id, status, mission_type),
        )
    conn.commit()
    yield conn
    conn.close()


def _type(conn, mission_id):
    return conn.execute(
        "SELECT mission_type FROM missions WHERE id = ?", (mission_id,)
    ).fetchone()[0]


def test_the_agent_token_becomes_subagent(v7):
    v7_to_v8.migrate(v7)

    assert _type(v7, "q-aaaa/m-1111") == "subagent"


def test_a_closed_mission_is_rewritten_too(v7):
    v7_to_v8.migrate(v7)

    assert _type(v7, "q-aaaa/m-5555") == "subagent"


def test_every_other_token_is_untouched(v7):
    v7_to_v8.migrate(v7)

    assert _type(v7, "q-aaaa/m-2222") == "constable"
    assert _type(v7, "q-aaaa/m-3333") == "human"
    assert _type(v7, "q-aaaa/m-4444") is None
    assert _type(v7, "q-aaaa/m-6666") == "review"


def test_the_match_is_exact(v7):
    """A team's own label that merely resembles the token is not Lore's."""
    v7_to_v8.migrate(v7)

    assert _type(v7, "q-aaaa/m-7777") == "Agent"


def test_no_row_and_no_column_changes(v7):
    before = [r[1] for r in v7.execute("PRAGMA table_info(missions)")]
    v7_to_v8.migrate(v7)

    assert [r[1] for r in v7.execute("PRAGMA table_info(missions)")] == before
    assert v7.execute("SELECT COUNT(*) FROM missions").fetchone()[0] == 7


def test_the_migration_neither_commits_nor_writes_the_version(v7):
    """The runner owns the transaction and the ``schema_version`` write."""
    v7.execute("BEGIN IMMEDIATE")
    v7_to_v8.migrate(v7)

    assert v7.in_transaction
    version = v7.execute(
        "SELECT value FROM lore_meta WHERE key = 'schema_version'"
    ).fetchone()[0]
    assert version == "7"


def test_the_module_exposes_exactly_migrate():
    assert callable(v7_to_v8.migrate)
    assert [
        name
        for name in vars(v7_to_v8)
        if not name.startswith("_") and callable(vars(v7_to_v8)[name])
    ] == ["migrate"]
