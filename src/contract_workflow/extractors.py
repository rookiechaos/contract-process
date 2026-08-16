from __future__ import annotations

import re
import zipfile
from pathlib import Path

from contract_workflow.models import ExtractedContract, Page

MAX_DOCX_MEMBER_BYTES = 50 * 1024 * 1024
MAX_DOCX_EXPANDED_BYTES = 200 * 1024 * 1024
MAX_DOCX_MEMBERS = 10_000


def _extract_pdf(path: Path, max_pages: int) -> list[Page]:
    import fitz

    pages: list[Page] = []
    with fitz.open(path) as document:
        if document.needs_pass:
            raise ValueError("encrypted_pdf_not_supported")
        if document.page_count <= 0:
            raise ValueError("pdf_has_no_pages")
        if document.page_count > max_pages:
            raise ValueError("pdf_page_limit_exceeded")
        for index in range(document.page_count):
            warnings: list[str] = []
            try:
                text = document.load_page(index).get_text("text") or ""
            except Exception:
                text = ""
                warnings.append("native_text_extraction_failed")
            if len("".join(text.split())) < 40:
                warnings.append("page_text_sparse_ocr_required")
            pages.append(Page(index + 1, text, "pdf-native", warnings))
    return pages


def _validate_docx(path: Path) -> None:
    try:
        with zipfile.ZipFile(path) as archive:
            members = archive.infolist()
            if len(members) > MAX_DOCX_MEMBERS:
                raise ValueError("docx_member_limit_exceeded")
            total = 0
            for member in members:
                if member.file_size > MAX_DOCX_MEMBER_BYTES:
                    raise ValueError("docx_member_too_large")
                total += member.file_size
                if total > MAX_DOCX_EXPANDED_BYTES:
                    raise ValueError("docx_expanded_size_exceeded")
    except zipfile.BadZipFile as exc:
        raise ValueError("invalid_docx_archive") from exc


def _extract_docx(path: Path) -> list[Page]:
    from defusedxml import ElementTree

    _validate_docx(path)
    blocks: list[str] = []
    with zipfile.ZipFile(path) as archive:
        members = [
            name
            for name in archive.namelist()
            if name == "word/document.xml"
            or re.fullmatch(r"word/(?:header|footer)\d+\.xml", name)
            or name == "docProps/core.xml"
        ]
        for name in members:
            try:
                root = ElementTree.fromstring(archive.read(name))
            except Exception as exc:
                raise ValueError("invalid_docx_xml") from exc
            if name == "docProps/core.xml":
                blocks.extend(
                    element.text.strip()
                    for element in root.iter()
                    if element.tag.endswith("}title") and element.text and element.text.strip()
                )
                continue
            for paragraph in (node for node in root.iter() if node.tag.endswith("}p")):
                parts: list[str] = []
                for node in paragraph.iter():
                    if node.tag.endswith("}t") and node.text:
                        parts.append(node.text)
                    elif node.tag.endswith("}tab"):
                        parts.append("\t")
                    elif node.tag.endswith("}br"):
                        parts.append("\n")
                value = "".join(parts).strip()
                if value:
                    blocks.append(value)
    return [Page(1, "\n".join(blocks), "docx")]


def extract_contract(
    path: Path,
    source_sha256: str,
    mime_type: str,
    size_bytes: int,
    max_pages: int,
) -> ExtractedContract:
    pages = _extract_pdf(path, max_pages) if path.suffix.lower() == ".pdf" else _extract_docx(path)
    return ExtractedContract(
        source_path=path,
        source_name=path.name,
        source_sha256=source_sha256,
        mime_type=mime_type,
        size_bytes=size_bytes,
        pages=pages,
    )
