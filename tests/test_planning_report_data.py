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
    before = build_report(today, today)["work_orders"]["total"]
    before_report = build_report(today, today)
    before_job_cards = before_report["job_cards"]["total"]
    before_unsuccessful = before_report["job_cards"]["unsuccessful_or_not_completed"]
    jc = db.create_job(
        "JC", today, "M", "Report-engine test job card",
        requesting_dept="REF", actor="REF", tag_no="REPORT-TEST-JC",
    )
    assert jc

    report = build_report(today, today)

    assert report["work_orders"]["total"] == before
    assert report["job_cards"]["total"] == before_job_cards + 1
    assert report["job_cards"]["unsuccessful_or_not_completed"] == before_unsuccessful + 1



def test_annual_inspection_plan_import_is_separate_and_reported():
    result = db.inspection_plan_import(
        2099, "REF",
        [{
            "inspection_type": "Thickness Measurement",
            "equipment_number": "IP-REPORT-TEST-01",
            "location": "Test Area",
            "executing_department": "INSP",
            "month": 4,
            "notes": "Inspection plan test",
        }, {
            "inspection_type": "Visual Inspection",
            "equipment_number": "IP-REPORT-TEST-01",
            "location": "Test Area",
            "executing_department": "INSP",
            "month": 4,
            "notes": "Second inspection type for the same equipment and month",
        }, {
            "inspection_type": "Corrosion Inspection",
            "equipment_number": "IP-REPORT-TEST-02",
            "location": "Tank Farm",
            "executing_department": "INSP",
            "month": 4,
            "notes": "Inspection department execution",
        }],
        approved_on=date(2099, 1, 15),
        minutes_no="IP-TEST",
        actor="PLN",
    )

    assert result["items"] == 3
    items = db.inspection_plan_items(2099, "REF")
    assert len(items) == 3
    assert items[0]["plan_type"].startswith("INSPECTION:")
    assert {item["dept"] for item in items} == {"INSP"}
    assert items[0]["plan_code"].startswith("IP-")

    report = build_report(date(2099, 4, 1), date(2099, 4, 30))
    inspection = report["annual_plans"]["inspection"]
    assert inspection["total_items"] == 3
    assert inspection["not_completed"] == 3
    assert "Thickness Measurement" in {item["inspection_type"] for item in inspection["items"]}


def test_annual_inspection_plan_template_round_trip():
    from io import BytesIO

    from openpyxl import load_workbook

    import report

    content = report.build_inspection_plan_template_xlsx(
        2098, "OM", ["Thickness Measurement", "Visual Inspection"], 1
    )
    workbook = load_workbook(BytesIO(content))
    assert workbook.sheetnames == ["README", "Inspection Plan", "_meta"]
    sheet = workbook["Inspection Plan"]
    assert [cell.value for cell in sheet[1]] == [
        "Equipment Number", "Location", "Inspection Type",
        "Executing Department", "Required Execution Month", "Notes",
    ]
    first_row = ["EQ-TEST-2098", "Tank Farm", "Thickness Measurement",
                  "Inspection", "September", "Routine"]
    second_row = ["EQ-TEST-2099", "Tank Farm", "New Future Inspection Type",
                   "Inspection", "October", "Open-ended type"]
    for col, value in enumerate(first_row, 1):
        sheet.cell(2, col, value)
    for col, value in enumerate(second_row, 1):
        sheet.cell(3, col, value)
    buffer = BytesIO()
    workbook.save(buffer)

    parsed = report.parse_inspection_plan_xlsx(buffer.getvalue())

    assert parsed["year"] == 2098
    assert parsed["prod_dept"] == "OM"
    assert len(parsed["items"]) == 2
    assert parsed["items"][0]["inspection_type"] == "Thickness Measurement"
    assert {item["executing_department"] for item in parsed["items"]} == {"INSP"}
    assert parsed["items"][1]["inspection_type"] == "New Future Inspection Type"
    assert parsed["items"][0]["month"] == 9


def test_annual_maintenance_template_does_not_include_inspection_worksheet():
    from io import BytesIO

    from openpyxl import load_workbook

    import report

    content = report.build_plan_template_xlsx(2098, "OM", ["Pumps", "Safety Valves"], 1)
    workbook = load_workbook(BytesIO(content))
    assert "Pumps" in workbook.sheetnames
    assert "Safety Valves" in workbook.sheetnames
    assert "Inspection Plan" not in workbook.sheetnames
