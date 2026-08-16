import zipfile
from pathlib import Path

import pytest

from contract_workflow.extractors import extract_contract
from contract_workflow.security import safe_error_code, validate_input


def _docx(path: Path, text: str) -> None:
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>"
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>',
        )
        archive.writestr("word/document.xml", xml)


def test_docx_is_extracted_without_office_runtime(tmp_path: Path) -> None:
    source = tmp_path / "contract.docx"
    _docx(source, "業務委託契約書")
    path, mime, size = validate_input(source, 1024 * 1024)
    result = extract_contract(path, "0" * 64, mime, size, 10)
    assert result.text == "業務委託契約書"


def test_extension_spoof_and_xml_entities_are_rejected(tmp_path: Path) -> None:
    fake = tmp_path / "fake.pdf"
    fake.write_text("not pdf")
    with pytest.raises(ValueError, match="file_signature_mismatch"):
        validate_input(fake, 1024)

    hostile = tmp_path / "hostile.docx"
    with zipfile.ZipFile(hostile, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>',
        )
        archive.writestr(
            "word/document.xml",
            '<!DOCTYPE x [<!ENTITY boom "secret">]><x>&boom;</x>',
        )
    path, mime, size = validate_input(hostile, 1024 * 1024)
    with pytest.raises(ValueError, match="invalid_docx_xml"):
        extract_contract(path, "0" * 64, mime, size, 10)


def test_errors_do_not_expose_paths() -> None:
    assert safe_error_code(ValueError("input_file_empty")) == "input_file_empty"
    assert safe_error_code(ValueError("private customer path")) == "ValueError"
    assert safe_error_code(ValueError("customerSecretToken123")) == "ValueError"
