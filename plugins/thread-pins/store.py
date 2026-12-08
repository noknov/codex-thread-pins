"""Local, thread-scoped storage for pins and their revisions."""

import hashlib
import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path


class PinError(Exception):
    """A pin operation the caller can correct."""


class PinStore:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.db = sqlite3.connect(path, timeout=10, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS pins (
                id TEXT PRIMARY KEY,
                thread_id TEXT NOT NULL,
                source_excerpt TEXT NOT NULL,
                fingerprint TEXT NOT NULL,
                revision INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE (thread_id, fingerprint)
            );

            CREATE INDEX IF NOT EXISTS pins_by_thread
                ON pins (thread_id, created_at DESC, id DESC);

            CREATE TABLE IF NOT EXISTS revisions (
                pin_id TEXT NOT NULL REFERENCES pins (id),
                revision INTEGER NOT NULL,
                title TEXT NOT NULL,
                conclusion TEXT NOT NULL,
                change_note TEXT,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (pin_id, revision)
            );
        """)

    def close(self):
        self.db.close()

    def create(self, thread_id, title, conclusion, source_excerpt):
        fingerprint = hashlib.sha256(
            json.dumps([title, conclusion, source_excerpt]).encode()
        ).hexdigest()
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            existing = self.db.execute(
                "SELECT id FROM pins WHERE thread_id = ? AND fingerprint = ?",
                (thread_id, fingerprint),
            ).fetchone()
            if existing:
                return self.get(thread_id, existing["id"]), False

            pin_id = str(uuid.uuid4())
            now = timestamp()
            self.db.execute(
                "INSERT INTO pins VALUES (?, ?, ?, ?, 1, ?, ?)",
                (pin_id, thread_id, source_excerpt, fingerprint, now, now),
            )
            self.db.execute(
                "INSERT INTO revisions VALUES (?, 1, ?, ?, NULL, ?)",
                (pin_id, title, conclusion, now),
            )
            return self.get(thread_id, pin_id), True

    def update(self, thread_id, pin_id, expected_revision, conclusion, change_note, title):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            current = self.get(thread_id, pin_id)
            if current["revision"] != expected_revision:
                raise PinError(
                    f"Revision conflict: expected {expected_revision}, "
                    f"current revision is {current['revision']}. Read the pin again."
                )
            title = title if title is not None else current["title"]
            if (title, conclusion) == (current["title"], current["conclusion"]):
                return current, False

            revision = expected_revision + 1
            now = timestamp()
            self.db.execute(
                "INSERT INTO revisions VALUES (?, ?, ?, ?, ?, ?)",
                (pin_id, revision, title, conclusion, change_note, now),
            )
            self.db.execute(
                "UPDATE pins SET revision = ?, updated_at = ? WHERE id = ?",
                (revision, now, pin_id),
            )
            return self.get(thread_id, pin_id), True

    def list(self, thread_id, limit, offset):
        rows = self.db.execute(
            CURRENT_PIN + """
                WHERE p.thread_id = ?
                ORDER BY p.created_at DESC, p.id DESC LIMIT ? OFFSET ?
            """,
            (thread_id, limit, offset),
        ).fetchall()
        return [dict(row) for row in rows]

    def get(self, thread_id, pin_id):
        row = self.db.execute(
            CURRENT_PIN + " WHERE p.thread_id = ? AND p.id = ?",
            (thread_id, pin_id),
        ).fetchone()
        if row is None:
            raise PinError("Pin not found in this thread.")
        return dict(row)

    def history(self, pin_id, limit, offset, revision):
        rows = self.db.execute(
            """
                SELECT revision, title, conclusion, change_note, updated_at
                FROM revisions WHERE pin_id = ? AND revision <= ?
                ORDER BY revision DESC LIMIT ? OFFSET ?
            """,
            (pin_id, revision, limit, offset),
        ).fetchall()
        return [dict(row) for row in rows]


CURRENT_PIN = """
    SELECT p.id, p.source_excerpt, p.revision, p.created_at, p.updated_at,
           r.title, r.conclusion, r.change_note
    FROM pins p
    JOIN revisions r ON r.pin_id = p.id AND r.revision = p.revision
"""


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")
