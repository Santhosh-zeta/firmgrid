"""SQLite storage for the coordinator.

SQLite is enough for a first network of a few dozen nodes, and keeps a
self-hosted coordinator to one file. Every query goes through this module, so
moving to Postgres later touches one place.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    approved    INTEGER NOT NULL DEFAULT 1,
    created_at  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS nodes (
    id              TEXT PRIMARY KEY,
    name            TEXT NOT NULL UNIQUE,
    owner           TEXT,
    agent_version   TEXT,
    boards_json     TEXT NOT NULL DEFAULT '[]',
    accept_json     TEXT NOT NULL DEFAULT '["*"]',
    last_seen       REAL,
    created_at      REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS tokens (
    hash        TEXT PRIMARY KEY,
    kind        TEXT NOT NULL CHECK (kind IN ('project', 'node')),
    subject_id  TEXT NOT NULL,
    revoked     INTEGER NOT NULL DEFAULT 0,
    created_at  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS artifacts (
    id          TEXT PRIMARY KEY,
    project_id  TEXT NOT NULL REFERENCES projects(id),
    sha256      TEXT NOT NULL,
    size        INTEGER NOT NULL,
    path        TEXT NOT NULL,
    created_at  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs (
    id                TEXT PRIMARY KEY,
    project_id        TEXT NOT NULL REFERENCES projects(id),
    board             TEXT NOT NULL,
    spec_json         TEXT NOT NULL,
    artifacts_json    TEXT NOT NULL,
    status            TEXT NOT NULL,
    attempts          INTEGER NOT NULL DEFAULT 0,
    node_id           TEXT REFERENCES nodes(id),
    board_id          TEXT,
    lease_expires_at  REAL,
    repo              TEXT,
    ref               TEXT,
    sha               TEXT,
    run_url           TEXT,
    result_json       TEXT,
    created_at        REAL NOT NULL,
    started_at        REAL,
    finished_at       REAL
);
CREATE INDEX IF NOT EXISTS jobs_queue ON jobs (status, board, created_at);
"""

TokenKind = Literal["project", "node"]
TOKEN_PREFIX = {"project": "fgp_", "node": "fgn_"}
_SUBJECT_SQL = {
    "project": "SELECT id FROM projects WHERE name = ?",
    "node": "SELECT id FROM nodes WHERE name = ?",
}


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:20]}"


@dataclass(frozen=True)
class Principal:
    kind: TokenKind
    id: str
    name: str


class Database:
    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        if self.path != ":memory:":
            self._conn.execute("PRAGMA journal_mode = WAL")
        self._conn.executescript(SCHEMA)

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        """One write transaction, serialised across threads."""
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            else:
                self._conn.execute("COMMIT")

    def one(self, sql: str, *args: Any) -> sqlite3.Row | None:
        with self._lock:
            return self._conn.execute(sql, args).fetchone()

    def all(self, sql: str, *args: Any) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, args).fetchall()

    # -- projects, nodes and tokens ---------------------------------------------

    def create_project(self, name: str) -> tuple[str, str]:
        """Create a project. Returns (project id, project token)."""
        project_id = new_id("prj")
        with self.tx() as c:
            c.execute(
                "INSERT INTO projects (id, name, created_at) VALUES (?, ?, ?)",
                (project_id, name, time.time()),
            )
            token = self._issue(c, "project", project_id)
        return project_id, token

    def create_node(self, name: str, owner: str | None = None) -> tuple[str, str]:
        """Register a node. Returns (node id, node token)."""
        node_id = new_id("nod")
        with self.tx() as c:
            c.execute(
                "INSERT INTO nodes (id, name, owner, created_at) VALUES (?, ?, ?, ?)",
                (node_id, name, owner, time.time()),
            )
            token = self._issue(c, "node", node_id)
        return node_id, token

    def _issue(self, c: sqlite3.Connection, kind: TokenKind, subject_id: str) -> str:
        token = TOKEN_PREFIX[kind] + secrets.token_urlsafe(32)
        c.execute(
            "INSERT INTO tokens (hash, kind, subject_id, created_at) VALUES (?, ?, ?, ?)",
            (hash_token(token), kind, subject_id, time.time()),
        )
        return token

    def _subject_id(self, kind: TokenKind, name: str) -> str:
        row = self.one(_SUBJECT_SQL[kind], name)
        if row is None:
            raise KeyError(f"no {kind} named {name!r}")
        return row["id"]

    def rotate_token(self, kind: TokenKind, name: str) -> str:
        """Revoke every token of a project or node and issue a new one."""
        subject_id = self._subject_id(kind, name)
        with self.tx() as c:
            c.execute(
                "UPDATE tokens SET revoked = 1 WHERE kind = ? AND subject_id = ?",
                (kind, subject_id),
            )
            return self._issue(c, kind, subject_id)

    def revoke(self, kind: TokenKind, name: str) -> int:
        """Revoke every live token of a project or node. Returns how many were revoked."""
        subject_id = self._subject_id(kind, name)
        with self.tx() as c:
            cur = c.execute(
                "UPDATE tokens SET revoked = 1 WHERE kind = ? AND subject_id = ? AND revoked = 0",
                (kind, subject_id),
            )
            return cur.rowcount

    def set_project_approved(self, name: str, approved: bool) -> None:
        with self.tx() as c:
            cur = c.execute(
                "UPDATE projects SET approved = ? WHERE name = ?", (int(approved), name)
            )
            if cur.rowcount == 0:
                raise KeyError(f"no project named {name!r}")

    def principal(self, token: str) -> Principal | None:
        row = self.one(
            "SELECT kind, subject_id FROM tokens WHERE hash = ? AND revoked = 0", hash_token(token)
        )
        if row is None:
            return None
        if row["kind"] == "project":
            subject = self.one(
                "SELECT name FROM projects WHERE id = ? AND approved = 1", row["subject_id"]
            )
        else:
            subject = self.one("SELECT name FROM nodes WHERE id = ?", row["subject_id"])
        if subject is None:
            return None
        return Principal(kind=row["kind"], id=row["subject_id"], name=subject["name"])

    # -- json helpers -----------------------------------------------------------

    @staticmethod
    def dumps(value: Any) -> str:
        return json.dumps(value, separators=(",", ":"), sort_keys=True)

    @staticmethod
    def loads(value: str | None) -> Any:
        return None if value is None else json.loads(value)
