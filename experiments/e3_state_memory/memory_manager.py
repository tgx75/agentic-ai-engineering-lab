"""Validated long-term memory lifecycle, provenance, deduplication, and conflicts."""

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Sequence

from pydantic import ValidationError

from .memory_extractor import MemoryCandidate, MemoryExtractor
from .schemas.memory_schema import Memory, MemoryScope, MemorySource, MemoryStatus, MemoryType
from .schemas.message_schema import Message
from .storage.database import Database
from .storage.repositories import MemoryRepository, MessageRepository


class MemoryValidationError(ValueError):
    """Candidate is invalid or has unverifiable provenance."""


class MatchKind(str, Enum):
    DUPLICATE = "duplicate"
    SIMILAR = "similar"
    POTENTIAL_CONFLICT = "potential_conflict"
    INDEPENDENT = "independent"


@dataclass(frozen=True)
class MemoryMatch:
    memory: Memory
    kind: MatchKind
    similarity: float


@dataclass(frozen=True)
class SaveMemoryResult:
    memory: Memory
    disposition: str
    matches: tuple[MemoryMatch, ...] = ()
    source: MemorySource | None = None


def _normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def _similarity(left: str, right: str) -> float:
    a = set(re.findall(r"[\w\u3400-\u9fff]+", _normalize(left)))
    b = set(re.findall(r"[\w\u3400-\u9fff]+", _normalize(right)))
    return len(a & b) / len(a | b) if a and b else 0.0


