"""FTS5 trigram search with BM25 ranking and strict metadata/lifecycle filters."""

import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone

from .schemas.memory_schema import Memory, MemoryScope, MemorySource, MemoryType
from .storage.database import Database
from .storage.repositories import MemoryRepository, _memory


class MemoryRetrievalError(ValueError):
    """Invalid full-text query or retrieval configuration."""


@dataclass(frozen=True)
class MemorySearchResult:
    memory_id: str
    content: str
    scope_type: MemoryScope
    scope_id: str
    memory_type: MemoryType
    confidence: float
    bm25_score: float | None
    sources: tuple[MemorySource, ...]
    created_at: datetime
    memory: Memory


@dataclass(frozen=True)
class RetrievalResponse:
    results: tuple[MemorySearchResult, ...]
    query: str
    elapsed_ms: float


class MemoryRetriever:
    def __init__(self, database: Database):
        self.database = database
        self.repository = MemoryRepository(database)

    @staticmethod
    def _fts_expression(query: str) -> str:
        # Quote user text so FTS operators cannot alter the query grammar.
        terms = [term for term in re.findall(r"[A-Za-z0-9_]+|[\u3400-\u9fff]+", query) if len(term) >= 3]
        return " OR ".join('"' + term.replace('"', '""') + '"' for term in terms)

    def retrieve(self, query: str, *, top_k: int = 5,
                 scope_type: MemoryScope | None = None, scope_id: str | None = None,
                 memory_type: MemoryType | None = None,
                 include_archived: bool = False) -> RetrievalResponse:
        started = time.perf_counter()
        if not isinstance(query, str): raise TypeError("query must be str")
        if top_k < 0: raise ValueError("top_k must be non-negative")
        if scope_type is not None and not scope_id:
            raise ValueError("scope_id is required when scope_type is specified")
        normalized = " ".join(query.split())
        if not normalized or top_k == 0:
            return RetrievalResponse((), query, (time.perf_counter() - started) * 1000)
        expression = self._fts_expression(normalized)
        conditions = ["m.status = 'active'" if not include_archived else "m.status IN ('active','archived')",
                      "(m.expires_at IS NULL OR m.expires_at > ?)"]
        params: list[object] = [datetime.now(timezone.utc).isoformat()]
        if scope_type is not None:
            conditions.extend(["m.scope_type=?", "m.scope_id=?"])
            params.extend([scope_type.value, scope_id])
        if memory_type is not None:
            conditions.append("m.memory_type=?")
            params.append(memory_type.value)
        where = " AND ".join(conditions)
        try:
            with self.database.connection() as conn:
                if expression:
                    sql = ("SELECT m.*, bm25(memories_fts, 0.0, 1.0) AS relevance "
                           "FROM memories_fts JOIN memories m ON m.memory_id=memories_fts.memory_id "
                           f"WHERE memories_fts MATCH ? AND {where} "
                           "ORDER BY relevance ASC, m.created_at DESC LIMIT ?")
                    rows = conn.execute(sql, [expression, *params, top_k]).fetchall()
                else:
                    # Trigram FTS needs three characters; short fragments use literal substring match.
                    sql = ("SELECT m.*, NULL AS relevance FROM memories m "
                           f"WHERE instr(lower(m.content), lower(?)) > 0 AND {where} "
                           "ORDER BY m.created_at DESC LIMIT ?")
                    rows = conn.execute(sql, [normalized, *params, top_k]).fetchall()
        except Exception as exc:
            raise MemoryRetrievalError(f"Memory search failed: {exc}") from exc
        results = []
        for row in rows:
            memory = _memory(row)
            results.append(MemorySearchResult(
                memory_id=memory.memory_id, content=memory.content,
                scope_type=memory.scope_type, scope_id=memory.scope_id,
                memory_type=memory.memory_type, confidence=memory.confidence,
                bm25_score=row["relevance"], sources=tuple(self.repository.list_sources(memory.memory_id)),
                created_at=memory.created_at, memory=memory,
            ))
        return RetrievalResponse(tuple(results), query, (time.perf_counter() - started) * 1000)

    def retrieve_top_k(self, query: str, top_k: int = 5, **filters) -> RetrievalResponse:
        return self.retrieve(query, top_k=top_k, **filters)

    def retrieve_by_scope(self, query: str, scope_type: MemoryScope, scope_id: str,
                          *, top_k: int = 5, **filters) -> RetrievalResponse:
        return self.retrieve(query, top_k=top_k, scope_type=scope_type, scope_id=scope_id, **filters)

    def retrieve_by_type(self, query: str, memory_type: MemoryType,
                         *, top_k: int = 5, **filters) -> RetrievalResponse:
        return self.retrieve(query, top_k=top_k, memory_type=memory_type, **filters)
