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


def test_long_suspension_details_appear_in_monthly_and_period_reports(monkeypatch, today):
    sample = {
        "doc_no": "WO-M-26-999", "wr_no": "WR-REF-26-999",
        "exec_dept": "M", "start_date": today.isoformat(),
        "suspension_start": today.isoformat() + " 08:00",
        "suspension_end": None, "duration_days": 20,
        "suspension_count": 2, "reason": "Permit not issued",
        "status": "P", "long_suspended": True,
    }
    monkeypatch.setattr(monthly, "suspension_periods", lambda *args, **kwargs: [sample])

    management = monthly.report("PLN", today.year, today.month)
    section = next(item for item in management["sections"]
                   if item["title"] == "Long Suspended Work Orders — Management Overview")
    assert section["table"]["rows"][0][0] == sample["doc_no"]
    assert section["table"]["rows"][0][7] == 2
    assert "Permit not issued" in section["table"]["rows"][0]
    assert section["table"]["rows"][0][-1] == "Long Suspended"

    period = monthly.maintenance_period_report(today, today, "M")
    section = next(item for item in period["sections"]
                   if item["title"] == "Long Suspended Work Orders — Execution Started")
    assert section["table"]["rows"][0][0] == sample["doc_no"]
    assert section["table"]["rows"][0][7] == 2
    assert section["table"]["rows"][0][-2] == "Permit not issued"
    assert section["table"]["rows"][0][-1] == "Long Suspended"

    consolidated = monthly.maintenance_period_report(today, today, None)
    section = next(item for item in consolidated["sections"]
                   if item["title"] == "Long Suspended Work Orders — Execution Started")
    assert section["table"]["rows"][0][0] == sample["doc_no"]
    assert section["table"]["rows"][0][2] == db.dept_en("M")


def test_maintenance_counts_job_cards_as_done_only_after_production_closes(today):
    jc = db.create_job("JC", today, "I", "calibration", requesting_dept="REF",
                       actor="REF", tag_no="T-1")
    db.close_job_card(jc, "Calibration completed and recorded", "REF")
    rep = monthly.report("I", today.year, today.month)
    work_section = next(section for section in rep["sections"]
                        if section["title"] == "Work handled")
    metrics = dict(work_section["metrics"])
    assert jc and rep["index"]["value"] is not None
    assert metrics["Completed — Work Orders / Job Cards"].endswith("/ 1")



def test_annual_plan_sections_are_in_monthly_reports(today):
    maint = monthly.report("M", today.year, today.month)
    plan = monthly.report("PLN", today.year, today.month)

    assert any(s["title"] == "Annual Plan" for s in maint["sections"])
    assert any(s["title"] == "Annual Plan by Production Department"
               for s in plan["sections"])

def test_daily_report_uses_standard_shift_and_supervisor_admin_minimum(monkeypatch, today):
    monkeypatch.setattr(
        db, "get_setting",
        lambda key: "5" if key == "shift_hours" else "2.5",
    )
    monkeypatch.setattr(db, "get_daily_labor_capacity", lambda *_: {
        "capacity": 20, "contractor_capacity": 10, "supervisor_admin_hours": 7.5,
        "supervisor_admin_target": 6.0, "supervisor_admin_status": "MET",
    })
    payload = report.build_daily_xlsx(
        "M", today, [], {"technicians": 4, "rent": 0, "contract": 2, "supervisors": 3}
    )
    from io import BytesIO
    from openpyxl import load_workbook

    ws = load_workbook(BytesIO(payload), data_only=True).active
    values = {
        ws.cell(row, col).value: ws.cell(row + 1, col).value
        for row in range(1, ws.max_row)
        for col in range(1, ws.max_column + 1)
        if ws.cell(row, col).value in (
            "Available Technician Hours (incl. Rent)",
            "Available Contractor Hours",
            "Supervisor Administrative Hours",
        )
    }
    assert values["Available Technician Hours (incl. Rent)"] == 20
    assert values["Available Contractor Hours"] == 10
    assert values["Supervisor Administrative Hours"] == 7.5


