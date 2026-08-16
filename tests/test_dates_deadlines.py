from datetime import date

from contract_workflow.dates import (
    add_months,
    parse_date,
    parse_japanese_number,
    subtract_notice,
)
from contract_workflow.deadlines import calculate_deadlines


def test_japanese_era_and_invalid_dates() -> None:
    assert parse_date("令和8年8月16日") == date(2026, 8, 16)
    assert parse_date("令和八年八月十六日") == date(2026, 8, 16)
    assert parse_date("平成31年4月30日") == date(2019, 4, 30)
    assert parse_date("平成31年5月1日") is None
    assert parse_date("2026年2月30日") is None


def test_japanese_numbers_support_contract_notation() -> None:
    assert parse_japanese_number("三十") == 30
    assert parse_japanese_number("二〇二六") == 2026
    assert parse_japanese_number("百二") == 102
    assert parse_japanese_number("") is None


def test_calendar_month_math_clamps_end_of_month() -> None:
    assert add_months(date(2026, 3, 31), -1) == date(2026, 2, 28)
    assert subtract_notice(date(2026, 3, 31), 1, None) == date(2026, 2, 28)


def test_automatic_renewal_advances_to_current_term() -> None:
    result = calculate_deadlines(
        {
            "end_date": "2025-12-31",
            "auto_renewal": True,
            "renewal_period_months": 12,
            "notice_period_months": 3,
            "notice_period_days": None,
        },
        today=date(2026, 8, 16),
    )
    assert result["current_term_end"] == "2026-12-31"
    assert result["termination_notice_deadline"] == "2026-09-30"
    assert result["notice_deadline_status"] == "upcoming"


def test_indefinite_contract_has_no_invented_deadline() -> None:
    result = calculate_deadlines(
        {
            "end_date": None,
            "auto_renewal": False,
            "renewal_period_months": None,
            "notice_period_months": 1,
            "notice_period_days": None,
        },
        today=date(2026, 8, 16),
    )
    assert result["termination_notice_deadline"] is None
    assert result["notice_deadline_status"] == "unknown"


def test_business_day_notice_does_not_invent_calendar_deadline() -> None:
    result = calculate_deadlines(
        {
            "end_date": "2026-12-31",
            "auto_renewal": True,
            "renewal_period_months": 12,
            "notice_period_months": None,
            "notice_period_days": None,
            "notice_period_business_days": 10,
        },
        today=date(2026, 8, 16),
    )
    assert result["termination_notice_deadline"] is None
    assert result["notice_deadline_status"] == "unknown"


def test_missed_renewal_window_preserves_overdue_and_finds_next_opportunity() -> None:
    result = calculate_deadlines(
        {
            "end_date": "2026-09-30",
            "auto_renewal": True,
            "renewal_period_months": 12,
            "notice_period_months": 3,
            "notice_period_days": None,
            "notice_period_business_days": None,
        },
        today=date(2026, 8, 16),
    )
    assert result["termination_notice_deadline"] == "2026-06-30"
    assert result["notice_deadline_status"] == "overdue"
    assert result["next_actionable_notice_deadline"] == "2027-06-30"
