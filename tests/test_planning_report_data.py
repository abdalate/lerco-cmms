"""Tests for the read-only Planning & Programming report data engine."""
from datetime import date

import pytest

import database as db
from services.planning_report_data import build_report


def test_empty_period_preserves_all_report_sections():
    report = build_report(date(2020, 1, 1), date(2020, 1, 31))

    assert report["title"] == "Maintenance Activities Report"
    assert report["work_orders"]["total"] == 0
    assert report["job_cards"]["total"] == 0
    assert report["man_hours"]["total"]["actual_hours"] == 0
    assert report["service_requests"]["total"] == 0
    assert len(report["execution_status"]["overview"]) == 7
    assert report["annual_plans"]["maintenance"]["total_items"] == 0
    assert report["annual_plans"]["inspection"]["available"] is False


def test_invalid_date_range_is_rejected():
    with pytest.raises(ValueError, match="start date"):
        build_report(date(2026, 2, 1), date(2026, 1, 31))


def test_job_cards_are_reported_separately_from_work_orders(today):
    jc = db.create_job(
        "JC", today, "M", "Report-engine test job card",
        requesting_dept="REF", actor="REF", tag_no="REPORT-TEST-JC",
    )
    assert jc

    report = build_report(today, today)

    assert report["work_orders"]["total"] == 0
    assert report["job_cards"]["total"] == 1
    assert report["job_cards"]["unsuccessful_or_not_completed"] == 1
