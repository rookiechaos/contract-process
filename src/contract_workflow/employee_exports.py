from __future__ import annotations

import csv
import html
from collections import Counter
from pathlib import Path
from typing import Any

from contract_workflow.deadlines import calculate_deadlines
from contract_workflow.storage import ContractStore

_STATUS_JA = {"needs_review": "要確認", "approved": "承認済み", "rejected": "却下"}
_TYPE_JA = {
    "nda": "秘密保持",
    "services": "業務委託",
    "employment": "雇用",
    "lease": "賃貸借",
    "sales": "売買",
    "terms": "利用規約",
    "other": "その他",
}
_VALIDATION_JA = {
    "warning:local_heuristic_review_required": "自動抽出結果を原文と照合してください",
    "warning:multi_party_contract": "三者以上の契約です",
    "warning:auto_renewal_unclear": "自動更新の有無を確認してください",
    "warning:renewal_period_unclear": "更新期間を確認してください",
    "warning:notice_period_unclear": "通知期限を確認してください",
    "warning:business_day_deadline_requires_calendar_review": (
        "営業日基準のため休日表で確認してください"
    ),
    "warning:record_manually_amended": "手動修正後の再確認が必要です",
    "error:missing_contract_parties": "契約当事者を抽出できません",
    "error:missing_contract_dates": "契約日付を抽出できません",
    "error:end_before_start": "終了日が開始日より前です",
    "warning:missing_start_or_effective_date": "開始日または発効日を確認してください",
    "error:fixed_term_missing_end_date": "有期契約の終了日を確認してください",
    "error:end_date_before_start_date": "終了日が開始日より前です",
    "error:auto_renewal_period_unclear": "自動更新後の期間を確認してください",
    "error:termination_notice_period_unclear": "更新拒絶または解約の通知期限を確認してください",
    "error:multiple_contracts_detected": "一つのファイルに複数契約が含まれる可能性があります",
    "error:no_extractable_text_ocr_required": "文字を抽出できません。OCR が必要です",
    "error:insufficient_contract_text": "抽出文字が不足しています",
}
_HEADERS = {
    "document_id": "管理ID",
    "source_name": "ファイル名",
    "review_status_label": "確認状態",
    "title": "契約名",
    "contract_type": "契約種別",
    "parties": "契約当事者",
    "start_date": "開始日",
    "end_date": "原契約終了日",
    "auto_renewal": "自動更新",
    "termination_notice_deadline": "今回の通知期限",
    "next_actionable_notice_deadline": "次回対応可能期限",
    "high_risks": "高リスク件数",
    "validation_codes": "要確認コード",
}


def export_review_queue(store: ContractStore, output: Path) -> int:
    rows = [_employee_row(row) for row in store.all_records()]
    output.parent.mkdir(parents=True, exist_ok=True)
    fields = tuple(_HEADERS)
    with output.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=[_HEADERS[key] for key in fields])
        writer.writeheader()
        for row in rows:
            writer.writerow({_HEADERS[key]: _safe(row.get(key)) for key in fields})
    return len(rows)


