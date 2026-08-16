from __future__ import annotations

from pathlib import Path

from contract_workflow.config import Settings
from contract_workflow.deadlines import calculate_deadlines
from contract_workflow.extractors import extract_contract
from contract_workflow.models import ProcessingResult
from contract_workflow.parser import parse_contract
from contract_workflow.risks import analyze_risks
from contract_workflow.security import (
    bounded,
    file_sha256,
    normalize_text,
    safe_error_code,
    validate_input,
)
from contract_workflow.storage import ContractStore
from contract_workflow.validation import normalize_and_validate


class ContractPipeline:
    def __init__(self, settings: Settings, store: ContractStore):
        self.settings = settings
        self.store = store

    def process(self, source: Path, force: bool = False) -> ProcessingResult:
        path, mime_type, size_bytes = validate_input(source, self.settings.max_file_bytes)
        source_hash = file_sha256(path)
        existing = self.store.current_by_hash(source_hash)
        retry_failed = existing is not None and existing.get("status") == "failed"
        if existing and not force and not retry_failed:
            data = existing.get("data") or {}
            return _result(
                existing["document_id"], existing["source_name"], existing["status"], data, True
            )

        document = extract_contract(
            path, source_hash, mime_type, size_bytes, self.settings.max_pages
        )
        document_id, duplicate = self.store.begin_document(document, force or retry_failed)
        if duplicate:
            raise RuntimeError("deduplication_race")
        run_id = self.store.begin_run(document_id)
        status = "complete"
        try:
            for page in document.pages:
                page.text, changed = normalize_text(page.text)
                if changed:
                    page.warnings.append("text_normalized")
                page.text, truncated = bounded(page.text, self.settings.max_page_chars)
                if truncated:
                    page.warnings.append("page_text_truncated")
                    status = "partial"
            self.store.save_pages(document_id, document, self.settings.store_page_text)
            text, truncated = bounded(document.text, self.settings.max_document_chars)
            if truncated:
                status = "partial"
            raw = parse_contract(text)
            if not text:
                raw.setdefault("parser_codes", []).append("error:no_extractable_text_ocr_required")
                status = "partial"
            elif len("".join(text.split())) < 100:
                raw.setdefault("parser_codes", []).append("error:insufficient_contract_text")
                status = "partial"
            record = normalize_and_validate(raw)
            record.update(calculate_deadlines(record))
            if record["notice_deadline_status"] == "overdue":
                record["validation_codes"].append("warning:termination_notice_deadline_overdue")
                record["validation_codes"] = sorted(set(record["validation_codes"]))
            record["risk_items"] = analyze_risks(text, record)
            self.store.save_record(document_id, run_id, record)
            self.store.finish(document_id, run_id, status)
        except Exception as exc:
            self.store.finish(document_id, run_id, "failed", safe_error_code(exc))
            raise
        return _result(document_id, document.source_name, status, record, False)


def _result(
    document_id: str,
    source_name: str,
    status: str,
    record: dict,
    duplicate: bool,
) -> ProcessingResult:
    summary = {
        "title": record.get("title"),
        "parties": record.get("parties", []),
        "start_date": record.get("start_date"),
        "end_date": record.get("end_date"),
        "auto_renewal": record.get("auto_renewal"),
        "termination_notice_deadline": record.get("termination_notice_deadline"),
        "next_actionable_notice_deadline": record.get("next_actionable_notice_deadline"),
        "risk_items": record.get("risk_items", []),
    }
    return ProcessingResult(
        document_id=str(document_id),
        source_name=str(source_name),
        status=status,  # type: ignore[arg-type]
        review_status=record.get("review_status", "needs_review"),
        validation_codes=list(record.get("validation_codes", [])),
        summary=summary,
        duplicate=duplicate,
    )
