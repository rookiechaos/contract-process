from contract_workflow.parser import parse_contract
from contract_workflow.risks import analyze_risks
from contract_workflow.validation import normalize_and_validate

SAMPLE = """業務委託契約書
株式会社サンプル（以下「甲」という。）と合同会社テスト（以下「乙」という。）は、本契約を締結する。
第1条（契約期間）契約期間は令和8年4月1日から令和9年3月31日までとする。
期間満了の3か月前までに書面による更新拒絶の通知がない場合、さらに1年間自動更新する。
本契約は日本法に準拠する。
東京地方裁判所を第一審の専属的合意管轄裁判所とする。
甲及び乙は反社会的勢力ではないことを表明する。
"""


def test_extracts_parties_term_renewal_and_notice() -> None:
    raw = parse_contract(SAMPLE)
    assert raw["contract_type"] == "services"
    assert raw["parties"] == [
        {"role": "甲", "name": "株式会社サンプル"},
        {"role": "乙", "name": "合同会社テスト"},
    ]
    assert raw["start_date"] == "2026-04-01"
    assert raw["end_date"] == "2027-03-31"
    assert raw["auto_renewal"] is True
    assert raw["renewal_period_months"] == 12
    assert raw["notice_period_months"] == 3
    assert raw["jurisdiction"] == "東京地方裁判所"


def test_validation_requires_human_review_but_has_no_structural_error() -> None:
    record = normalize_and_validate(parse_contract(SAMPLE))
    assert record["review_status"] == "needs_review"
    assert not any(code.startswith("error:") for code in record["validation_codes"])


def test_high_risk_terms_are_reported_without_copying_clause_text() -> None:
    text = SAMPLE + "\n乙は一切の損害について賠償責任を負う。著作権は全て甲に譲渡する。"
    record = normalize_and_validate(parse_contract(text))
    codes = {risk["code"] for risk in analyze_risks(text, record)}
    assert "uncapped_liability" in codes
    assert "broad_ip_transfer" in codes


def test_unknown_renewal_and_missing_parties_are_visible() -> None:
    record = normalize_and_validate(parse_contract("契約書\n契約の条件は別途協議する。"))
    assert "error:missing_contract_parties" in record["validation_codes"]
    assert "warning:auto_renewal_unclear" in record["validation_codes"]


def test_multiple_contracts_in_one_file_are_blocked() -> None:
    record = normalize_and_validate(parse_contract("業務委託契約書\n本文\n秘密保持契約書\n本文"))
    assert "error:multiple_contracts_detected" in record["validation_codes"]


def test_business_day_notice_is_preserved_for_calendar_review() -> None:
    text = SAMPLE.replace("3か月前", "10営業日前")
    record = normalize_and_validate(parse_contract(text))
    assert record["notice_period_business_days"] == 10
    assert record["notice_period_months"] is None
    assert "warning:business_day_deadline_requires_calendar_review" in record["validation_codes"]


def test_role_variants_and_kanji_notice_period_are_supported() -> None:
    text = """業務委託契約書
発注者（委託元）：株式会社見本
受注者（委託先）：合同会社試験
契約期間は令和八年四月一日から令和九年三月三十一日までとする。
期間満了の三カ月前までに更新拒絶を通知しない場合、さらに一年間自動更新する。
"""
    raw = parse_contract(text)
    assert raw["parties"] == [
        {"role": "発注者", "name": "株式会社見本"},
        {"role": "受注者", "name": "合同会社試験"},
    ]
    assert raw["start_date"] == "2026-04-01"
    assert raw["end_date"] == "2027-03-31"
    assert raw["notice_period_months"] == 3


def test_multiple_notice_obligations_are_kept_separate() -> None:
    text = SAMPLE + "\n中途解約は三十日前までに相手方へ書面で通知する。"
    record = normalize_and_validate(parse_contract(text))
    assert record["notice_period_months"] == 3
    assert record["notice_period_days"] is None
    assert {(item["kind"], item["months"], item["days"]) for item in record["deadline_items"]} == {
        ("renewal_refusal", 3, None),
        ("termination_notice", None, 30),
    }
    assert "multiple_notice_obligations" in {risk["code"] for risk in analyze_risks(text, record)}


def test_pdf_visual_line_break_does_not_split_notice_clause() -> None:
    text = SAMPLE.replace(
        "期間満了の3か月前までに書面による更新拒絶の通知がない場合",
        "期間満了の\n3か月前までに書面による\n更新拒絶の通知がない場合",
    )
    raw = parse_contract(text)
    assert raw["notice_period_months"] == 3
    assert raw["deadline_items"][0]["months"] == 3
