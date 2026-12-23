"""Per-user storage for confirmed, server-generated score bundles."""

from contextlib import closing, contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import sys


def database_path():
    if sys.platform == "win32":
        root = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local")
    elif sys.platform == "darwin":
        root = Path.home() / "Library/Application Support"
    else:
        root = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    if not root.is_absolute():
        raise OSError("Invalid application data directory")
    return root / "PianoFingeringAssistant/library.sqlite3"


class Missing(Exception):
    pass


class Expired(Exception):
    pass


def summary(row):
    return dict(json.loads(row["metadata"]), id=row["id"], name=row["name"], savedAt=row["saved"])


def detail(row):
    return summary(row) | json.loads(row["layout"])


class ScoreLibrary:
    def __init__(self, path=None):
        self.path = path

    @contextmanager
    def connect(self, *, write=False):
        path = self.path or database_path()
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA secure_delete=ON")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS scores(
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, saved TEXT NOT NULL,
                    metadata TEXT NOT NULL, layout TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS assets(
                    score TEXT REFERENCES scores(id) ON DELETE CASCADE,
                    name TEXT, content BLOB NOT NULL, mime TEXT, attachment INTEGER,
                    PRIMARY KEY(score,name));
                CREATE TABLE IF NOT EXISTS deleted(id TEXT PRIMARY KEY);
            """)
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db

    def confirm(self, key, name, candidate):
        with self.connect(write=True) as db:
            row = db.execute("SELECT * FROM scores WHERE id=?", (key,)).fetchone()
            if row:
                return detail(row)
            # Keep only a random ID after deletion so stale tabs cannot resurrect a score.
            if candidate is None or db.execute("SELECT 1 FROM deleted WHERE id=?", (key,)).fetchone():
                raise Expired
            metadata, layout, assets = candidate
            saved = datetime.now(timezone.utc).isoformat()
            db.execute("INSERT INTO scores VALUES(?,?,?,?,?)",
                       (key, name, saved, json.dumps(metadata), json.dumps(layout)))
            db.executemany("INSERT INTO assets VALUES(?,?,?,?,?)",
                           ((key, filename, *asset) for filename, asset in assets.items()))
            return detail(db.execute("SELECT * FROM scores WHERE id=?", (key,)).fetchone())

    def items(self):
        with self.connect() as db:
            return [summary(row) for row in db.execute(
                "SELECT id,name,saved,metadata FROM scores ORDER BY saved DESC,rowid DESC")]

    def get(self, key):
        with self.connect() as db:
            row = db.execute("SELECT * FROM scores WHERE id=?", (key,)).fetchone()
            if not row:
                raise Missing
            return detail(row)

    def asset(self, key, name):
        with self.connect() as db:
            row = db.execute("SELECT content,mime,attachment FROM assets WHERE score=? AND name=?",
                             (key, name)).fetchone()
            if not row:
                raise Missing
            return tuple(row)

    def rename(self, key, name):
        with self.connect(write=True) as db:
            if not db.execute("UPDATE scores SET name=? WHERE id=?", (name, key)).rowcount:
                raise Missing
            return summary(db.execute("SELECT * FROM scores WHERE id=?", (key,)).fetchone())

    def delete(self, key):
        with self.connect(write=True) as db:
            if not db.execute("DELETE FROM scores WHERE id=?", (key,)).rowcount:
                raise Missing
            db.execute("INSERT INTO deleted VALUES(?)", (key,))
