"""SQLite source index and local run journal. No cloud services required."""

import hashlib
import json
import re
import sqlite3
import time
from contextlib import contextmanager
from functools import wraps
from inspect import signature
from pathlib import Path
from typing import Any

from planning.models import Citation


@contextmanager
def operation_lock(runtime: Path) -> Any:
    """Serialize commands that write to the same runtime."""
    runtime.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(runtime / "operation-lock.sqlite3", timeout=0)
    try:
        try:
            connection.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError as exc:
            raise RuntimeError(
                "Another live operation is already running in this runtime directory"
            ) from exc
        yield
    finally:
        connection.close()


def exclusive_runtime(function: Any) -> Any:
    """Hold the runtime's process lock for a live CLI command."""

    @wraps(function)
    def wrapped(*args: Any, **kwargs: Any) -> Any:
        bound = signature(function).bind(*args, **kwargs)
        bound.apply_defaults()
        with operation_lock(bound.arguments["runtime"]):
            return function(*args, **kwargs)

    return wrapped


def digest(value: str) -> str:
    """Return a stable fingerprint for source and configuration identity."""
    return hashlib.sha256(value.encode()).hexdigest()


def normalise(value: str) -> str:
    """Normalise whitespace and case for exact-excerpt validation."""
    return " ".join(value.split()).casefold()


