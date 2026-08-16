from __future__ import annotations

import calendar
import re
import unicodedata
from datetime import date, datetime, timedelta

_ERAS = {
    "明治": (1868, date(1868, 1, 25), date(1912, 7, 29)),
    "大正": (1912, date(1912, 7, 30), date(1926, 12, 24)),
    "昭和": (1926, date(1926, 12, 25), date(1989, 1, 7)),
    "平成": (1989, date(1989, 1, 8), date(2019, 4, 30)),
    "令和": (2019, date(2019, 5, 1), None),
}
_DATE_PATTERN = re.compile(
    r"(?:明治|大正|昭和|平成|令和)(?:元|[0-9〇零一二三四五六七八九十百]{1,4})年"
    r"[0-9〇零一二三四五六七八九十]{1,3}月"
    r"[0-9〇零一二三四五六七八九十]{1,3}日|"
    r"(?:19|20)\d{2}[年./-]\d{1,2}[月./-]\d{1,2}日?"
)
_KANJI_DIGITS = {
    "〇": 0,
    "零": 0,
    "一": 1,
    "二": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}


def normalized(value: str) -> str:
    return unicodedata.normalize("NFKC", value).replace("−", "-").replace("―", "-")


def parse_date(value: object) -> date | None:
    if value is None:
        return None
    text = normalized(str(value)).strip()
    number = r"[0-9〇零一二三四五六七八九十百]+"
    era = re.search(rf"(明治|大正|昭和|平成|令和)(元|{number})年({number})月({number})日", text)
    if era:
        name, year_raw, month, day = era.groups()
        year = 1 if year_raw == "元" else parse_japanese_number(year_raw)
        parsed_month = parse_japanese_number(month)
        parsed_day = parse_japanese_number(day)
        if year is None or parsed_month is None or parsed_day is None:
            return None
        base, start, end = _ERAS[name]
        parsed = _date(base + year - 1, parsed_month, parsed_day)
        return parsed if parsed and parsed >= start and (end is None or parsed <= end) else None
    western = re.search(r"((?:19|20)\d{2})[年./-](\d{1,2})[月./-](\d{1,2})日?", text)
    if western:
        return _date(*(int(part) for part in western.groups()))
    for pattern in ("%B %d, %Y", "%b %d, %Y", "%d %B %Y", "%d %b %Y"):
        try:
            return datetime.strptime(text, pattern).date()
        except ValueError:
            continue
    return None


def find_dates(text: str) -> list[date]:
    return [
        parsed
        for match in _DATE_PATTERN.finditer(normalized(text))
        if (parsed := parse_date(match.group(0)))
    ]


def add_months(value: date, months: int) -> date:
    index = value.year * 12 + value.month - 1 + months
    year, month_index = divmod(index, 12)
    month = month_index + 1
    day = min(value.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def parse_japanese_number(value: str) -> int | None:
    text = normalized(value).strip()
    if text.isdigit():
        return int(text)
    if not text or any(char not in _KANJI_DIGITS and char not in {"十", "百"} for char in text):
        return None
    if "十" not in text and "百" not in text:
        result = 0
        for char in text:
            result = result * 10 + _KANJI_DIGITS[char]
        return result
    total = 0
    pending = 0
    for char in text:
        if char in _KANJI_DIGITS:
            pending = _KANJI_DIGITS[char]
        elif char == "十":
            total += (pending or 1) * 10
            pending = 0
        elif char == "百":
            total += (pending or 1) * 100
            pending = 0
    return total + pending


def subtract_notice(value: date, months: int | None, days: int | None) -> date:
    result = add_months(value, -(months or 0))
    return result - timedelta(days=days or 0)


def _date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None
