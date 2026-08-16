from __future__ import annotations

from typing import Any

from contract_workflow.dates import parse_date
from contract_workflow.security import normalize_text


def normalize_and_validate(raw: dict[str, Any]) -> dict[str, Any]:
    codes = [str(code) for code in raw.get("parser_codes", []) if isinstance(code, str)]
    start = parse_date(raw.get("start_date"))
    end = parse_date(raw.get("end_date"))
    effective = parse_date(raw.get("effective_date"))
    parties = _parties(raw.get("parties"))
    record = {
        "title": _text(raw.get("title"), 200),
        "contract_type": raw.get("contract_type")
        if raw.get("contract_type")
        in {"nda", "services", "employment", "lease", "sales", "terms", "other"}
        else "other",
        "parties": parties,
        "effective_date": effective.isoformat() if effective else None,
        "start_date": start.isoformat() if start else None,
        "end_date": end.isoformat() if end else None,
        "term_type": raw.get("term_type")
        if raw.get("term_type") in {"fixed", "indefinite", "unknown"}
        else "unknown",
        "auto_renewal": raw.get("auto_renewal")
        if isinstance(raw.get("auto_renewal"), bool)
        else None,
        "renewal_period_months": _bounded_int(raw.get("renewal_period_months"), 1, 120),
        "notice_period_months": _bounded_int(raw.get("notice_period_months"), 1, 120),
        "notice_period_days": _bounded_int(raw.get("notice_period_days"), 1, 3650),
        "notice_period_business_days": _bounded_int(
            raw.get("notice_period_business_days"), 1, 3650
        ),
        "deadline_items": _deadline_items(raw.get("deadline_items")),
        "governing_law": _text(raw.get("governing_law"), 80),
        "jurisdiction": _text(raw.get("jurisdiction"), 100),
    }
    if len(parties) < 2:
        codes.append("error:missing_contract_parties")
    if not record["start_date"] and not record["effective_date"]:
        codes.append("warning:missing_start_or_effective_date")
    if record["term_type"] == "fixed" and not record["end_date"]:
        codes.append("error:fixed_term_missing_end_date")
    if start and end and end < start:
        codes.append("error:end_date_before_start_date")
    if record["auto_renewal"] is None:
        codes.append("warning:auto_renewal_unclear")
    if record["auto_renewal"] is True:
        if not record["renewal_period_months"]:
            codes.append("error:auto_renewal_period_unclear")
        if (
            not record["notice_period_months"]
            and not record["notice_period_days"]
            and not record["notice_period_business_days"]
        ):
            codes.append("error:termination_notice_period_unclear")
    if record["notice_period_business_days"]:
        codes.append("warning:business_day_deadline_requires_calendar_review")
    record["parser_codes"] = sorted(
        {str(code) for code in raw.get("parser_codes", []) if isinstance(code, str)}
    )
    record["validation_codes"] = sorted(set(codes))
    record["review_status"] = "needs_review"
    return record


def _parties(value: object) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    result: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for item in value[:10]:
        if not isinstance(item, dict):
            continue
        role = _text(item.get("role"), 40)
        name = _text(item.get("name"), 200)
        if role and name and (role, name) not in seen:
            seen.add((role, name))
            result.append({"role": role, "name": name})
    return result


def _text(value: object, limit: int) -> str | None:
    if value is None:
        return None
    text, _ = normalize_text(str(value))
    text = text.strip()
    return text[:limit] if text else None


def _bounded_int(value: object, minimum: int, maximum: int) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if minimum <= value <= maximum else None


def _deadline_items(value: object) -> list[dict[str, int | str | None]]:
    if not isinstance(value, list):
        return []
    result: list[dict[str, int | str | None]] = []
    for item in value[:50]:
        if not isinstance(item, dict):
            continue
        kind = item.get("kind")
        if kind not in {"renewal_refusal", "termination_notice"}:
            continue
        result.append(
            {
                "kind": kind,
                "months": _bounded_int(item.get("months"), 1, 120),
                "days": _bounded_int(item.get("days"), 1, 3650),
                "business_days": _bounded_int(item.get("business_days"), 1, 3650),
                "clause_index": _bounded_int(item.get("clause_index"), 0, 100_000),
            }
        )
    return result