class Store:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA busy_timeout=5000")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS documents (
                id TEXT PRIMARY KEY, kind TEXT NOT NULL, case_id TEXT,
                path TEXT NOT NULL, sha TEXT NOT NULL, page_count INTEGER NOT NULL,
                active INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS pages (
                source_id TEXT PRIMARY KEY, document_id TEXT NOT NULL,
                page INTEGER NOT NULL, text TEXT NOT NULL
            );
            CREATE VIRTUAL TABLE IF NOT EXISTS page_search USING fts5(source_id UNINDEXED, text);
            CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS runs (
                id TEXT PRIMARY KEY, case_id TEXT, strategy TEXT NOT NULL,
                status TEXT NOT NULL, started REAL NOT NULL, finished REAL,
                config TEXT NOT NULL, result TEXT, error TEXT
            );
            CREATE TABLE IF NOT EXISTS calls (
                id TEXT PRIMARY KEY, run_id TEXT NOT NULL, stage TEXT NOT NULL,
                model TEXT NOT NULL, started REAL NOT NULL, elapsed REAL NOT NULL,
                request TEXT NOT NULL, response TEXT, usage TEXT,
                cost REAL NOT NULL, cost_kind TEXT NOT NULL, error TEXT
            );
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY, run_id TEXT NOT NULL, timestamp REAL NOT NULL,
                stage TEXT NOT NULL, data TEXT NOT NULL
            );
        """)

    def put_document(
        self,
        document_id: Any,
        kind: Any,
        case_id: Any,
        path: Any,
        sha: Any,
        page_count: Any,
    ) -> None:
        """Register a source version and invalidate stale indexed content."""
        old = self.db.execute(
            "SELECT sha FROM documents WHERE id=?", (document_id,)
        ).fetchone()
        if old and old["sha"] != sha:
            ids = [
                row[0]
                for row in self.db.execute(
                    "SELECT source_id FROM pages WHERE document_id=?", (document_id,)
                )
            ]
            self.db.executemany(
                "DELETE FROM page_search WHERE source_id=?", [(value,) for value in ids]
            )
            self.db.execute("DELETE FROM pages WHERE document_id=?", (document_id,))
        self.db.execute(
            "UPDATE documents SET active=0 WHERE path=? AND id<>?", (path, document_id)
        )
        self.db.execute(
            "INSERT OR REPLACE INTO documents VALUES (?,?,?,?,?,?,1)",
            (document_id, kind, case_id, path, sha, page_count),
        )
        self.db.commit()

    def put_page(self, document_id: str, page: int, text: str) -> None:
        """Index a source page without discarding empty or scanned pages."""
        source_id = f"{document_id}:p{page}"
        self.db.execute(
            "INSERT OR REPLACE INTO pages VALUES (?,?,?,?)",
            (source_id, document_id, page, text),
        )
        self.db.execute("DELETE FROM page_search WHERE source_id=?", (source_id,))
        self.db.execute("INSERT INTO page_search VALUES (?,?)", (source_id, text))
        self.db.commit()

    def documents(self, *, kind: Any = None, case_id: Any = None) -> Any:
        """List active source documents within an optional scope."""
        query, params = "SELECT * FROM documents WHERE active=1", []
        if kind:
            query += " AND kind=?"
            params.append(kind)
        if case_id is not None:
            query += " AND case_id=?"
            params.append(case_id)
        return [dict(row) for row in self.db.execute(query + " ORDER BY path", params)]

    def document_pages(self, document_id: Any) -> Any:
        """Return all indexed pages in physical PDF order."""
        return [
            dict(row)
            for row in self.db.execute(
                "SELECT * FROM pages WHERE document_id=? ORDER BY page", (document_id,)
            )
        ]

    def search(
        self, query: str, *, case_id: Any = None, policies: Any = False, limit: Any = 8
    ) -> Any:
        """Search only policies or the active case, using parameterised full-text queries."""
        terms = re.findall(r"\w+", query, flags=re.UNICODE)[:16]
        if not terms:
            return []
        expression = " OR ".join('"' + term + '"' for term in terms)
        clause = "d.kind='policy'" if policies else "d.kind='case' AND d.case_id=?"
        params = (
            [expression] + ([] if policies else [case_id]) + [min(max(limit, 1), 20)]
        )
        rows = self.db.execute(
            f"""
            SELECT p.source_id, d.path, p.page, p.text, bm25(page_search) AS rank
            FROM page_search JOIN pages p ON p.source_id=page_search.source_id
            JOIN documents d ON d.id=p.document_id
            WHERE page_search MATCH ? AND d.active=1 AND {clause}
            ORDER BY rank LIMIT ?
        """,
            params,
        )
        return [{**dict(row), "text": row["text"][:3000]} for row in rows]

    def read_pages(
        self, source_ids: list[str], *, case_id: str, include_inactive: Any = False
    ) -> Any:
        """Resolve page anchors while enforcing the case and policy boundary."""
        results = []
        for source_id in source_ids:
            row = self.db.execute(
                """
                SELECT p.*, d.path, d.kind, d.case_id, d.sha, d.active FROM pages p
                JOIN documents d ON d.id=p.document_id WHERE p.source_id=?
            """,
                (source_id,),
            ).fetchone()
            if (
                row is None
                or (not include_inactive and not row["active"])
                or (row["kind"] != "policy" and row["case_id"] != case_id)
            ):
                raise ValueError(
                    f"Source {source_id} is missing or outside the active case/policy scope"
                )
            results.append(dict(row))
        return results

    def check_citation(
        self, citation: Citation, case_id: str, visual_sources: Any = ()
    ) -> Any:
        """Check source ownership and exact excerpts separately from semantic entailment."""
        try:
            page = self.read_pages([citation.source_id], case_id=case_id)[0]
        except ValueError:
            return "outside_scope"
        if citation.visual:
            if (
                page["kind"] == "fixture"
                or Path(page["path"]).suffix.casefold() == ".xml"
            ):
                return "visual_not_inspected"
            return (
                "visual_checked"
                if citation.source_id in visual_sources
                else "visual_not_inspected"
            )
        if not citation.quote.strip():
            return "missing_quote"
        return (
            "valid"
            if normalise(citation.quote) in normalise(page["text"])
            else "quote_mismatch"
        )

    def cached(self, key: Any) -> Any:
        """Read a version-keyed reusable result."""
        row = self.db.execute("SELECT value FROM cache WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def save_distillations(self, case_id: str, documents: list[dict[str, Any]]) -> None:
        """Commit a complete renewed document batch and its history atomically."""
        with self.db:
            for document in documents:
                key = "lean:document:" + digest(
                    case_id + document["document_id"] + document["source_sha"]
                )
                prior = self.cached(key)
                for version in [prior, document]:
                    if version:
                        history = "lean:document-history:" + digest(
                            case_id + json.dumps(version, sort_keys=True)
                        )
                        self.db.execute(
                            "INSERT OR REPLACE INTO cache VALUES (?,?)",
                            (history, json.dumps(version)),
                        )
                self.db.execute(
                    "INSERT OR REPLACE INTO cache VALUES (?,?)",
                    (key, json.dumps(document)),
                )

    def distillation(self, case_id: str, document_id: str, source_sha: str) -> Any:
        """Read only a specifically identified case/document/source revision."""
        return self.cached(
            "lean:document:" + digest(case_id + document_id + source_sha)
        )

    def cache(self, key: Any, value: Any) -> None:
        """Persist a reusable result with its explicit version key."""
        self.db.execute(
            "INSERT OR REPLACE INTO cache VALUES (?,?)", (key, json.dumps(value))
        )
        self.db.commit()

    def start_run(self, run_id: Any, case_id: Any, strategy: Any, config: Any) -> None:
        """Record the immutable configuration before a run starts."""
        self.db.execute(
            "INSERT INTO runs VALUES (?,?,?,?,?,?,?,NULL,NULL)",
            (
                run_id,
                case_id,
                strategy,
                "running",
                time.time(),
                None,
                json.dumps(config),
            ),
        )
        self.db.commit()

    def finish_run(
        self, run_id: Any, status: Any, result: Any = None, error: Any = None
    ) -> None:
        """Persist completion or failure without losing earlier trace records."""
        self.db.execute(
            "UPDATE runs SET status=?, finished=?, result=?, error=? WHERE id=?",
            (
                status,
                time.time(),
                json.dumps(result) if result is not None else None,
                error,
                run_id,
            ),
        )
        self.db.commit()

    def event(self, run_id: Any, stage: Any, data: Any) -> None:
        """Append a structured local workflow event."""
        self.db.execute(
            "INSERT INTO events(run_id,timestamp,stage,data) VALUES (?,?,?,?)",
            (run_id, time.time(), stage, json.dumps(data)),
        )
        self.db.commit()

    def call(self, **values: Any) -> None:
        """Persist one model request, response, usage record and accounted cost."""
        keys = [
            "id",
            "run_id",
            "stage",
            "model",
            "started",
            "elapsed",
            "request",
            "response",
            "usage",
            "cost",
            "cost_kind",
            "error",
        ]
        self.db.execute(
            "INSERT INTO calls VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            [values.get(key) for key in keys],
        )
        self.db.commit()

    def call_metrics(self, run_id: Any, stage: str | None = None) -> Any:
        """Aggregate paid attempts, including failures and uncertain charges."""
        query, params = "SELECT * FROM calls WHERE run_id=?", [run_id]
        if stage is not None:
            query += " AND stage=?"
            params.append(stage)
        rows = list(self.db.execute(query, params))
        usages = [json.loads(row["usage"] or "{}") for row in rows]
        return {
            "llm_calls": len(rows),
            "failed_calls": sum(bool(row["error"]) for row in rows),
            "input_tokens": sum(item.get("prompt_tokens", 0) for item in usages),
            "output_tokens": sum(item.get("completion_tokens", 0) for item in usages),
            "cached_tokens": sum(
                (item.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
                for item in usages
            ),
            "reasoning_tokens": sum(
                (item.get("completion_tokens_details") or {}).get("reasoning_tokens")
                or 0
                for item in usages
            ),
            "reported_cost_usd": sum(
                row["cost"] for row in rows if row["cost_kind"] == "reported"
            ),
            "estimated_cost_usd": sum(
                row["cost"] for row in rows if row["cost_kind"] == "estimated"
            ),
            "unreconciled_cost_usd": sum(
                row["cost"] for row in rows if row["cost_kind"] == "reserved_unknown"
            ),
            "cost_usd": sum(row["cost"] for row in rows),
            "llm_seconds": sum(row["elapsed"] for row in rows),
        }
