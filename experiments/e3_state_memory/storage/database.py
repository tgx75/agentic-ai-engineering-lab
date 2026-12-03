"""SQLite connection, migration, and transaction lifecycle."""

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator


class DatabaseError(RuntimeError):
    """Database setup or operation failed."""


class DatabaseVersionError(DatabaseError):
    """Database schema is newer than this application supports."""


class Database:
    CURRENT_VERSION = 1

    def __init__(self, path: str | Path = "data/agentic_lab.db", *, timeout: float = 5.0):
        if str(path) == ":memory:":
            raise DatabaseError("':memory:' databases are unsupported; provide a filesystem path")
        self.path = Path(path)
        self.timeout = timeout
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path), timeout=self.timeout, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute(f"PRAGMA busy_timeout = {int(self.timeout * 1000)}")
        return conn

    def initialize(self) -> None:
        migration = Path(__file__).parent / "migrations" / "001_initial_schema.sql"
        try:
            with self.transaction() as conn:
                version = conn.execute("PRAGMA user_version").fetchone()[0]
                if version > self.CURRENT_VERSION:
                    raise DatabaseVersionError(f"Database version {version} is newer than supported {self.CURRENT_VERSION}")
                if version < 1:
                    for statement in migration.read_text(encoding="utf-8").split(";"):
                        if statement.strip():
                            conn.execute(statement)
                    conn.execute("PRAGMA user_version = 1")
        except DatabaseVersionError:
            raise
        except sqlite3.Error as exc:
            raise DatabaseError(f"Database initialization failed: {exc}") from exc

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            yield conn
        except sqlite3.Error as exc:
            raise DatabaseError(f"Database operation failed: {exc}") from exc
        finally:
            conn.close()

    @contextmanager
    def transaction(self, *, immediate: bool = True) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE" if immediate else "BEGIN")
            yield conn
            conn.commit()
        except Exception as exc:
            conn.rollback()
            if isinstance(exc, sqlite3.Error):
                raise DatabaseError(f"Database transaction failed: {exc}") from exc
            raise
        finally:
            conn.close()

    @staticmethod
    def dump_json(value: Any) -> str:
        try:
            return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        except (TypeError, ValueError) as exc:
            raise DatabaseError(f"Value is not JSON serializable: {exc}") from exc

    @staticmethod
    def load_json(value: str) -> Any:
        try:
            return json.loads(value)
        except (TypeError, ValueError) as exc:
            raise DatabaseError(f"Stored JSON is invalid: {exc}") from exc
