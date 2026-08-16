from __future__ import annotations

import hashlib
import re
import unicodedata
import zipfile
from pathlib import Path

MIME_BY_SUFFIX = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
_CONTROLS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SURROGATES = re.compile(r"[\ud800-\udfff]")
_PUBLIC_ERROR_CODES = {
    "CONTRACT_REMINDER_DAYS_must_be_integers",
    "CONTRACT_REMINDER_DAYS_out_of_range",
    "amendment_contains_unknown_fields",
    "amendment_patch_empty",
    "amendment_patch_must_be_object",
    "current_contract_record_not_found",
    "deduplication_race",
    "document_name_ambiguous_use_id",
    "document_not_found",
    "docx_expanded_size_exceeded",
    "docx_member_limit_exceeded",
    "docx_member_too_large",
    "encrypted_pdf_not_supported",
    "file_signature_mismatch",
    "input_file_empty",
    "input_file_not_found",
    "input_file_too_large",
    "input_path_not_found",
    "invalid_amendment_patch_file",
    "invalid_document_identifier",
    "invalid_docx_archive",
    "invalid_docx_xml",
    "invalid_editor_id",
    "invalid_reviewer_id",
    "invalid_review_status",
    "json_invalid_unicode",
    "json_key_not_string",
    "json_nesting_limit_exceeded",
    "json_non_finite_number",
    "no_supported_input_files",
    "pdf_has_no_pages",
    "pdf_page_limit_exceeded",
    "record_has_validation_errors",
    "risk_item_invalid",
    "risk_item_must_be_object",
    "risk_items_must_be_array",
    "unsupported_file_type",
}


def validate_input(path: Path, max_bytes: int) -> tuple[Path, str, int]:
    resolved = path.expanduser().resolve()
    if not resolved.is_file():
        raise ValueError("input_file_not_found")
    suffix = resolved.suffix.lower()
    if suffix not in MIME_BY_SUFFIX:
        raise ValueError("unsupported_file_type")
    size = resolved.stat().st_size
    if size <= 0:
        raise ValueError("input_file_empty")
    if size > max_bytes:
        raise ValueError("input_file_too_large")
    with resolved.open("rb") as handle:
        head = handle.read(1024)
    valid = b"%PDF-" in head if suffix == ".pdf" else _valid_docx(resolved, head)
    if not valid:
        raise ValueError("file_signature_mismatch")
    return resolved, MIME_BY_SUFFIX[suffix], size


def _valid_docx(path: Path, head: bytes) -> bool:
    if not head.startswith(b"PK"):
        return False
    try:
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
        return "[Content_Types].xml" in names and "word/document.xml" in names
    except (OSError, zipfile.BadZipFile):
        return False


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def normalize_text(text: str) -> tuple[str, bool]:
    value = unicodedata.normalize("NFC", text).replace("\r\n", "\n").replace("\r", "\n")
    value = _CONTROLS.sub("", value)
    value = _SURROGATES.sub("\ufffd", value)
    value = re.sub(r"\n{4,}", "\n\n\n", value).strip()
    return value, value != text


def bounded(text: str, limit: int) -> tuple[str, bool]:
    return (text, False) if len(text) <= limit else (text[:limit], True)


def safe_error_code(exc: Exception) -> str:
    message = str(exc)
    if message in _PUBLIC_ERROR_CODES:
        return message
    return type(exc).__name__[:80] or "ProcessingError"