def test_monthly_utilization_counts_rent_and_contractors_on_normal_days_only(monkeypatch):
    from datetime import date

    normal_day = date(2099, 2, 10)
    non_working_day = date(2099, 2, 11)
    monkeypatch.setattr(db, "_shift_hours_per_day", lambda: 5.0)

    try:
        db.create_admin_account("admin", "CorrectHorseBattery12")
    except ValueError:
        pass
    admin = db.admin_login("admin", "CorrectHorseBattery12")
    assert admin
    db.set_department_approved("M", 3, admin)
    db.set_daily_workday_type(normal_day, "NORMAL", "Test", "PLN")
    db.set_daily_workday_type(non_working_day, "NON_WORKING", "Test", "PLN")
    normal_dates = db.query(
        "SELECT work_date FROM daily_workday_types WHERE day_type='NORMAL' "
        "AND work_date BETWEEN '2099-02-01' AND '2099-02-28' ORDER BY work_date"
    )
    for row in normal_dates:
        db.save_manpower(
            row["work_date"], "M", actor_dept="M", technicians=1,
            supervisors=1, other=1, rent=2, contract=1,
        )

    wr = db.create_wr(normal_day, "REF", "M", "Monthly manpower utilization",
                      tag_no="MONTHLY-RENT-01", actor="REF")
    wo = db.create_job(
        "WO", normal_day, "M", "Monthly manpower utilization", wr_no=wr,
        actor="PLN", requesting_dept="REF", tag_no="MONTHLY-RENT-01",
    )
    db.add_labor(
        wo, normal_day, workers=2, spv_hours=3, tech_hours=10,
        ot_hours=5, cont_hours=4, actor_dept="M",
    )
    # Emergency work on a classified non-working day remains in actual totals,
    # but it must not inflate normal-day utilization.
    db.add_labor(
        wo, non_working_day, workers=1, spv_hours=1, tech_hours=3,
        ot_hours=3, cont_hours=2, actor_dept="M",
    )

    rep = monthly.report("M", 2099, 2)
    manpower = next(section for section in rep["sections"]
                    if section["title"] == "Manpower & hours")
    metrics = dict(manpower["metrics"])

    assert metrics["Regular technician hours (TECH)"] == 13.0
    normal_day_count = len(normal_dates)
    assert metrics["Available technician hours (including Rent; Normal days)"] == 15.0 * normal_day_count
    assert metrics["Technician utilization — Normal days (%)"] == pytest.approx(
        round(100 * 10 / (15 * normal_day_count), 1)
    )
    assert metrics["Contractor hours"] == 6.0
    assert metrics["Available contractor hours (Normal days)"] == 5.0 * normal_day_count
    assert metrics["Contractor utilization — Normal days (%)"] == pytest.approx(
        round(100 * 4 / (5 * normal_day_count), 1)
    )
    assert metrics["Supervisor administrative hours"] == 5.0 * normal_day_count - 3.0
    assert metrics["Supervisor administrative minimum"] == 2.0 * normal_day_count
    assert metrics["Supervisor administrative compliance"] == "Met"

    period = monthly.maintenance_period_report(normal_day, non_working_day, "M")
    period_metrics = dict(period["sections"][0]["metrics"])
    assert period["label"] == f"{normal_day.isoformat()} to {non_working_day.isoformat()}"
    period_normal_days = 1
    assert period_metrics["Available technician hours (including Rent; Normal days)"] == 15.0 * period_normal_days
    assert period_metrics["Technician utilization — Normal days (%)"] == pytest.approx(
        round(100 * 10 / (15 * period_normal_days), 1)
    )
    period_xlsx = report.build_maintenance_period_xlsx(period)
    assert len(period_xlsx) > 1000

    consolidated = monthly.maintenance_period_report(normal_day, non_working_day)
    assert len(consolidated["sections"][0]["table"]["rows"]) == 3
    assert consolidated["totals"]["tech_capacity"] == 15.0 * period_normal_days
    assert consolidated["totals"]["tech_utilization"] == pytest.approx(
        round(100 * 10 / (15 * period_normal_days), 1)
    )
    assert consolidated["totals"]["supervisor_admin_status"] == "Incomplete"
    consolidated_xlsx = report.build_maintenance_period_xlsx(consolidated)
    assert len(consolidated_xlsx) > 1000
