from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, replace
from pathlib import Path

from dotenv import load_dotenv

from contract_workflow.amendments import amend_contract
from contract_workflow.config import Settings
from contract_workflow.employee_exports import (
    export_dashboard,
    export_review_queue,
    summary,
)
from contract_workflow.exports import export_json, export_reminders
from contract_workflow.jsonutil import loads
from contract_workflow.pipeline import ContractPipeline
from contract_workflow.security import MIME_BY_SUFFIX, safe_error_code
from contract_workflow.storage import ContractStore


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="contract-workflow")
    parser.add_argument("--env-file", default=".env")
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init-db")
    init.add_argument("--db")
    process = commands.add_parser("process")
    process.add_argument("inputs", nargs="+")
    process.add_argument("--recursive", action="store_true")
    process.add_argument("--force", action="store_true")
    process.add_argument("--db")
    review = commands.add_parser("review")
    review.add_argument("document_id")
    review.add_argument("--status", choices=["approved", "rejected"], required=True)
    review.add_argument("--reviewer-id", required=True)
    review.add_argument("--db")
    amend = commands.add_parser("amend")
    amend.add_argument("document_id")
    amend.add_argument("--patch", type=Path, required=True)
    amend.add_argument("--editor-id", required=True)
    amend.add_argument("--db")
    inspect = commands.add_parser("inspect")
    inspect.add_argument("--limit", type=int, default=20)
    inspect.add_argument("--db")
    json_export = commands.add_parser("export-json")
    json_export.add_argument("--output", type=Path, required=True)
    json_export.add_argument("--include-needs-review", action="store_true")
    json_export.add_argument("--db")
    reminder_export = commands.add_parser("export-reminders")
    reminder_export.add_argument("--output", type=Path, required=True)
    reminder_export.add_argument("--include-needs-review", action="store_true")
    reminder_export.add_argument("--db")
    review_export = commands.add_parser("export-review-queue")
    review_export.add_argument("--output", type=Path, required=True)
    review_export.add_argument("--db")
    dashboard_export = commands.add_parser("export-dashboard")
    dashboard_export.add_argument("--output", type=Path, required=True)
    dashboard_export.add_argument("--db")
    status_summary = commands.add_parser("summary")
    status_summary.add_argument("--db")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    load_dotenv(args.env_file, override=False)
    try:
        settings = Settings.from_env()
        if getattr(args, "db", None):
            settings = replace(settings, db_path=Path(args.db))
        store = ContractStore(settings.db_path)
        store.initialize()
        if args.command == "init-db":
            _print({"status": "ready", "database": settings.db_path})
            return 0
        if args.command == "inspect":
            _print({"documents": store.recent(args.limit)})
            return 0
        if args.command == "summary":
            _print({"status": "complete", "summary": summary(store)})
            return 0
        if args.command == "review":
            store.review(args.document_id, args.status, args.reviewer_id)
            _print({"document_id": args.document_id, "review_status": args.status})
            return 0
        if args.command == "amend":
            if not args.patch.is_file() or args.patch.stat().st_size > 1024 * 1024:
                raise ValueError("invalid_amendment_patch_file")
            patch = loads(args.patch.read_text(encoding="utf-8"))
            if not isinstance(patch, dict):
                raise ValueError("amendment_patch_must_be_object")
            record = amend_contract(store, args.document_id, patch, args.editor_id)
            _print({"document_id": args.document_id, "record": record})
            return 0
        if args.command == "export-json":
            count = export_json(store, args.output, args.include_needs_review)
            _print({"status": "complete", "rows": count, "output": args.output})
            return 0
        if args.command == "export-reminders":
            count = export_reminders(
                store, args.output, settings.reminder_days, args.include_needs_review
            )
            _print({"status": "complete", "rows": count, "output": args.output})
            return 0
        if args.command == "export-review-queue":
            count = export_review_queue(store, args.output)
            _print({"status": "complete", "rows": count, "output": args.output})
            return 0
        if args.command == "export-dashboard":
            count = export_dashboard(store, args.output)
            _print({"status": "complete", "rows": count, "output": args.output})
            return 0
        pipeline = ContractPipeline(settings, store)
        failures = 0
        completed = 0
        partial = 0
        for path in _inputs(args.inputs, args.recursive):
            try:
                result = pipeline.process(path, args.force)
                _print(asdict(result))
                completed += result.status == "complete"
                partial += result.status == "partial"
            except Exception as exc:
                failures += 1
                _print(
                    {
                        "source_name": path.name,
                        "status": "failed",
                        "error_code": safe_error_code(exc),
                    }
                )
        _print(
            {
                "batch_summary": {
                    "complete": completed,
                    "partial": partial,
                    "failed": failures,
                    "total": completed + partial + failures,
                }
            }
        )
        return 1 if failures else 0
    except Exception as exc:
        _print({"status": "failed", "error_code": safe_error_code(exc)})
        return 2


def _inputs(values: list[str], recursive: bool) -> list[Path]:
    result: list[Path] = []
    for value in values:
        path = Path(value).expanduser()
        if path.is_file():
            result.append(path)
        elif path.is_dir():
            candidates = path.rglob("*") if recursive else path.glob("*")
            result.extend(
                item
                for item in candidates
                if item.is_file() and item.suffix.lower() in MIME_BY_SUFFIX
            )
        else:
            raise ValueError("input_path_not_found")
    files = sorted(set(result))
    if not files:
        raise ValueError("no_supported_input_files")
    return files


def _print(value: object) -> None:
    print(json.dumps(value, ensure_ascii=False, sort_keys=True, default=str))


if __name__ == "__main__":
    sys.exit(main())
