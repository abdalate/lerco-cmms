"""Monthly reports: every department builds, the index is bounded, empty months have no index."""
import pytest

import database as db
import monthly
import report


@pytest.mark.parametrize("dept", ["M", "E", "I", "REF", "OM", "PLN", "INSP"])
def test_report_builds_for_each_department(dept, today):
    rep = monthly.report(dept, today.year, today.month)
    assert rep["sections"] and "index" in rep
    v = rep["index"]["value"]
    assert v is None or 0 <= v <= 100
    assert len(report.build_monthly_xlsx(rep, monthly.index_series(dept, today.year, today.month))) > 1000


def test_empty_month_has_no_index():
    rep = monthly.report("M", 2020, 1)
    assert rep["index"]["value"] is None


def test_maintenance_counts_job_cards_as_done(today):
    jc = db.create_job("JC", today, "I", "calibration", requesting_dept="REF", actor="REF", tag_no="T-1")
    rep = monthly.report("I", today.year, today.month)
    assert jc and rep["index"]["value"] is not None



def test_annual_plan_sections_are_in_monthly_reports(today):
    maint = monthly.report("M", today.year, today.month)
    plan = monthly.report("PLN", today.year, today.month)

    assert any(s["title"] == "Annual Plan" for s in maint["sections"])
    assert any(s["title"] == "Annual Plan by Production Department"
               for s in plan["sections"])

def test_daily_report_uses_configured_supervisor_hours_limit(monkeypatch, today):
    monkeypatch.setattr(
        db, "get_setting",
        lambda key: "5" if key == "shift_hours" else "2.5",
    )
    payload = report.build_daily_xlsx(
        "M", today, [], {"technicians": 4, "contract": 2, "supervisors": 3}
    )
    from io import BytesIO
    from openpyxl import load_workbook

    ws = load_workbook(BytesIO(payload), data_only=True).active
    values = {
        ws.cell(row, col).value: ws.cell(row + 1, col).value
        for row in range(1, ws.max_row)
        for col in range(1, ws.max_column + 1)
        if ws.cell(row, col).value in (
            "Available Technician Hours",
            "Available Contractor Hours",
            "Supervisor Administrative Hours",
        )
    }
    assert values["Available Technician Hours"] == 20
    assert values["Available Contractor Hours"] == 10
    assert values["Supervisor Administrative Hours"] == 7.5
