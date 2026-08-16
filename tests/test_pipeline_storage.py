import csv
from pathlib import Path

import fitz
import pytest

from contract_workflow.amendments import amend_contract
from contract_workflow.config import Settings
from contract_workflow.employee_exports import export_dashboard, export_review_queue, summary
from contract_workflow.exports import export_json, export_reminders
from contract_workflow.pipeline import ContractPipeline
from contract_workflow.storage import ContractStore

TEXT = """SERVICE AGREEMENT
Party A: Sample Company Ltd.
Party B: Test Company LLC
甲：株式会社サンプル
乙：合同会社テスト
契約期間は2026年4月1日から2027年3月31日までとする。
期間満了の3か月前までに書面による更新拒絶の通知がない場合、さらに1年間自動更新する。
本契約は日本法に準拠する。東京地方裁判所を第一審の専属的合意管轄裁判所とする。
甲及び乙は反社会的勢力ではないことを表明する。
"""


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        db_path=tmp_path / "contracts.db",
        max_file_bytes=10 * 1024 * 1024,
        max_pages=20,
        max_page_chars=100_000,
        max_document_chars=500_000,
        store_page_text=False,
        reminder_days=(30, 7, 1),
    )


def _pdf(path: Path, text: str) -> None:
    document = fitz.open()
    page = document.new_page()
    page.insert_textbox(fitz.Rect(40, 40, 555, 800), text, fontsize=10, fontname="japan")
    document.save(path)
    document.close()


def test_pdf_pipeline_duplicate_review_and_exports(tmp_path: Path) -> None:
    source = tmp_path / "agreement.pdf"
    _pdf(source, TEXT)
    settings = _settings(tmp_path)
    store = ContractStore(settings.db_path)
    store.initialize()
    pipeline = ContractPipeline(settings, store)

    result = pipeline.process(source)
    assert result.status == "complete"
    assert result.summary["auto_renewal"] is True
    assert len(result.summary["parties"]) == 2
    assert pipeline.process(source).duplicate

    store.review(result.document_id, "approved", "legal-ops-001")
    output_json = tmp_path / "contracts.json"
    output_csv = tmp_path / "reminders.csv"
    assert export_json(store, output_json, False) == 1
    assert export_reminders(store, output_csv, settings.reminder_days, False) == 6
    with output_csv.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert {row["event_type"] for row in rows} == {"termination_notice", "contract_end"}

    with store.connect() as db:
        assert (
            db.execute("SELECT count(*) FROM document_pages WHERE text IS NOT NULL").fetchone()[0]
            == 0
        )


def test_scanned_pdf_is_partial_and_cannot_be_approved(tmp_path: Path) -> None:
    source = tmp_path / "scan.pdf"
    document = fitz.open()
    document.new_page()
    document.save(source)
    document.close()
    settings = _settings(tmp_path)
    store = ContractStore(settings.db_path)
    store.initialize()
    result = ContractPipeline(settings, store).process(source)
    assert result.status == "partial"
    assert "error:no_extractable_text_ocr_required" in result.validation_codes
    with pytest.raises(ValueError, match="record_has_validation_errors"):
        store.review(result.document_id, "approved", "legal-ops-001")


def test_manual_amendment_is_audited_and_requires_rereview(tmp_path: Path) -> None:
    source = tmp_path / "agreement.pdf"
    _pdf(source, TEXT)
    settings = _settings(tmp_path)
    store = ContractStore(settings.db_path)
    store.initialize()
    result = ContractPipeline(settings, store).process(source)
    amended = amend_contract(
        store,
        result.document_id,
        {"notice_period_months": 2},
        "legal-ops-001",
    )
    assert amended["notice_period_months"] == 2
    assert amended["review_status"] == "needs_review"
    assert "warning:record_manually_amended" in amended["validation_codes"]
    with store.connect() as db:
        assert db.execute("SELECT count(*) FROM record_amendments").fetchone()[0] == 1


def test_manual_amendment_rejects_unknown_fields(tmp_path: Path) -> None:
    source = tmp_path / "agreement.pdf"
    _pdf(source, TEXT)
    settings = _settings(tmp_path)
    store = ContractStore(settings.db_path)
    store.initialize()
    result = ContractPipeline(settings, store).process(source)
    with pytest.raises(ValueError, match="amendment_contains_unknown_fields"):
        amend_contract(store, result.document_id, {"raw_contract_text": "forbidden"}, "ops-001")


def test_employee_exports_and_filename_review(tmp_path: Path) -> None:
    source = tmp_path / "=契約確認<img>.pdf"
    _pdf(source, TEXT)
    settings = _settings(tmp_path)
    store = ContractStore(settings.db_path)
    store.initialize()
    ContractPipeline(settings, store).process(source)

    store.review(source.name, "approved", "法務_担当.01")
    queue = tmp_path / "確認一覧.csv"
    dashboard = tmp_path / "確認ボード.html"
    assert export_review_queue(store, queue) == 1
    assert export_dashboard(store, dashboard) == 1
    assert summary(store)["approved"] == 1
    csv_text = queue.read_text(encoding="utf-8-sig")
    html_text = dashboard.read_text(encoding="utf-8")
    assert "管理ID,ファイル名,確認状態" in csv_text
    assert "自動抽出結果を原文と照合してください" in csv_text
    assert "'=契約確認<img>.pdf" in csv_text
    assert "契約確認ボード" in html_text
    assert "&lt;img&gt;" in html_text
    assert "<img>" not in html_text
    assert "<script" not in html_text.lower()
    assert "http://" not in html_text.lower()
    assert "https://" not in html_text.lower()


def test_duplicate_filenames_require_document_id(tmp_path: Path) -> None:
    first_dir = tmp_path / "first"
    second_dir = tmp_path / "second"
    first_dir.mkdir()
    second_dir.mkdir()
    first = first_dir / "契約書.pdf"
    second = second_dir / "契約書.pdf"
    _pdf(first, TEXT)
    _pdf(second, TEXT + "\n追加条項：秘密情報を適切に管理する。")
    settings = _settings(tmp_path)
    store = ContractStore(settings.db_path)
    store.initialize()
    pipeline = ContractPipeline(settings, store)
    pipeline.process(first)
    pipeline.process(second)

    with pytest.raises(ValueError, match="document_name_ambiguous_use_id"):
        store.review("契約書.pdf", "approved", "legal-ops-001")
