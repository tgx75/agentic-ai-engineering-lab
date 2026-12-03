"""Small repositories that map validated Pydantic models to SQLite rows."""

import sqlite3
from datetime import datetime, timezone
from typing import Any, TypeVar

from pydantic import BaseModel

from .database import Database
from ..schemas.conversation_schema import Conversation, ConversationStatus
from ..schemas.message_schema import Message, MessageRole
from ..schemas.memory_schema import Memory, MemoryScope, MemoryStatus, MemoryType, MemorySource

ModelT = TypeVar("ModelT", bound=BaseModel)


def _time(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _conversation(row: sqlite3.Row) -> Conversation:
    return Conversation(conversation_id=row["conversation_id"], title=row["title"], status=row["status"],
                        created_at=row["created_at"], updated_at=row["updated_at"],
                        metadata=Database.load_json(row["metadata_json"]))


def _message(row: sqlite3.Row) -> Message:
    return Message(message_id=row["message_id"], conversation_id=row["conversation_id"],
                   sequence_no=row["sequence_no"], role=row["role"], content=row["content"],
                   timestamp=row["timestamp"], metadata=Database.load_json(row["metadata_json"]))


def _memory(row: sqlite3.Row) -> Memory:
    return Memory(memory_id=row["memory_id"], scope_type=row["scope_type"], scope_id=row["scope_id"],
                  memory_type=row["memory_type"], content=row["content"], confidence=row["confidence"],
                  status=row["status"], created_at=row["created_at"], updated_at=row["updated_at"],
                  expires_at=row["expires_at"], metadata=Database.load_json(row["metadata_json"]))


class ConversationRepository:
    def __init__(self, database: Database): self.database = database

    def create(self, model: Conversation, *, conn: sqlite3.Connection | None = None) -> Conversation:
        sql = "INSERT INTO conversations VALUES (?, ?, ?, ?, ?, ?)"
        args = (model.conversation_id, model.title, model.status.value, _time(model.created_at),
                _time(model.updated_at), Database.dump_json(model.metadata))
        if conn:
            conn.execute(sql, args)
        else:
            with self.database.transaction() as tx: tx.execute(sql, args)
        return model

    def get(self, conversation_id: str, *, include_deleted: bool = False) -> Conversation | None:
        with self.database.connection() as conn:
            row = conn.execute("SELECT * FROM conversations WHERE conversation_id=?" + ("" if include_deleted else " AND status!='deleted'"), (conversation_id,)).fetchone()
        return _conversation(row) if row else None

    def list(self, *, include_deleted: bool = False) -> list[Conversation]:
        with self.database.connection() as conn:
            rows = conn.execute("SELECT * FROM conversations" + ("" if include_deleted else " WHERE status!='deleted'") + " ORDER BY updated_at DESC, conversation_id").fetchall()
        return [_conversation(row) for row in rows]

    def update(self, model: Conversation) -> Conversation:
        with self.database.transaction() as conn:
            cur = conn.execute("UPDATE conversations SET title=?, status=?, updated_at=?, metadata_json=? WHERE conversation_id=?",
                               (model.title, model.status.value, _time(model.updated_at), Database.dump_json(model.metadata), model.conversation_id))
            if cur.rowcount != 1: raise KeyError(model.conversation_id)
        return model

    def delete(self, conversation_id: str, *, physical: bool = False) -> bool:
        with self.database.transaction() as conn:
            if physical:
                cur = conn.execute("DELETE FROM conversations WHERE conversation_id=?", (conversation_id,))
            else:
                cur = conn.execute("UPDATE conversations SET status='deleted', updated_at=? WHERE conversation_id=?", (_time(datetime.now(timezone.utc)), conversation_id))
        return cur.rowcount == 1


class MessageRepository:
    def __init__(self, database: Database): self.database = database

    def add(self, model: Message, *, conn: sqlite3.Connection | None = None) -> Message:
        sql = "INSERT INTO messages VALUES (?, ?, ?, ?, ?, ?, ?)"
        args = (model.message_id, model.conversation_id, model.sequence_no, model.role.value, model.content,
                _time(model.timestamp), Database.dump_json(model.metadata))
        if conn: conn.execute(sql, args)
        else:
            with self.database.transaction() as tx: tx.execute(sql, args)
        return model

    def get(self, message_id: str) -> Message | None:
        with self.database.connection() as conn: row = conn.execute("SELECT * FROM messages WHERE message_id=?", (message_id,)).fetchone()
        return _message(row) if row else None

    def list_for_conversation(self, conversation_id: str, *, limit: int | None = None) -> list[Message]:
        sql = "SELECT * FROM messages WHERE conversation_id=? ORDER BY sequence_no"
        params: tuple[Any, ...] = (conversation_id,)
        if limit is not None:
            if limit < 0: raise ValueError("limit must be non-negative")
            sql += " DESC LIMIT ?"; params += (limit,)
            with self.database.connection() as conn: rows = conn.execute(sql, params).fetchall()
            return [_message(r) for r in reversed(rows)]
        with self.database.connection() as conn: rows = conn.execute(sql, params).fetchall()
        return [_message(r) for r in rows]


class MemoryRepository:
    def __init__(self, database: Database): self.database = database

    def create(self, model: Memory, *, conn: sqlite3.Connection | None = None) -> Memory:
        sql = "INSERT INTO memories VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
        args = (model.memory_id, model.scope_type.value, model.scope_id, model.memory_type.value, model.content,
                model.confidence, model.status.value, _time(model.created_at), _time(model.updated_at),
                _time(model.expires_at), Database.dump_json(model.metadata))
        if conn: conn.execute(sql, args)
        else:
            with self.database.transaction() as tx: tx.execute(sql, args)
        return model

    def get(self, memory_id: str) -> Memory | None:
        with self.database.connection() as conn: row = conn.execute("SELECT * FROM memories WHERE memory_id=?", (memory_id,)).fetchone()
        return _memory(row) if row else None

    def update(self, model: Memory, *, conn: sqlite3.Connection | None = None) -> Memory:
        sql = ("UPDATE memories SET scope_type=?, scope_id=?, memory_type=?, content=?, confidence=?, "
               "status=?, updated_at=?, expires_at=?, metadata_json=? WHERE memory_id=?")
        args = (model.scope_type.value, model.scope_id, model.memory_type.value, model.content,
                model.confidence, model.status.value, _time(model.updated_at), _time(model.expires_at),
                Database.dump_json(model.metadata), model.memory_id)
        if conn:
            cursor = conn.execute(sql, args)
            if cursor.rowcount != 1: raise KeyError(model.memory_id)
        else:
            with self.database.transaction() as tx:
                cursor = tx.execute(sql, args)
                if cursor.rowcount != 1: raise KeyError(model.memory_id)
        return model

    def list_sources(self, memory_id: str) -> list[MemorySource]:
        with self.database.connection() as conn:
            rows = conn.execute("SELECT * FROM memory_sources WHERE memory_id=? ORDER BY created_at, message_id",
                                (memory_id,)).fetchall()
        return [MemorySource(conversation_id=r["conversation_id"], message_id=r["message_id"],
                             excerpt=r["excerpt"], created_at=r["created_at"]) for r in rows]

    def list_all(self, *, include_archived: bool = False, include_deleted: bool = False) -> list[Memory]:
        clauses = []
        if not include_deleted: clauses.append("status != 'deleted'")
        if not include_archived: clauses.append("status != 'archived'")
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with self.database.connection() as conn:
            rows = conn.execute("SELECT * FROM memories" + where + " ORDER BY created_at, memory_id").fetchall()
        return [_memory(r) for r in rows]

    def list_type(self, memory_type: MemoryType, *, include_archived: bool = False) -> list[Memory]:
        statuses = "('active','archived')" if include_archived else "('active')"
        with self.database.connection() as conn:
            rows = conn.execute("SELECT * FROM memories WHERE memory_type=? AND status IN " + statuses +
                                " ORDER BY created_at, memory_id",
                                (memory_type.value,)).fetchall()
        return [_memory(r) for r in rows]

    def list_scope(self, scope_type: MemoryScope, scope_id: str, *, include_deleted: bool = False,
                   include_archived: bool = False) -> list[Memory]:
        status_clauses = []
        if not include_deleted: status_clauses.append("status!='deleted'")
        if not include_archived: status_clauses.append("status!='archived'")
        status_filter = " AND " + " AND ".join(status_clauses) if status_clauses else ""
        with self.database.connection() as conn:
            rows = conn.execute("SELECT * FROM memories WHERE scope_type=? AND scope_id=?" + status_filter + " ORDER BY created_at",
                                (scope_type.value, scope_id)).fetchall()
        return [_memory(r) for r in rows]

    def add_source(self, memory_id: str, source: MemorySource, *, conn: sqlite3.Connection | None = None) -> None:
        sql = "INSERT OR IGNORE INTO memory_sources VALUES (?, ?, ?, ?, ?)"
        args = (memory_id, source.conversation_id, source.message_id, source.excerpt, _time(source.created_at))
        if conn: conn.execute(sql, args)
        else:
            with self.database.transaction() as tx: tx.execute(sql, args)

    def find_normalized(self, scope_type: MemoryScope, scope_id: str, memory_type: MemoryType,
                        normalized_content: str) -> list[Memory]:
        with self.database.connection() as conn:
            rows = conn.execute("SELECT * FROM memories WHERE scope_type=? AND scope_id=? AND memory_type=? AND status='active'",
                                (scope_type.value, scope_id, memory_type.value)).fetchall()
        return [_memory(r) for r in rows if " ".join(r["content"].casefold().split()) == normalized_content]


class ExecutionRepository:
    def __init__(self, database: Database): self.database = database

    def link(self, conversation_id: str, message_id: str, plan_id: str, trace_id: str, status: str,
             *, conn: sqlite3.Connection | None = None) -> str:
        from uuid import uuid4
        link_id = f"exec_{uuid4().hex}"
        now = _time(datetime.now(timezone.utc))
        sql = "INSERT INTO execution_links VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
        args = (link_id, conversation_id, message_id, plan_id, trace_id, status, now, now)
        if conn is not None:
            conn.execute(sql, args)
        else:
            with self.database.transaction() as tx:
                tx.execute(sql, args)
        return link_id