def export_dashboard(store: ContractStore, output: Path) -> int:
    rows = [_employee_row(row) for row in store.all_records()]
    counts = Counter(row["review_status"] for row in rows)
    body_rows = "".join(_html_row(row) for row in rows)
    high_risk_count = sum(int(row["high_risks"]) for row in rows)
    document = f"""<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width">
<title>契約確認ボード</title>
<style>
body {{
  font-family: -apple-system, BlinkMacSystemFont, "Hiragino Sans", "Yu Gothic", sans-serif;
  margin: 0; color: #24312c; background: #f7f8f5;
}}
header {{ padding: 24px max(20px, 5vw); background: #315c4b; color: white; }}
h1 {{ font-size: 24px; margin: 0 0 6px; }}
p {{ margin: 0; }}
main {{ padding: 20px max(12px, 5vw); }}
.summary {{ display: flex; gap: 20px; flex-wrap: wrap; margin-bottom: 18px; }}
.metric strong {{ font-size: 24px; display: block; }}
.table-wrap {{ overflow: auto; border: 1px solid #ccd5cf; background: white; }}
table {{ width: 100%; border-collapse: collapse; min-width: 1050px; }}
th, td {{
  padding: 11px 12px; text-align: left; border-bottom: 1px solid #e1e6e2;
  font-size: 14px; vertical-align: top;
}}
th {{ background: #edf2ee; position: sticky; top: 0; }}
.high {{ color: #a12c2c; font-weight: 700; }}
.muted {{ color: #66736d; }}
@media (max-width: 700px) {{
  header {{ padding: 18px; }}
  main {{ padding: 10px; }}
}}
</style>
</head>
<body>
<header><h1>契約確認ボード</h1><p>ローカル出力 / 原文は含みません</p></header>
<main>
<div class="summary">
  <div class="metric"><strong>{len(rows)}</strong>全契約</div>
  <div class="metric"><strong>{counts["needs_review"]}</strong>要確認</div>
  <div class="metric"><strong>{counts["approved"]}</strong>承認済み</div>
  <div class="metric"><strong>{high_risk_count}</strong>高リスク</div>
</div>
<div class="table-wrap">
<table>
<thead><tr>
  <th>確認</th><th>ファイル</th><th>契約名</th><th>当事者</th>
  <th>期間</th><th>自動更新</th><th>通知期限</th><th>高リスク</th>
</tr></thead>
<tbody>{body_rows}</tbody>
</table>
</div>
</main>
</body>
</html>"""
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(document, encoding="utf-8")
    return len(rows)


def summary(store: ContractStore) -> dict[str, int]:
    rows = [_employee_row(row) for row in store.all_records()]
    return {
        "total": len(rows),
        "needs_review": sum(row["review_status"] == "needs_review" for row in rows),
        "approved": sum(row["review_status"] == "approved" for row in rows),
        "rejected": sum(row["review_status"] == "rejected" for row in rows),
        "high_risk_items": sum(int(row["high_risks"]) for row in rows),
        "overdue_notice_deadlines": sum(
            row.get("notice_deadline_status") == "overdue" for row in rows
        ),
    }


def _employee_row(source: dict[str, Any]) -> dict[str, Any]:
    row = dict(source)
    row.update(calculate_deadlines(row))
    row["parties"] = " / ".join(
        f"{party.get('role', '')}: {party.get('name', '')}" for party in row.get("parties", [])
    )
    row["high_risks"] = sum(item.get("severity") == "high" for item in row.get("risk_items", []))
    row["validation_codes"] = " / ".join(
        _VALIDATION_JA.get(code, code) for code in row.get("validation_codes", [])
    )
    row["auto_renewal"] = {True: "あり", False: "なし", None: "要確認"}.get(
        row.get("auto_renewal"), "要確認"
    )
    row["contract_type"] = _TYPE_JA.get(row.get("contract_type"), "その他")
    row["review_status_label"] = _STATUS_JA.get(row.get("review_status"), "要確認")
    return row


def _html_row(row: dict[str, Any]) -> str:
    period = f"{row.get('start_date') or '未確認'} ～ {row.get('end_date') or '未確認'}"
    high = int(row["high_risks"])
    return "".join(
        (
            "<tr>",
            f"<td>{html.escape(str(row['review_status_label']))}</td>",
            f"<td>{html.escape(str(row['source_name']))}</td>",
            f"<td>{html.escape(str(row.get('title') or '名称未確認'))}</td>",
            f"<td>{html.escape(str(row['parties']))}</td>",
            f"<td>{html.escape(period)}</td>",
            f"<td>{html.escape(str(row['auto_renewal']))}</td>",
            f"<td>{html.escape(str(row.get('termination_notice_deadline') or '未算出'))}</td>",
            f"<td class={'high' if high else 'muted'}>{high}</td>",
            "</tr>",
        )
    )


def _safe(value: object) -> object:
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value
