from __future__ import annotations

import csv
from datetime import timedelta
from pathlib import Path

from contract_workflow.dates import parse_date
from contract_workflow.deadlines import calculate_deadlines
from contract_workflow.jsonutil import dumps
from contract_workflow.storage import ContractStore


def export_json(store: ContractStore, output: Path, include_needs_review: bool) -> int:
    rows = store.records(include_needs_review)
    for row in rows:
        row.update(calculate_deadlines(row))
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(dumps({"contracts": rows}), encoding="utf-8")
    return len(rows)


def export_reminders(
    store: ContractStore,
    output: Path,
    reminder_days: tuple[int, ...],
    include_needs_review: bool,
) -> int:
    reminders: list[dict[str, object]] = []
    for row in store.records(include_needs_review):
        row.update(calculate_deadlines(row))
        for event_type, key in (
            ("termination_notice", "termination_notice_deadline"),
            ("next_actionable_notice", "next_actionable_notice_deadline"),
            ("contract_end", "current_term_end"),
        ):
            event_date = parse_date(row.get(key))
            if not event_date:
                continue
            for days in reminder_days:
                reminders.append(
                    {
                        "document_id": row["document_id"],
                        "source_name": row["source_name"],
                        "title": row.get("title"),
                        "event_type": event_type,
                        "event_date": event_date.isoformat(),
                        "reminder_date": (event_date - timedelta(days=days)).isoformat(),
                        "days_before": days,
                        "review_status": row["review_status"],
                    }
                )
    output.parent.mkdir(parents=True, exist_ok=True)
    columns = (
        "document_id",
        "source_name",
        "title",
        "event_type",
        "event_date",
        "reminder_date",
        "days_before",
        "review_status",
    )
    with output.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for row in reminders:
            writer.writerow({key: _safe(row.get(key)) for key in columns})
    return len(reminders)


def _safe(value: object) -> object:
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value
