"""Reproducible synthetic retrieval benchmark using a temporary SQLite database."""

import json
import math
import statistics
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .memory_manager import MemoryManager
from .memory_extractor import RuleBasedMemoryExtractor
from .memory_retriever import MemoryRetriever
from .schemas.memory_schema import Memory, MemoryScope, MemoryStatus, MemoryType
from .storage.database import Database


DATASET = [
    ("pref_month", MemoryScope.USER, "user-1", MemoryType.USER_PREFERENCE,
     "I prefer monthly report comparisons", "active", None),
    ("pref_other", MemoryScope.USER, "user-2", MemoryType.USER_PREFERENCE,
     "I prefer monthly report comparisons", "active", None),
    ("project_orion", MemoryScope.PROJECT, "project-orion", MemoryType.PROJECT_CONTEXT,
     "Orion platform runs on SQLite storage", "active", None),
    ("project_distractor", MemoryScope.PROJECT, "project-other", MemoryType.PROJECT_CONTEXT,
     "Orion platform uses PostgreSQL storage", "active", None),
    ("task_invoice", MemoryScope.TASK, "task-invoice", MemoryType.TASK_CONTEXT,
     "Invoice batch November 2026 contains 42 records", "active", None),
    ("decision_friday", MemoryScope.PROJECT, "project-orion", MemoryType.DECISION,
     "We decided to deploy every Friday", "active", None),
    ("decision_conflict", MemoryScope.PROJECT, "project-orion", MemoryType.DECISION,
     "We decided to deploy every Tuesday", "active", None),
    ("similar_weather", MemoryScope.USER, "user-1", MemoryType.FACT,
     "Monthly weather report comparisons are not sales analytics", "active", None),
    ("archived_legacy", MemoryScope.USER, "user-1", MemoryType.FACT,
     "legacy archived access token", "archived", None),
    ("expired_policy", MemoryScope.USER, "user-1", MemoryType.FACT,
     "temporary retention policy expired", "active", "expired"),
]

QUERIES = [
    {"query": "monthly report comparisons", "scope": (MemoryScope.USER, "user-1"), "relevant": ["pref_month"]},
    {"query": "Orion platform SQLite", "scope": (MemoryScope.PROJECT, "project-orion"), "relevant": ["project_orion"]},
    {"query": "invoice batch November 42 records", "scope": (MemoryScope.TASK, "task-invoice"), "relevant": ["task_invoice"]},
    {"query": "decided deploy every Friday", "scope": (MemoryScope.PROJECT, "project-orion"), "relevant": ["decision_friday"]},
]


def _metrics(ranked_ids: list[str], relevant: set[str], k: int) -> dict:
    top = ranked_ids[:k]
    hits = [1 if item in relevant else 0 for item in top]
    precision = sum(hits) / k
    recall = sum(hits) / len(relevant) if relevant else 0.0
    reciprocal_rank = next((1 / (i + 1) for i, hit in enumerate(hits) if hit), 0.0)
    dcg = sum(hit / math.log2(i + 2) for i, hit in enumerate(hits))
    ideal_hits = min(k, len(relevant))
    idcg = sum(1 / math.log2(i + 2) for i in range(ideal_hits))
    return {"precision_at_k": precision, "recall_at_k": recall,
            "mrr": reciprocal_rank, "ndcg_at_k": dcg / idcg if idcg else 0.0}


def run_evaluation(*, repetitions: int = 50, k: int = 3) -> dict:
    with tempfile.TemporaryDirectory(prefix="e3-retrieval-eval-") as folder:
        db = Database(Path(folder) / "retrieval.sqlite")
        repo = MemoryManager(db, extractor=RuleBasedMemoryExtractor()).repository
        for memory_id, scope, scope_id, kind, content, status, expiry in DATASET:
            now = datetime.now(timezone.utc)
            expires = now - timedelta(days=1) if expiry == "expired" else None
            memory = Memory(memory_id=memory_id, scope_type=scope, scope_id=scope_id,
                memory_type=kind, content=content,
                status=MemoryStatus.ARCHIVED if status == "archived" else MemoryStatus.ACTIVE,
                created_at=now-timedelta(days=2) if expires else now,
                updated_at=now-timedelta(days=2) if expires else now,
                expires_at=expires)
            repo.create(memory)
        retriever = MemoryRetriever(db)
        per_query = []
        all_latencies = []
        for item in QUERIES:
            scope_type, scope_id = item["scope"]
            response = retriever.retrieve(item["query"], top_k=k, scope_type=scope_type, scope_id=scope_id)
            metrics = _metrics([r.memory_id for r in response.results], set(item["relevant"]), k)
            per_query.append({"query": item["query"], **metrics,
                              "returned_ids": [r.memory_id for r in response.results]})
            for _ in range(repetitions):
                start = time.perf_counter_ns()
                retriever.retrieve(item["query"], top_k=k, scope_type=scope_type, scope_id=scope_id)
                all_latencies.append((time.perf_counter_ns() - start) / 1_000_000)
        scoped_total = 0
        leaked = 0
        for item in QUERIES:
            scope_type, scope_id = item["scope"]
            result = retriever.retrieve(item["query"], top_k=10, scope_type=scope_type, scope_id=scope_id)
            scoped_total += len(result.results)
            leaked += sum(r.scope_type != scope_type or r.scope_id != scope_id for r in result.results)
        ordered = sorted(all_latencies)
        aggregates = {metric: statistics.mean(row[metric] for row in per_query)
                      for metric in ("precision_at_k", "recall_at_k", "mrr", "ndcg_at_k")}
        return {
            "method": "SQLite FTS5 trigram tokenizer with BM25; lower (more negative) score ranks first",
            "dataset_records": len(DATASET), "labelled_queries": len(QUERIES),
            "k": k, "repetitions_per_query": repetitions,
            "metrics_macro_average": aggregates,
            "scope_leakage_rate": leaked / scoped_total if scoped_total else 0.0,
            "scope_leakage_counts": {"leaked": leaked, "returned": scoped_total},
            "latency_ms": {"p50": statistics.median(all_latencies),
                           "p95": ordered[max(0, math.ceil(len(ordered)*0.95)-1)],
                           "mean": statistics.mean(all_latencies),
                           "measurements": len(all_latencies)},
            "per_query": per_query,
            "notes": ["Synthetic, fixed, hand-labelled dataset; not real user data.",
                      "BM25 scores are ranking values, not similarity percentages.",
                      "P@K uses K as denominator even when fewer than K results exist."],
        }


if __name__ == "__main__":
    print(json.dumps(run_evaluation(), ensure_ascii=False, indent=2))
