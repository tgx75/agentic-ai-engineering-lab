import sqlite3
from pathlib import Path

import pytest

from experiments.e3_state_memory.storage.database import Database, DatabaseError, DatabaseVersionError


def test_initialization_reinitialization_version_and_foreign_keys(tmp_path):
    path = tmp_path / "nested" / "state.db"
    db = Database(path)
    db.initialize()
    with db.connection() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 2
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()


def test_newer_version_rejected(tmp_path):
    db = Database(tmp_path / "newer.db")
    with db.transaction() as conn:
        conn.execute("PRAGMA user_version=999")
    with pytest.raises(DatabaseVersionError):
        db.initialize()


def test_version_one_database_upgrades_to_fts_migration_idempotently(tmp_path):
    path = tmp_path / "v1-upgrade.db"
    conn = sqlite3.connect(path)
    try:
        migration = Path("experiments/e3_state_memory/storage/migrations/001_initial_schema.sql").read_text(encoding="utf-8")
        conn.executescript(migration)
        conn.execute("INSERT INTO memories VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     ("legacy-memory", "user", "u1", "fact", "legacy searchable phrase", 0.9,
                      "active", "2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00", None, "{}"))
        conn.execute("PRAGMA user_version=1")
        conn.commit()
    finally:
        conn.close()
    db = Database(path)
    db.initialize()
    from experiments.e3_state_memory.memory_retriever import MemoryRetriever
    results = MemoryRetriever(db).retrieve("legacy searchable phrase").results
    assert [result.memory_id for result in results] == ["legacy-memory"]
    with db.connection() as reopened:
        assert reopened.execute("PRAGMA user_version").fetchone()[0] == 2
        assert reopened.execute("SELECT COUNT(*) FROM memories_fts WHERE memory_id='legacy-memory'").fetchone()[0] == 1


def test_fts_migration_failure_rolls_back_schema_and_version_two(tmp_path, monkeypatch):
    path = tmp_path / "failed-v2.db"
    conn = sqlite3.connect(path)
    try:
        conn.executescript(Path("experiments/e3_state_memory/storage/migrations/001_initial_schema.sql").read_text(encoding="utf-8"))
        conn.execute("PRAGMA user_version=1")
        conn.commit()
    finally:
        conn.close()
    db = Database.__new__(Database); db.path = path; db.timeout = 1
    original_read_text = Path.read_text
    def broken_migration(self, **kwargs):
        if self.name == "002_memory_fts.sql":
            return "CREATE TABLE partial_v2 (id INTEGER);\nINVALID SQL;\n"
        return original_read_text(self, **kwargs)
    monkeypatch.setattr(Path, "read_text", broken_migration)
    with pytest.raises(DatabaseError):
        db.initialize()
    conn = sqlite3.connect(path)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 1
        assert conn.execute("SELECT name FROM sqlite_master WHERE name='partial_v2'").fetchone() is None
    finally:
        conn.close()


def test_transaction_commit_rollback_and_reopen(tmp_path):
    path = tmp_path / "persist.db"
    db = Database(path)
    with db.transaction() as conn:
        conn.execute("INSERT INTO conversations VALUES ('c','t','active','2026-01-01T00:00:00+00:00','2026-01-01T00:00:00+00:00','{}')")
    with pytest.raises(RuntimeError):
        with db.transaction() as conn:
            conn.execute("UPDATE conversations SET title='changed' WHERE conversation_id='c'")
            raise RuntimeError("rollback")
    reopened = Database(path)
    with reopened.connection() as conn:
        assert conn.execute("SELECT title FROM conversations WHERE conversation_id='c'").fetchone()[0] == 't'


def test_dump_json_rejects_unsupported_and_nonfinite():
    with pytest.raises(DatabaseError): Database.dump_json({"bad": object()})
    with pytest.raises(DatabaseError): Database.dump_json(float("nan"))


def test_memory_database_is_explicitly_rejected():
    with pytest.raises(DatabaseError, match="unsupported"):
        Database(":memory:")


def test_failed_migration_rolls_back_schema_and_version(tmp_path, monkeypatch):
    path = tmp_path / "broken-migration.db"
    sqlite3.connect(path).close()
    db = Database.__new__(Database)
    db.path = path
    db.timeout = 1.0
    monkeypatch.setattr(Path, "read_text", lambda self, **kwargs: "CREATE TABLE partial (id INTEGER); INVALID SQL;")
    with pytest.raises(DatabaseError):
        db.initialize()
    conn = sqlite3.connect(path)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 0
        assert conn.execute("SELECT name FROM sqlite_master WHERE name='partial'").fetchone() is None
    finally:
        conn.close()


def test_database_lock_timeout_is_reported(tmp_path):
    db = Database(tmp_path / "locked.db", timeout=0.05)
    with db.transaction() as lock_conn:
        lock_conn.execute("INSERT INTO conversations VALUES ('locked','t','active','2026-01-01T00:00:00+00:00','2026-01-01T00:00:00+00:00','{}')")
        with pytest.raises(DatabaseError):
            with db.transaction() as competing:
                competing.execute("INSERT INTO conversations VALUES ('other','t','active','2026-01-01T00:00:00+00:00','2026-01-01T00:00:00+00:00','{}')")
