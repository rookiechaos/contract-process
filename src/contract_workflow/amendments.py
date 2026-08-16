from __future__ import annotations

from typing import Any

from contract_workflow.deadlines import calculate_deadlines
from contract_workflow.storage import ContractStore
from contract_workflow.validation import normalize_and_validate

_ALLOWED = {
    "title",
    "contract_type",
    "parties",
    "effective_date",
    "start_date",
    "end_date",
    "term_type",
    "auto_renewal",
    "renewal_period_months",
    "notice_period_months",
    "notice_period_days",
    "notice_period_business_days",
    "deadline_items",
    "governing_law",
    "jurisdiction",
    "risk_items",
}


def amend_contract(
    store: ContractStore,
    document_id: str,
    patch: dict[str, Any],
    editor_id: str,
) -> dict[str, Any]:
    unknown = set(patch) - _ALLOWED
    if unknown:
        raise ValueError("amendment_contains_unknown_fields")
    if not patch:
        raise ValueError("amendment_patch_empty")
    record_id, current = store.current_record(document_id)
    raw = {key: current.get(key) for key in _ALLOWED if key != "risk_items"}
    raw.update({key: value for key, value in patch.items() if key != "risk_items"})
    raw["parser_codes"] = current.get("parser_codes", [])
    updated = normalize_and_validate(raw)
    updated.update(calculate_deadlines(updated))
    risks = patch.get("risk_items", current.get("risk_items", []))
    updated["risk_items"] = _risks(risks)
    updated["validation_codes"] = sorted(
        set(updated["validation_codes"] + ["warning:record_manually_amended"])
    )
    updated["review_status"] = "needs_review"
    store.save_amendment(record_id, updated, patch, editor_id)
    return updated


def _risks(value: object) -> list[dict[str, str]]:
    if not isinstance(value, list):
        raise ValueError("risk_items_must_be_array")
    result: list[dict[str, str]] = []
    for item in value[:100]:
        if not isinstance(item, dict):
            raise ValueError("risk_item_must_be_object")
        code = str(item.get("code", "")).strip()[:80]
        severity = str(item.get("severity", "")).strip()
        title = str(item.get("title", "")).strip()[:300]
        if not code or severity not in {"low", "medium", "high"} or not title:
            raise ValueError("risk_item_invalid")
        result.append({"code": code, "severity": severity, "title": title})
    return result
