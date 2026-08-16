from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

RunStatus = Literal["complete", "partial", "failed"]
ReviewStatus = Literal["needs_review", "approved", "rejected"]


@dataclass(slots=True)
class Page:
    number: int
    text: str
    method: str
    warnings: list[str] = field(default_factory=list)


@dataclass(slots=True)
class ExtractedContract:
    source_path: Path
    source_name: str
    source_sha256: str
    mime_type: str
    size_bytes: int
    pages: list[Page]

    @property
    def text(self) -> str:
        return "\n\n".join(page.text.strip() for page in self.pages if page.text.strip())


@dataclass(slots=True)
class ProcessingResult:
    document_id: str
    source_name: str
    status: RunStatus
    review_status: ReviewStatus
    validation_codes: list[str]
    summary: dict[str, Any]
    duplicate: bool = False
