from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _positive_int(name: str, default: int) -> int:
    raw = os.getenv(name, str(default)).strip()
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name}_must_be_integer") from exc
    if value <= 0:
        raise ValueError(f"{name}_must_be_positive")
    return value


def _boolean(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    value = raw.strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name}_must_be_boolean")


def _reminder_days() -> tuple[int, ...]:
    raw = os.getenv("CONTRACT_REMINDER_DAYS", "90,60,30,14,7,1")
    try:
        values = {int(value.strip()) for value in raw.split(",") if value.strip()}
    except ValueError as exc:
        raise ValueError("CONTRACT_REMINDER_DAYS_must_be_integers") from exc
    if not values or any(value < 0 or value > 3650 for value in values):
        raise ValueError("CONTRACT_REMINDER_DAYS_out_of_range")
    return tuple(sorted(values, reverse=True))


@dataclass(frozen=True, slots=True)
class Settings:
    db_path: Path
    max_file_bytes: int
    max_pages: int
    max_page_chars: int
    max_document_chars: int
    store_page_text: bool
    reminder_days: tuple[int, ...]

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            db_path=Path(os.getenv("CONTRACT_DB_PATH", "data/contracts.db")),
            max_file_bytes=_positive_int("CONTRACT_MAX_FILE_BYTES", 50 * 1024 * 1024),
            max_pages=_positive_int("CONTRACT_MAX_PAGES", 300),
            max_page_chars=_positive_int("CONTRACT_MAX_PAGE_CHARS", 150_000),
            max_document_chars=_positive_int("CONTRACT_MAX_DOCUMENT_CHARS", 1_000_000),
            store_page_text=_boolean("CONTRACT_STORE_PAGE_TEXT", False),
            reminder_days=_reminder_days(),
        )
