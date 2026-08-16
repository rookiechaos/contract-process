from __future__ import annotations

import re
from datetime import date
from typing import Any

from contract_workflow.dates import find_dates, normalized, parse_date, parse_japanese_number

_ROLE_LINE = re.compile(
    r"^(甲|乙|丙|委託者|受託者|発注者|受注者|開示者|受領者|貸主|借主|売主|買主)"
    r"(?:[（(][^）)]{1,20}[）)])?\s*[:：]\s*(.{2,200})$",
    re.MULTILINE,
)
_DEFINED_ROLE = re.compile(
    r"(.{2,160}?)[（(]\s*以下\s*[「『\"]?(甲|乙|丙|委託者|受託者|発注者|受注者|"
    r"開示者|受領者|貸主|借主|売主|買主)"
    r"[」』\"]?\s*(?:という|と称する)?[。．\s]*[）)]"
)
_TITLE = re.compile(r"([^\n]{0,80}(?:契約書|覚書|合意書|NDA|Agreement|Contract))", re.I)
_AUTO_RENEW = re.compile(
    r"(?:期間満了|契約満了)[\s\S]{0,220}?(?:申し出|通知|意思表示)[\s\S]{0,180}?"
    r"(?:ない|なかった)[\s\S]{0,120}?(?:更新|延長)|自動(?:的に)?更新",
    re.I,
)
_NO_AUTO_RENEW = re.compile(r"自動更新(?:は|を)?(?:しない|行わない)|更新しないものとする", re.I)
_INDEFINITE = re.compile(r"期間の定め(?:を設けない|がない|なし)|無期限", re.I)


def parse_contract(text: str) -> dict[str, Any]:
    value = normalized(text)
    parties = _parties(value)
    title_match = _TITLE.search("\n".join(value.splitlines()[:30]))
    title = title_match.group(1).strip()[:200] if title_match else None
    term_context = _context(value, r"契約期間|有効期間|契約の期間|Term", 700)
    term_dates = find_dates(term_context)
    start_date = term_dates[0] if term_dates else _labeled_date(value, r"開始日|契約開始日|始期")
    end_date = term_dates[1] if len(term_dates) > 1 else _labeled_date(value, r"終了日|満了日|終期")
    effective = _labeled_date(value, r"発効日|効力発生日|締結日|Effective\s+Date")
    if not start_date and effective:
        start_date = effective

    indefinite = bool(_INDEFINITE.search(term_context or value))
    auto_renewal: bool | None
    if _NO_AUTO_RENEW.search(value):
        auto_renewal = False
    elif _AUTO_RENEW.search(value):
        auto_renewal = True
    else:
        auto_renewal = None

    deadline_items = _deadline_items(value)
    notice_context = _notice_context(value, auto_renewal)
    notice_months, notice_days, notice_business_days = _notice_period(notice_context)
    renewal_months = _renewal_period(value)
    if auto_renewal and renewal_months is None and start_date and end_date:
        renewal_months = _derived_period_months(start_date, end_date)

    codes: list[str] = ["warning:local_heuristic_review_required"]
    if len(parties) > 3:
        codes.append("warning:multi_party_contract")
    if _multiple_contracts(value):
        codes.append("error:multiple_contracts_detected")

    return {
        "title": title,
        "contract_type": _contract_type(value),
        "parties": parties,
        "effective_date": _iso(effective),
        "start_date": _iso(start_date),
        "end_date": _iso(end_date),
        "term_type": "indefinite" if indefinite else ("fixed" if end_date else "unknown"),
        "auto_renewal": auto_renewal,
        "renewal_period_months": renewal_months,
        "notice_period_months": notice_months,
        "notice_period_days": notice_days,
        "notice_period_business_days": notice_business_days,
        "deadline_items": deadline_items,
        "governing_law": "Japan"
        if re.search(r"日本法.*(?:準拠|適用)|準拠法.*日本法", value)
        else None,
        "jurisdiction": _jurisdiction(value),
        "parser_codes": sorted(set(codes)),
    }


def _parties(text: str) -> list[dict[str, str]]:
    result: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for match in _ROLE_LINE.finditer(text):
        role, name = match.groups()
        _add_party(result, seen, role, name)
    for match in _DEFINED_ROLE.finditer(text):
        name, role = match.groups()
        name = re.split(r"[。\n]|[）)]\s*(?:と|及び|および)\s*", name)[-1]
        _add_party(result, seen, role, name)
    return result[:10]


def _add_party(
    result: list[dict[str, str]], seen: set[tuple[str, str]], role: str, name: str
) -> None:
    cleaned = re.sub(r"^(?:本契約は|契約当事者は)\s*", "", name).strip(" 　,，、")[:200]
    cleaned = re.sub(r"^(?:と|及び|および)\s*", "", cleaned)
    key = (role, cleaned)
    if len(cleaned) >= 2 and key not in seen:
        seen.add(key)
        result.append({"role": role, "name": cleaned})


