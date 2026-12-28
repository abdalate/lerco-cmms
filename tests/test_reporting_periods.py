"""Tests for reporting-period date selection."""
from datetime import date

import pytest

from services.reporting_periods import resolve_reporting_period


@pytest.mark.parametrize(
    "period_type,kwargs,expected",
    [
        ("monthly", {"year": 2024, "month": 2},
         (date(2024, 2, 1), date(2024, 2, 29))),
        ("quarterly", {"year": 2026, "quarter": 3},
         (date(2026, 7, 1), date(2026, 9, 30))),
        ("half_yearly", {"year": 2026, "half_year": 2},
         (date(2026, 7, 1), date(2026, 12, 28))),
        ("annual", {"year": 2026},
         (date(2026, 1, 1), date(2026, 12, 28))),
    ],
)
def test_preset_reporting_periods(period_type, kwargs, expected):
    assert resolve_reporting_period(date(2026, 12, 28), period_type, **kwargs) == expected


def test_current_month_quarter_half_year_and_annual_are_to_date():
    today = date(2026, 12, 28)
    assert resolve_reporting_period(
        today, "monthly", year=2026, month=12
    ) == (date(2026, 12, 1), today)
    assert resolve_reporting_period(
        today, "quarterly", year=2026, quarter=4
    ) == (date(2026, 10, 1), today)
    assert resolve_reporting_period(
        today, "annual", year=2026
    ) == (date(2026, 1, 1), today)
    assert resolve_reporting_period(
        today, "half_yearly", year=2026, half_year=2
    ) == (date(2026, 7, 1), today)


def test_custom_reporting_period_is_inclusive_and_unchanged():
    start, end = date(2026, 10, 12), date(2026, 11, 7)
    assert resolve_reporting_period(
        date(2026, 12, 28), "custom", start_date=start, end_date=end
    ) == (start, end)


def test_custom_reporting_period_rejects_reversed_dates():
    with pytest.raises(ValueError, match="must not be later"):
        resolve_reporting_period(
            date(2026, 12, 28), "custom",
            start_date=date(2026, 12, 2), end_date=date(2026, 12, 1),
        )


@pytest.mark.parametrize(
    "period_type,kwargs",
    [
        ("monthly", {"year": 2026, "month": 13}),
        ("quarterly", {"year": 2026, "quarter": 5}),
        ("half_yearly", {"year": 2026, "half_year": 3}),
        ("unknown", {}),
    ],
)
def test_invalid_preset_selection_is_rejected(period_type, kwargs):
    with pytest.raises(ValueError):
        resolve_reporting_period(date(2026, 12, 28), period_type, **kwargs)
