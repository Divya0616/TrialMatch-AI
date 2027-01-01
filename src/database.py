"""Saves and loads data with SQLite. This is the only file that contains SQL.

Tables:
  profiles       synthetic patient profiles
  trials         the latest copy of each trial that was retrieved
  searches       every search, with its result IDs (also used as a cache)
  match_results  the latest comparison for each profile and trial
"""

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS profiles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    label TEXT NOT NULL,
    data TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS trials (
    nct_id TEXT PRIMARY KEY,
    title TEXT,
    status TEXT,
    data TEXT NOT NULL,
    fetched_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS searches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    condition TEXT NOT NULL,
    status TEXT NOT NULL,
    page_token TEXT NOT NULL,
    page_size INTEGER NOT NULL,
    nct_ids TEXT NOT NULL,
    next_page_token TEXT,
    total INTEGER,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_searches
    ON searches (condition, status, page_token, page_size, id);
CREATE TABLE IF NOT EXISTS match_results (
    profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    nct_id TEXT NOT NULL REFERENCES trials(nct_id) ON DELETE CASCADE,
    met INTEGER NOT NULL,
    unmet INTEGER NOT NULL,
    unknown INTEGER NOT NULL,
    score INTEGER NOT NULL,
    data TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (profile_id, nct_id)
);
"""


def now():
    """Return the current UTC time as text that sorts correctly."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    """A small wrapper around one SQLite file."""

    def __init__(self, path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.executescript(SCHEMA)

    @contextmanager
    def _connect(self):
        """Open a connection, save on success, undo on error, always close."""
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _all(self, sql, values=()):
        with self._connect() as connection:
            return [dict(row) for row in connection.execute(sql, values)]

    def _one(self, sql, values=()):
        rows = self._all(sql, values)
        return rows[0] if rows else None

    # ----- profiles -----

    def save_profile(self, profile):
        """Insert a new profile or update an existing one. Returns its ID."""
        data = json.dumps(profile)
        with self._connect() as connection:
            if profile.get("id"):
                connection.execute(
                    "UPDATE profiles SET label = ?, data = ?, updated_at = ? WHERE id = ?",
                    (profile["label"], data, now(), profile["id"]),
                )
                # Old comparisons describe the old profile, so remove them.
                connection.execute(
                    "DELETE FROM match_results WHERE profile_id = ?", (profile["id"],)
                )
                return profile["id"]
            cursor = connection.execute(
                "INSERT INTO profiles (label, data, updated_at) VALUES (?, ?, ?)",
                (profile["label"], data, now()),
            )
            return cursor.lastrowid

    def get_profile(self, profile_id):
        row = self._one("SELECT id, data FROM profiles WHERE id = ?", (profile_id,))
        return {**json.loads(row["data"]), "id": row["id"]} if row else None

    def list_profiles(self):
        rows = self._all("SELECT id, data FROM profiles ORDER BY updated_at DESC, id DESC")
        return [{**json.loads(row["data"]), "id": row["id"]} for row in rows]

    def delete_profile(self, profile_id):
        with self._connect() as connection:
            connection.execute("DELETE FROM profiles WHERE id = ?", (profile_id,))

    # ----- trials -----

    def save_trials(self, trials):
        rows = [
            (t["nct_id"], t["title"], t["status"], json.dumps(t), now())
            for t in trials if t.get("nct_id")
        ]
        with self._connect() as connection:
            connection.executemany(
                "INSERT INTO trials (nct_id, title, status, data, fetched_at) "
                "VALUES (?, ?, ?, ?, ?) ON CONFLICT (nct_id) DO UPDATE SET "
                "title = excluded.title, status = excluded.status, "
                "data = excluded.data, fetched_at = excluded.fetched_at",
                rows,
            )

    def get_trial(self, nct_id):
        """Return (trial, fetched_at), or (None, None) when it is not stored."""
        row = self._one("SELECT data, fetched_at FROM trials WHERE nct_id = ?", (nct_id,))
        return (json.loads(row["data"]), row["fetched_at"]) if row else (None, None)

    # ----- searches -----

    def save_search(self, condition, status, page_token, page_size, page):
        ids = [t["nct_id"] for t in page["trials"] if t.get("nct_id")]
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO searches (condition, status, page_token, page_size, nct_ids, "
                "next_page_token, total, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (condition, status, page_token, page_size, json.dumps(ids),
                 page["next_page_token"], page["total"], now()),
            )

    def get_search(self, condition, status, page_token, page_size):
        """Return the newest identical search with its trials, or None."""
        row = self._one(
            "SELECT * FROM searches WHERE condition = ? AND status = ? AND page_token = ? "
            "AND page_size = ? ORDER BY id DESC LIMIT 1",
            (condition, status, page_token, page_size),
        )
        if row is None:
            return None
        trials = [self.get_trial(nct_id)[0] for nct_id in json.loads(row["nct_ids"])]
        return {
            "trials": [trial for trial in trials if trial],
            "next_page_token": row["next_page_token"],
            "total": row["total"],
            "created_at": row["created_at"],
        }

    def recent_searches(self, limit=20):
        """Return the latest different searches (first pages only)."""
        return self._all(
            "SELECT condition, status, total, MAX(created_at) AS created_at FROM searches "
            "WHERE page_token = '' GROUP BY condition, status ORDER BY MAX(id) DESC LIMIT ?",
            (limit,),
        )

    # ----- comparisons -----

    def save_matches(self, profile_id, evaluations):
        rows = [
            (profile_id, e["nct_id"], e["summary"]["met"], e["summary"]["unmet"],
             e["summary"]["unknown"], e["summary"]["score"], json.dumps(e), now())
            for e in evaluations if e.get("nct_id")
        ]
        with self._connect() as connection:
            connection.executemany(
                "INSERT OR REPLACE INTO match_results (profile_id, nct_id, met, unmet, "
                "unknown, score, data, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                rows,
            )

    def recent_matches(self, limit=50):
        return self._all(
            "SELECT m.profile_id, m.nct_id, m.met, m.unmet, m.unknown, m.score, m.created_at, "
            "p.label, t.title, t.status FROM match_results m "
            "JOIN profiles p ON p.id = m.profile_id JOIN trials t ON t.nct_id = m.nct_id "
            "ORDER BY m.created_at DESC, m.score DESC LIMIT ?",
            (limit,),
        )
