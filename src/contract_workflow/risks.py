from __future__ import annotations

import re
from typing import Any


def analyze_risks(text: str, record: dict[str, Any]) -> list[dict[str, str]]:
    risks: list[dict[str, str]] = []
    if len(record["parties"]) < 2:
        _add(risks, "parties_incomplete", "high", "Contract parties require confirmation")
    if record["term_type"] == "unknown":
        _add(risks, "term_unclear", "high", "Contract term could not be determined")
    if record["auto_renewal"] is True:
        _add(risks, "automatic_renewal", "medium", "Automatic renewal requires deadline tracking")
        if (
            not record["notice_period_months"]
            and not record["notice_period_days"]
            and not record.get("notice_period_business_days")
        ):
            _add(
                risks, "renewal_notice_unclear", "high", "Renewal refusal notice period is unclear"
            )
    if record.get("notice_period_business_days"):
        _add(
            risks,
            "business_day_calendar_required",
            "medium",
            "Business-day deadline requires an approved holiday calendar",
        )
    if len(record.get("deadline_items", [])) > 1:
        _add(
            risks,
            "multiple_notice_obligations",
            "medium",
            "Multiple renewal or termination notice windows require separate tracking",
        )
    if re.search(r"(?:甲|乙)はいつでも.*解除|一方的に.*変更|当社は.*変更できる", text, re.S):
        _add(risks, "unilateral_right", "high", "One-sided termination or amendment right detected")
    if re.search(r"(?:一切|全て|すべて)の損害.*(?:賠償|責任)", text, re.S) and not re.search(
        r"賠償.*(?:上限|限度)|責任.*(?:上限|限度)", text, re.S
    ):
        _add(risks, "uncapped_liability", "high", "Potentially unlimited liability detected")
    if re.search(r"著作権|知的財産", text) and re.search(
        r"(?:全て|一切).*?(?:帰属|譲渡)", text, re.S
    ):
        _add(risks, "broad_ip_transfer", "high", "Broad intellectual-property transfer detected")
    if re.search(r"競業避止|競合.*(?:禁止|行わない)", text):
        _add(risks, "non_compete", "medium", "Non-compete obligation detected")
    if re.search(r"再委託.*(?:自由|承諾を要しない|できる)", text):
        _add(
            risks, "unrestricted_subcontracting", "medium", "Subcontracting may not require consent"
        )
    if re.search(r"秘密保持|機密保持", text) and not re.search(
        r"秘密保持.*(?:期間|年間|終了後)", text, re.S
    ):
        _add(
            risks,
            "confidentiality_duration_unclear",
            "medium",
            "Confidentiality duration is unclear",
        )
    if not record["governing_law"]:
        _add(risks, "governing_law_missing", "low", "Governing law was not identified")
    if not record["jurisdiction"]:
        _add(risks, "jurisdiction_missing", "low", "Exclusive jurisdiction was not identified")
    if not re.search(r"反社会的勢力|暴力団排除", text):
        _add(
            risks, "antisocial_forces_clause_missing", "low", "Anti-social-forces clause not found"
        )
    return risks


def _add(result: list[dict[str, str]], code: str, severity: str, title: str) -> None:
    result.append({"code": code, "severity": severity, "title": title})
