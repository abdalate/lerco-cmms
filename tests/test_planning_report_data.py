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
    assert report["materials"]["total_issue_lines"] == 0
    assert report["materials"]["unavailability_count"] == 0
    assert report["materials"]["supported_documents"] == 0
    assert report["materials"]["issues"] == []
    assert report["planning_notes"] == []
    assert report["significant_activities"]["individual_works"] == []
    assert report["significant_activities"]["candidates"] == []
    assert report["execution_status"]["carryover_open"] == []
    assert report["execution_status"]["period_work_order_count"] == 0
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



def test_job_card_completed_after_reporting_cutoff_is_not_counted(today):
    before = build_report(today, today)
    jc = db.create_job(
        "JC", today, "M", "Future completion cutoff test",
        requesting_dept="REF", actor="REF", tag_no="REPORT-JC-CUTOFF",
    )
    with db.tx() as conn:
        conn.execute(
            "UPDATE jobs SET status='C', end_date=?, completed_at=? WHERE doc_no=?",
            ("2099-01-01", "2099-01-01T10:00:00", jc),
        )

    report = build_report(today, today)

    assert report["job_cards"]["total"] == before["job_cards"]["total"] + 1
    assert report["job_cards"]["successfully_completed"] == before["job_cards"]["successfully_completed"]
    assert report["job_cards"]["unsuccessful_or_not_completed"] == before["job_cards"]["unsuccessful_or_not_completed"] + 1


def test_planning_report_significant_activity_selection_is_persisted(today):
    jc = db.create_job(
        "JC", today, "M", "Selected significant activity",
        requesting_dept="REF", actor="REF", tag_no="REPORT-SIGNIFICANT-TEST",
    )
    with db.tx() as conn:
        conn.execute(
            "INSERT INTO labor_log(job_no,work_date,workers,tech_hours,note) "
            "VALUES(?,?,?,?,?)",
            (jc, today.isoformat(), 1, 1.0, "Significant activity test"),
        )
    db.set_planning_report_significance(jc, True, "PLN")

    report = build_report(today, today)

    selected = report["significant_activities"]["individual_works"]
    assert [item["document_no"] for item in selected] == [jc]
    assert selected[0]["selected"] is True

    db.set_planning_report_significance(jc, False, "PLN")
    report = build_report(today, today)
    assert not any(
        item["document_no"] == jc
        for item in report["significant_activities"]["individual_works"]
    )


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

    # Inspection plan items must never enter the maintenance due-WR workflow.
    maintenance_due = db.plan_due_items("REF", on_date=date(2099, 4, 1))
    assert not any(str(item["plan_type"]).startswith("INSPECTION:")
                   for item in maintenance_due)
    inspection_due = db.plan_due_items(
        "REF", on_date=date(2099, 4, 1), plan_type="INSPECTION"
    )
    # Earlier-year overdue inspection items remain visible in follow-up;
    # scope this import assertion to the year created by this test.
    current_year_inspection_due = [
        item for item in inspection_due if item["year"] == 2099
    ]
    assert len(current_year_inspection_due) == 3
    assert all(str(item["plan_type"]).startswith("INSPECTION:")
               for item in current_year_inspection_due)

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
        2098, "OM",
        ["Thickness Measurement", "Visual Inspection", "New Future Inspection Type"],
        1,
    )
    workbook = load_workbook(BytesIO(content))
    assert workbook.sheetnames == [
        "README", "Thickness Measurement", "Visual Inspection",
        "New Future Inspection Type", "_meta",
    ]

    thickness = workbook["Thickness Measurement"]
    assert [
        thickness.cell(1, col).value for col in range(1, 17)
    ] == [
        "Tag No", "Location", "Inspection", "Jan", "Feb", "Mar", "Apr",
        "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec", "Notes",
    ]
    first_row = ["EQ-TEST-2098", "Tank Farm", "X"] + [None] * 12 + ["Routine"]
    first_row[11] = "X"  # September
    first_row[12] = "X"  # October
    for col, value in enumerate(first_row, 1):
        thickness.cell(2, col, value)

    visual = workbook["Visual Inspection"]
    second_row = ["EQ-TEST-2099", "Tank Farm", "X"] + [None] * 12 + ["Visual check"]
    second_row[13] = "X"  # November
    for col, value in enumerate(second_row, 1):
        visual.cell(2, col, value)

    buffer = BytesIO()
    workbook.save(buffer)
    parsed = report.parse_inspection_plan_xlsx(buffer.getvalue())

    assert parsed["year"] == 2098
    assert parsed["prod_dept"] == "OM"
    assert len(parsed["items"]) == 3
    assert {item["executing_department"] for item in parsed["items"]} == {"INSP"}
    thickness_items = [item for item in parsed["items"]
                       if item["inspection_type"] == "Thickness Measurement"]
    assert {item["month"] for item in thickness_items} == {9, 10}
    assert any(item["inspection_type"] == "Visual Inspection"
               and item["month"] == 11 for item in parsed["items"])


def test_planning_report_word_export_is_a_valid_docx_package():
    from io import BytesIO
    from xml.etree import ElementTree
    from zipfile import ZipFile

    from services.planning_report_word_export import build_planning_report_docx

    report = build_report(date(2020, 1, 1), date(2020, 1, 31))
    content = build_planning_report_docx(report)

    with ZipFile(BytesIO(content)) as package:
        names = set(package.namelist())
        assert "[Content_Types].xml" in names
        assert "word/document.xml" in names
        assert "word/styles.xml" in names
        ElementTree.fromstring(package.read("[Content_Types].xml"))
        ElementTree.fromstring(package.read("_rels/.rels"))
        ElementTree.fromstring(package.read("word/document.xml"))
        ElementTree.fromstring(package.read("word/styles.xml"))
        document = package.read("word/document.xml").decode("utf-8")
        assert "Maintenance Activities Report" in document
        assert "Planning Notes / Important Decisions" in document

def test_annual_maintenance_template_does_not_include_inspection_worksheet():
    from io import BytesIO

    from openpyxl import load_workbook

    import report

    content = report.build_plan_template_xlsx(2098, "OM", ["Pumps", "Safety Valves"], 1)
    workbook = load_workbook(BytesIO(content))
    assert "Pumps" in workbook.sheetnames
    assert "Safety Valves" in workbook.sheetnames
    assert "Inspection Plan" not in workbook.sheetnames



def test_planning_report_excel_export_contains_print_ready_sections():
    from io import BytesIO

    from openpyxl import load_workbook

    from services.planning_report_export import build_planning_report_xlsx

    report = build_report(date(2020, 1, 1), date(2020, 1, 31))
    content = build_planning_report_xlsx(report)
    workbook = load_workbook(BytesIO(content))

    assert workbook.sheetnames == [
        "Executive Summary",
        "Work Orders",
        "Job Cards",
        "Maintenance Hours",
        "Execution Status",
        "Services & Materials",
        "Annual Plans",
        "Service Requests",
        "Significant Activities",
        "Planning Notes",
        "Material Unavailability",
    ]
    assert workbook["Execution Status"].page_setup.blackAndWhite is True
    assert workbook["Services & Materials"].max_row >= 3