def _context(text: str, pattern: str, size: int) -> str:
    match = re.search(pattern, text, re.I)
    if not match:
        return ""
    start = max(0, match.start() - size // 3)
    return text[start : start + size]


def _labeled_date(text: str, label: str) -> date | None:
    match = re.search(rf"(?:{label})\s*[:：]?\s*([^\n]{{0,60}})", text, re.I)
    return parse_date(match.group(1)) if match else None


def _notice_context(text: str, auto_renewal: bool | None) -> str:
    if auto_renewal:
        context = _matching_clause(text, r"更新拒絶|自動更新|期間満了|契約満了")
        if context:
            return context
    return _matching_clause(text, r"中途解約|解約|解除|終了通知")


def _matching_clause(text: str, pattern: str) -> str:
    match = re.search(pattern, text)
    if not match:
        return ""
    # PDF extraction often inserts visual line breaks inside one legal sentence.
    # Japanese full stops are therefore a safer clause boundary than newlines.
    start = text.rfind("。", 0, match.start()) + 1
    period_end = text.find("。", match.end())
    if period_end >= 0:
        end = period_end
    else:
        newline_end = text.find("\n", match.end())
        end = newline_end if newline_end >= 0 else min(len(text), match.end() + 500)
    return text[start:end]


def _notice_period(text: str) -> tuple[int | None, int | None, int | None]:
    if not text:
        return None, None, None
    matches = re.findall(
        r"([0-9〇零一二三四五六七八九十百]+)\s*"
        r"(か月|カ月|ヶ月|ヵ月|ケ月|箇月|月|営業日|日)(?:以上)?前",
        text,
    )
    months: list[int] = []
    days: list[int] = []
    business_days: list[int] = []
    for number, unit in matches:
        parsed = _number(number)
        if parsed is None:
            continue
        if unit == "営業日":
            business_days.append(parsed)
        elif unit == "日":
            days.append(parsed)
        else:
            months.append(parsed)
    return (
        max(months) if months else None,
        max(days) if days else None,
        max(business_days) if business_days else None,
    )


def _renewal_period(text: str) -> int | None:
    match = re.search(
        r"(?:さらに|以後|更新後|同一条件で)\s*([0-9〇零一二三四五六七八九十百]+)\s*"
        r"(年|か月|カ月|ヶ月|ヵ月|ケ月|箇月)",
        text,
    )
    if not match:
        return None
    number = _number(match.group(1))
    return number * 12 if number is not None and match.group(2) == "年" else number


def _number(value: str) -> int | None:
    return parse_japanese_number(value)


def _deadline_items(text: str) -> list[dict[str, int | str | None]]:
    result: list[dict[str, int | str | None]] = []
    seen: set[tuple[object, ...]] = set()
    for clause_index, clause in enumerate(_contract_clauses(text)):
        if "前" not in clause or not re.search(r"更新|満了|解約|解除|終了|通知|申し出", clause):
            continue
        months, days, business_days = _notice_period(clause)
        if not any((months, days, business_days)):
            continue
        kind = (
            "renewal_refusal"
            if re.search(r"更新|期間満了|契約満了", clause)
            else "termination_notice"
        )
        key = (kind, months, days, business_days)
        if key in seen:
            continue
        seen.add(key)
        result.append(
            {
                "kind": kind,
                "months": months,
                "days": days,
                "business_days": business_days,
                "clause_index": clause_index,
            }
        )
    return result[:50]


def _contract_clauses(text: str) -> list[str]:
    # PDF extraction often inserts visual line breaks inside one legal sentence.
    # Prefer Japanese punctuation and use lines only for bullet-style contracts.
    if "。" in text:
        return [re.sub(r"\s*\n\s*", " ", clause) for clause in text.split("。")]
    return text.splitlines()


def _derived_period_months(start: date, end: date) -> int | None:
    months = (end.year - start.year) * 12 + end.month - start.month
    if end.day >= start.day - 1:
        months += 1
    return months if 1 <= months <= 120 else None


def _jurisdiction(text: str) -> str | None:
    match = re.search(r"([\w一-龥ぁ-んァ-ヶ]{2,40}(?:地方|簡易)?裁判所)を?第一審", text)
    return match.group(1) if match else None


def _contract_type(text: str) -> str:
    choices = (
        (r"秘密保持|機密保持|NDA", "nda"),
        (r"業務委託", "services"),
        (r"雇用契約|労働契約", "employment"),
        (r"賃貸借", "lease"),
        (r"売買契約", "sales"),
        (r"利用規約", "terms"),
    )
    return next((name for pattern, name in choices if re.search(pattern, text, re.I)), "other")


def _multiple_contracts(text: str) -> bool:
    headings = re.findall(r"(?m)^\s*[^\n]{0,60}(?:契約書|覚書|合意書)\s*$", text)
    return len(headings) > 1


def _iso(value: date | None) -> str | None:
    return value.isoformat() if value else None
