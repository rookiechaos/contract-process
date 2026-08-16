from __future__ import annotations

import hashlib
import re
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from contract_workflow.jsonutil import dumps, loads
from contract_workflow.models import ExtractedContract


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _valid_operator_id(value: str) -> bool:
    return bool(re.fullmatch(r"[\w.-]{1,80}", value, re.UNICODE))


class ContractStore:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA busy_timeout=30000")
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def initialize(self) -> None:
        with self.connect() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY,
                    source_name TEXT NOT NULL,
                    source_sha256 TEXT NOT NULL UNIQUE,
                    mime_type TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL CHECK(size_bytes > 0),
                    page_count INTEGER NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('pending','complete','partial','failed')),
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS processing_runs (
                    id TEXT PRIMARY KEY,
                    document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                    status TEXT NOT NULL CHECK(status IN ('pending','complete','partial','failed')),
                    error_code TEXT,
                    is_current INTEGER NOT NULL DEFAULT 1 CHECK(is_current IN (0,1)),
                    started_at TEXT NOT NULL,
                    completed_at TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_runs_document ON processing_runs(document_id);
                CREATE TABLE IF NOT EXISTS document_pages (
                    id TEXT PRIMARY KEY,
                    document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                    page_number INTEGER NOT NULL,
                    text TEXT,
                    text_sha256 TEXT NOT NULL,
                    method TEXT NOT NULL,
                    warnings_json TEXT NOT NULL,
                    UNIQUE(document_id,page_number)
                );
                CREATE TABLE IF NOT EXISTS contract_records (
                    id TEXT PRIMARY KEY,
                    document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                    run_id TEXT NOT NULL REFERENCES processing_runs(id) ON DELETE CASCADE,
                    data_json TEXT NOT NULL,
                    review_status TEXT NOT NULL
                        CHECK(review_status IN ('needs_review','approved','rejected')),
                    reviewer_id TEXT,
                    reviewed_at TEXT,
                    created_at TEXT NOT NULL,
                    UNIQUE(run_id)
                );
                CREATE INDEX IF NOT EXISTS idx_contract_review ON contract_records(review_status);
                CREATE TABLE IF NOT EXISTS record_amendments (
                    id TEXT PRIMARY KEY,
                    record_id TEXT NOT NULL REFERENCES contract_records(id) ON DELETE CASCADE,
                    editor_id TEXT NOT NULL,
                    patch_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )

    def current_by_hash(self, source_sha256: str) -> dict[str, Any] | None:
        with self.connect() as db:
            row = db.execute(
                """SELECT d.id document_id,d.source_name,d.status,r.data_json
                   FROM documents d
                   LEFT JOIN processing_runs p ON p.document_id=d.id AND p.is_current=1
                   LEFT JOIN contract_records r ON r.run_id=p.id
                   WHERE d.source_sha256=?""",
                (source_sha256,),
            ).fetchone()
        if not row:
            return None
        result = dict(row)
        raw = result.pop("data_json")
        result["data"] = loads(raw) if raw else None
        return result

    def begin_document(self, document: ExtractedContract, force: bool) -> tuple[str, bool]:
        now = _now()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT id FROM documents WHERE source_sha256=?", (document.source_sha256,)
            ).fetchone()
            if row and not force:
                return str(row["id"]), True
            if row:
                document_id = str(row["id"])
                db.execute("DELETE FROM document_pages WHERE document_id=?", (document_id,))
                db.execute(
                    """UPDATE documents SET source_name=?,mime_type=?,size_bytes=?,page_count=?,
                       status='pending',updated_at=? WHERE id=?""",
                    (
                        document.source_name,
                        document.mime_type,
                        document.size_bytes,
                        len(document.pages),
                        now,
                        document_id,
                    ),
                )
                return document_id, False
            document_id = str(uuid.uuid4())
            db.execute(
                """INSERT INTO documents
                   (id,source_name,source_sha256,mime_type,size_bytes,page_count,status,created_at,updated_at)
                   VALUES (?,?,?,?,?,?,'pending',?,?)""",
                (
                    document_id,
                    document.source_name,
                    document.source_sha256,
                    document.mime_type,
                    document.size_bytes,
                    len(document.pages),
                    now,
                    now,
                ),
            )
            return document_id, False

    def begin_run(self, document_id: str) -> str:
        run_id = str(uuid.uuid4())
        with self.connect() as db:
            db.execute(
                "UPDATE processing_runs SET is_current=0 WHERE document_id=?", (document_id,)
            )
            db.execute(
                """INSERT INTO processing_runs(id,document_id,status,is_current,started_at)
                   VALUES (?,?,'pending',1,?)""",
                (run_id, document_id, _now()),
            )
        return run_id

    def save_pages(self, document_id: str, document: ExtractedContract, store_text: bool) -> None:
        with self.connect() as db:
            for page in document.pages:
                db.execute(
                    """INSERT INTO document_pages
                       (id,document_id,page_number,text,text_sha256,method,warnings_json)
                       VALUES (?,?,?,?,?,?,?)""",
                    (
                        str(uuid.uuid4()),
                        document_id,
                        page.number,
                        page.text if store_text else None,
                        hashlib.sha256(page.text.encode()).hexdigest(),
                        page.method,
                        dumps(page.warnings),
                    ),
                )

    def save_record(self, document_id: str, run_id: str, record: dict[str, Any]) -> None:
        with self.connect() as db:
            db.execute(
                """INSERT INTO contract_records
                   (id,document_id,run_id,data_json,review_status,created_at)
                   VALUES (?,?,?,?,?,?)""",
                (
                    str(uuid.uuid4()),
                    document_id,
                    run_id,
                    dumps(record),
                    record["review_status"],
                    _now(),
                ),
            )

    def finish(
        self, document_id: str, run_id: str, status: str, error_code: str | None = None
    ) -> None:
        now = _now()
        with self.connect() as db:
            db.execute(
                "UPDATE processing_runs SET status=?,error_code=?,completed_at=? WHERE id=?",
                (status, error_code, now, run_id),
            )
            db.execute(
                "UPDATE documents SET status=?,updated_at=? WHERE id=?", (status, now, document_id)
            )

    def review(self, document_id: str, status: str, reviewer_id: str) -> None:
        if status not in {"approved", "rejected"}:
            raise ValueError("invalid_review_status")
        if not _valid_operator_id(reviewer_id):
            raise ValueError("invalid_reviewer_id")
        document_id = self.resolve_document(document_id)
        with self.connect() as db:
            row = db.execute(
                """SELECT r.id,r.data_json FROM contract_records r
                   JOIN processing_runs p ON p.id=r.run_id
                   WHERE r.document_id=? AND p.is_current=1""",
                (document_id,),
            ).fetchone()
            if not row:
                raise ValueError("current_contract_record_not_found")
            data = loads(row["data_json"])
            if status == "approved" and any(
                str(code).startswith("error:") for code in data["validation_codes"]
            ):
                raise ValueError("record_has_validation_errors")
            data["review_status"] = status
            db.execute(
                """UPDATE contract_records
                   SET data_json=?,review_status=?,reviewer_id=?,reviewed_at=?
                   WHERE id=?""",
                (dumps(data), status, reviewer_id, _now(), row["id"]),
            )

    def current_record(self, document_id: str) -> tuple[str, dict[str, Any]]:
        document_id = self.resolve_document(document_id)
        with self.connect() as db:
            row = db.execute(
                """SELECT r.id,r.data_json FROM contract_records r
                   JOIN processing_runs p ON p.id=r.run_id
                   WHERE r.document_id=? AND p.is_current=1""",
                (document_id,),
            ).fetchone()
        if not row:
            raise ValueError("current_contract_record_not_found")
        return str(row["id"]), loads(row["data_json"])

    def save_amendment(
        self,
        record_id: str,
        record: dict[str, Any],
        patch: dict[str, Any],
        editor_id: str,
    ) -> None:
        if not _valid_operator_id(editor_id):
            raise ValueError("invalid_editor_id")
        with self.connect() as db:
            cursor = db.execute(
                """UPDATE contract_records SET data_json=?,review_status='needs_review',
                   reviewer_id=NULL,reviewed_at=NULL WHERE id=?""",
                (dumps(record), record_id),
            )
            if cursor.rowcount != 1:
                raise ValueError("current_contract_record_not_found")
            db.execute(
                """INSERT INTO record_amendments(id,record_id,editor_id,patch_json,created_at)
                   VALUES (?,?,?,?,?)""",
                (str(uuid.uuid4()), record_id, editor_id, dumps(patch), _now()),
            )

    def records(self, include_needs_review: bool = False) -> list[dict[str, Any]]:
        states = ("approved", "needs_review") if include_needs_review else ("approved",)
        return self._records(states)

    def all_records(self) -> list[dict[str, Any]]:
        return self._records(("needs_review", "approved", "rejected"))

    def _records(self, states: tuple[str, ...]) -> list[dict[str, Any]]:
        placeholders = ",".join("?" for _ in states)
        with self.connect() as db:
            rows = db.execute(
                f"""SELECT d.id document_id,d.source_name,d.source_sha256,
                           r.data_json,r.review_status
                    FROM contract_records r JOIN documents d ON d.id=r.document_id
                    JOIN processing_runs p ON p.id=r.run_id
                    WHERE p.is_current=1 AND r.review_status IN ({placeholders})
                    ORDER BY r.created_at""",
                states,
            ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            data = loads(item.pop("data_json"))
            item.update(data)
            item["review_status"] = row["review_status"]
            result.append(item)
        return result

    def resolve_document(self, identifier: str) -> str:
        value = identifier.strip()
        if not value or len(value) > 255:
            raise ValueError("invalid_document_identifier")
        with self.connect() as db:
            rows = db.execute(
                "SELECT id FROM documents WHERE id=? OR source_name=? ORDER BY updated_at DESC",
                (value, value),
            ).fetchall()
        if not rows:
            raise ValueError("document_not_found")
        if len(rows) > 1:
            raise ValueError("document_name_ambiguous_use_id")
        return str(rows[0]["id"])

    def recent(self, limit: int) -> list[dict[str, Any]]:
        with self.connect() as db:
            rows = db.execute(
                """SELECT d.id,d.source_name,d.status,d.page_count,d.updated_at,r.review_status
                   FROM documents d
                   LEFT JOIN processing_runs p
                     ON p.document_id=d.id AND p.is_current=1
                   LEFT JOIN contract_records r ON r.run_id=p.id
                   ORDER BY d.updated_at DESC LIMIT ?""",
                (max(1, min(limit, 100)),),
            ).fetchall()
        return [dict(row) for row in rows]