class MemoryManager:
    def __init__(self, database: Database, *, extractor: MemoryExtractor,
                 messages: MessageRepository | None = None):
        self.database = database
        self.repository = MemoryRepository(database)
        self.messages = messages or MessageRepository(database)
        self.extractor = extractor

    def extract_memories(self, messages: Sequence[Message], *, scope_type: MemoryScope,
                         scope_id: str) -> list[MemoryCandidate]:
        return self.extractor.extract(messages, scope_type=scope_type, scope_id=scope_id)

    def validate_memory(self, memory: Memory, source: MemorySource) -> Memory:
        try:
            validated = Memory.model_validate(memory.model_dump(mode="python"))
            MemorySource.model_validate(source.model_dump(mode="python"))
        except ValidationError as exc:
            raise MemoryValidationError(f"Memory schema validation failed: {exc}") from exc
        if not _normalize(validated.content):
            raise MemoryValidationError("Memory content is empty after normalization")
        if not validated.scope_id.strip():
            raise MemoryValidationError("Memory scope_id cannot be blank")
        if validated.expires_at is not None and validated.expires_at <= datetime.now(timezone.utc):
            raise MemoryValidationError("Expired memories cannot be saved as active")
        if validated.scope_type == MemoryScope.CONVERSATION and validated.scope_id != source.conversation_id:
            raise MemoryValidationError("Conversation-scoped memory must use its source conversation_id")
        message = self.messages.get(source.message_id)
        if message is None:
            raise MemoryValidationError(f"Source message does not exist: {source.message_id}")
        if message.conversation_id != source.conversation_id:
            raise MemoryValidationError("Source message does not belong to source conversation")
        return validated

    def find_duplicates(self, memory: Memory, *, similar_threshold: float = 0.65) -> list[MemoryMatch]:
        normalized = _normalize(memory.content)
        # Scope and type constrain comparison; equal text in a different scope is independent.
        candidates = self.repository.list_scope(memory.scope_type, memory.scope_id)
        now = datetime.now(timezone.utc)
        matches = []
        for existing in candidates:
            if existing.memory_type != memory.memory_type:
                continue
            if existing.expires_at is not None and existing.expires_at <= now:
                continue
            old = _normalize(existing.content)
            if old == normalized:
                matches.append(MemoryMatch(existing, MatchKind.DUPLICATE, 1.0))
                continue
            conflict_key = memory.metadata.get("conflict_key")
            if (conflict_key and existing.metadata.get("conflict_key") == conflict_key) or \
                    memory.memory_type == MemoryType.USER_PREFERENCE:
                matches.append(MemoryMatch(existing, MatchKind.POTENTIAL_CONFLICT, _similarity(old, normalized)))
                continue
            score = _similarity(old, normalized)
            if score >= similar_threshold:
                matches.append(MemoryMatch(existing, MatchKind.SIMILAR, score))
        return matches

    def save_memory(self, memory: Memory, source: MemorySource) -> SaveMemoryResult:
        validated = self.validate_memory(memory, source)
        # Serialize check-and-save so concurrent identical candidates cannot race into duplicates.
        with self.database.transaction() as conn:
            matches = self.find_duplicates(validated)
            exact = next((match for match in matches if match.kind == MatchKind.DUPLICATE), None)
            if exact:
                self.repository.add_source(exact.memory.memory_id, source, conn=conn)
                return SaveMemoryResult(exact.memory, "duplicate_source_added", tuple(matches), source)
            conflicts = [m for m in matches if m.kind == MatchKind.POTENTIAL_CONFLICT]
            if conflicts:
                return SaveMemoryResult(validated, "needs_review", tuple(matches), source)
            self.repository.create(validated, conn=conn)
            self.repository.add_source(validated.memory_id, source, conn=conn)
        disposition = "similar_saved_separately" if matches else "independent_created"
        return SaveMemoryResult(validated, disposition, tuple(matches), source)

    def classify_memory(self, memory: Memory, *, similar_threshold: float = 0.65) -> MemoryMatch:
        matches = self.find_duplicates(memory, similar_threshold=similar_threshold)
        if matches:
            return matches[0]
        return MemoryMatch(memory, MatchKind.INDEPENDENT, 0.0)

    def update_memory(self, memory_id: str, *, content: str | None = None,
                      confidence: float | None = None, metadata: dict | None = None,
                      source: MemorySource | None = None) -> Memory:
        with self.database.transaction() as conn:
            row = conn.execute("SELECT * FROM memories WHERE memory_id=? AND status='active'", (memory_id,)).fetchone()
            if row is None: raise KeyError(memory_id)
            current = self.repository.get(memory_id)
            if current is None: raise KeyError(memory_id)
            if source is not None: self.validate_memory(current, source)
            changes = current.model_dump()
            previous_metadata = dict(current.metadata)
            if content is not None:
                if content.strip() != current.content.strip():
                    history = list(previous_metadata.get("previous_values", []))
                    history.append({"content": current.content, "updated_at": current.updated_at.isoformat()})
                    previous_metadata["previous_values"] = history
                changes["content"] = content
            if confidence is not None: changes["confidence"] = confidence
            if metadata is not None: previous_metadata.update(metadata)
            changes["metadata"] = previous_metadata
            changes["updated_at"] = datetime.now(timezone.utc)
            updated = Memory.model_validate(changes)
            self.repository.update(updated, conn=conn)
            if source is not None: self.repository.add_source(memory_id, source, conn=conn)
            return updated

    def resolve_conflicts(self, result: SaveMemoryResult, *, resolution: str) -> Memory:
        if result.disposition != "needs_review":
            raise ValueError("Result has no unresolved conflict")
        if resolution == "keep_both":
            memory = result.memory
            if result.source is None: raise MemoryValidationError("Conflict candidate has no source")
            with self.database.transaction() as conn:
                self.repository.create(memory, conn=conn)
                self.repository.add_source(memory.memory_id, result.source, conn=conn)
            return memory
        if resolution == "update_existing":
            conflict = next((m for m in result.matches if m.kind == MatchKind.POTENTIAL_CONFLICT), None)
            if conflict is None: raise ValueError("No potential conflict found")
            return self.update_memory(conflict.memory.memory_id, content=result.memory.content,
                                      confidence=result.memory.confidence,
                                      metadata=result.memory.metadata, source=result.source)
        raise ValueError("resolution must be 'keep_both' or 'update_existing'")

    def archive_memory(self, memory_id: str) -> Memory:
        return self._set_status(memory_id, MemoryStatus.ARCHIVED)

    def restore_memory(self, memory_id: str) -> Memory:
        with self.database.transaction(immediate=True) as conn:
            row = conn.execute("SELECT status FROM memories WHERE memory_id=?", (memory_id,)).fetchone()
            if row is None or row["status"] == MemoryStatus.DELETED.value:
                raise KeyError(memory_id)

            memory = self.repository.get(memory_id)
            if memory is None:
                raise KeyError(memory_id)
            if memory.status != MemoryStatus.ARCHIVED:
                raise MemoryValidationError("Only archived memories can be restored")

            now = datetime.now(timezone.utc)
            if memory.expires_at is not None and memory.expires_at <= now:
                raise MemoryValidationError("Expired memory cannot be restored")

            updated_at = now.isoformat()
            cursor = conn.execute(
                "UPDATE memories SET status=?, updated_at=? "
                "WHERE memory_id=? AND status=? AND (expires_at IS NULL OR expires_at>?)",
                (MemoryStatus.ACTIVE.value, updated_at, memory_id,
                 MemoryStatus.ARCHIVED.value, updated_at),
            )
            if cursor.rowcount != 1:
                raise MemoryValidationError("Memory state no longer permits restoration")

            memory.status = MemoryStatus.ACTIVE
            memory.updated_at = now
            return memory

    def delete_memory(self, memory_id: str, *, physical: bool = False) -> bool:
        if physical:
            with self.database.transaction() as conn:
                cur = conn.execute("DELETE FROM memories WHERE memory_id=?", (memory_id,))
                return cur.rowcount == 1
        return self._set_status(memory_id, MemoryStatus.DELETED) is not None

    def withdraw_memory(self, memory_id: str, source: MemorySource) -> bool:
        """Record an explicit withdrawal and soft-delete the memory atomically."""
        message = self.messages.get(source.message_id)
        if message is None or message.conversation_id != source.conversation_id:
            raise MemoryValidationError("Withdrawal source message is missing or mismatched")
        with self.database.transaction(immediate=True) as conn:
            row = conn.execute("SELECT status FROM memories WHERE memory_id=?", (memory_id,)).fetchone()
            if row is None or row["status"] == MemoryStatus.DELETED.value:
                return False
            self.repository.add_source(memory_id, source, conn=conn)
            cursor = conn.execute(
                "UPDATE memories SET status=?, updated_at=? "
                "WHERE memory_id=? AND status IN (?, ?)",
                (MemoryStatus.DELETED.value, datetime.now(timezone.utc).isoformat(), memory_id,
                 MemoryStatus.ACTIVE.value, MemoryStatus.ARCHIVED.value),
            )
            return cursor.rowcount == 1

    def _set_status(self, memory_id: str, status: MemoryStatus) -> Memory:
        with self.database.transaction() as conn:
            row = conn.execute("SELECT * FROM memories WHERE memory_id=?", (memory_id,)).fetchone()
            if row is None: raise KeyError(memory_id)
            memory = self.repository.get(memory_id)
            if memory is None: raise KeyError(memory_id)
            memory.status = status
            memory.updated_at = datetime.now(timezone.utc)
            self.repository.update(memory, conn=conn)
            return memory

    def list_memories(self, *, include_archived: bool = False) -> list[Memory]:
        return self.repository.list_all(include_archived=include_archived)
