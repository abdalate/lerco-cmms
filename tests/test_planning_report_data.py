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
    assert report["annual_plans"]["inspection"]["available"] is True
    assert report["annual_plans"]["inspection"]["total_items"] == 0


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



def test_annual_inspection_plan_import_is_separate_and_reported():
    result = db.inspection_plan_import(
        2099, "REF",
        [{
            "inspection_type": "Thickness Measurement",
            "equipment_number": "IP-REPORT-TEST-01",
            "location": "Test Area",
            "executing_department": "I",
            "month": 4,
            "notes": "Inspection plan test",
        }],
        approved_on=date(2099, 1, 15),
        minutes_no="IP-TEST",
        actor="PLN",
    )

    assert result["items"] == 1
    items = db.inspection_plan_items(2099, "REF")
    assert len(items) == 1
    assert items[0]["plan_type"].startswith("INSPECTION:")
    assert items[0]["dept"] == "I"
    assert items[0]["plan_code"].startswith("IP-")

    report = build_report(date(2099, 4, 1), date(2099, 4, 30))
    inspection = report["annual_plans"]["inspection"]
    assert inspection["total_items"] == 1
    assert inspection["not_completed"] == 1
    assert inspection["items"][0]["inspection_type"] == "Thickness Measurement"
