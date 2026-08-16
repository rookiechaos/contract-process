from __future__ import annotations

from datetime import date
from typing import Any

from contract_workflow.dates import add_months, parse_date, subtract_notice


def calculate_deadlines(record: dict[str, Any], today: date | None = None) -> dict[str, Any]:
    current = today or date.today()
    original_end = parse_date(record.get("end_date"))
    term_end = original_end
    cycles = 0
    period = record.get("renewal_period_months")
    if record.get("auto_renewal") is True and term_end and isinstance(period, int) and period > 0:
        while term_end < current and cycles < 1000:
            term_end = add_months(term_end, period)
            cycles += 1
    notice_deadline = None
    if (
        term_end
        and not record.get("notice_period_business_days")
        and (record.get("notice_period_months") or record.get("notice_period_days"))
    ):
        notice_deadline = subtract_notice(
            term_end,
            record.get("notice_period_months"),
            record.get("notice_period_days"),
        )
    next_actionable = None
    if (
        notice_deadline
        and notice_deadline < current
        and record.get("auto_renewal") is True
        and isinstance(period, int)
        and period > 0
    ):
        candidate_end = term_end
        candidate_deadline = notice_deadline
        extra_cycles = 0
        while candidate_deadline < current and extra_cycles < 1000:
            candidate_end = add_months(candidate_end, period)
            candidate_deadline = subtract_notice(
                candidate_end,
                record.get("notice_period_months"),
                record.get("notice_period_days"),
            )
            extra_cycles += 1
        if candidate_deadline >= current:
            next_actionable = candidate_deadline
    return {
        "current_term_end": term_end.isoformat() if term_end else None,
        "termination_notice_deadline": notice_deadline.isoformat() if notice_deadline else None,
        "next_actionable_notice_deadline": next_actionable.isoformat() if next_actionable else None,
        "renewal_cycles_elapsed": cycles,
        "notice_deadline_status": _status(notice_deadline, current),
    }


def _status(value: date | None, today: date) -> str:
    if value is None:
        return "unknown"
    if value < today:
        return "overdue"
    if value == today:
        return "due_today"
    return "upcoming"
