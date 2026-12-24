"""Daily contractor-hour capacity validation."""
from datetime import timedelta

import pytest
import database as db


@pytest.fixture(autouse=True)
def fixed_shift_hours(monkeypatch):
    monkeypatch.setattr(db, "_shift_hours_per_day", lambda: 5.0)


def set_approved_headcount(dept, count):
    """Set an explicit approved baseline so tests do not depend on test order."""
    try:
        db.create_admin_account("admin", "CorrectHorseBattery12")
    except ValueError:
        pass
    token = db.admin_login("admin", "CorrectHorseBattery12")
    assert token
    db.set_department_approved(dept, count, token)


def make_work_order(day, tag):
    wr = db.create_wr(day, "REF", "M", f"Contractor work {tag}", tag_no=tag, actor="REF")
    return db.create_job(
        "WO", day, "M", f"Contractor work {tag}", wr_no=wr, actor="PLN",
        requesting_dept="REF", tag_no=tag,
    )


def test_contractor_hours_cannot_exceed_daily_headcount(today):
    day = today + timedelta(days=20)
    db.set_daily_workday_type(day, "NORMAL", "Test", "PLN")
    set_approved_headcount("M", 3)
    db.save_manpower(day, "M", actor_dept="M", technicians=1, other=2, contract=2)
    first = make_work_order(day, "CT-101")
    second = make_work_order(day, "CT-102")

    db.add_labor(first, day, cont_hours=10, actor_dept="M")

    with pytest.raises(ValueError, match="Contractor hours exceed daily capacity"):
        db.add_labor(second, day, cont_hours=1, actor_dept="M")


def test_manpower_cannot_be_reduced_below_recorded_contractor_hours(today):
    day = today + timedelta(days=21)
    db.set_daily_workday_type(day, "NORMAL", "Test", "PLN")
    set_approved_headcount("M", 3)
    db.save_manpower(day, "M", actor_dept="M", technicians=1, other=2, contract=2)
    job = make_work_order(day, "CT-103")
    db.add_labor(job, day, cont_hours=8, actor_dept="M")

    with pytest.raises(ValueError, match="contractor hours are already recorded"):
        db.save_manpower(day, "M", actor_dept="M", technicians=1, other=2, contract=1)


def test_manpower_requires_full_approved_technician_and_supervisor_distribution():
    values = {"technicians": 10, "supervisors": 2, "leave_n": 5, "absent": 3, "sick": 2,
              "in_train": 4, "ex_train": 1, "shift_rest": 3, "other": 48}
    db.validate_manpower_distribution(78, values)


def test_manpower_rejects_unaccounted_approved_technicians_and_supervisors():
    values = {"technicians": 10, "supervisors": 2, "leave_n": 0, "absent": 0, "sick": 0,
              "in_train": 0, "ex_train": 0, "shift_rest": 0, "other": 0}
    with pytest.raises(ValueError, match="account for all 78 approved maintenance personnel"):
        db.validate_manpower_distribution(78, values)

def test_daily_manpower_save_requires_matching_department(today):
    day = today + timedelta(days=22)
    set_approved_headcount("M", 3)
    values = dict(technicians=1, other=2, contract=1)

    with pytest.raises(ValueError, match="Only the assigned department"):
        db.save_manpower(day, "M", **values)

    with pytest.raises(ValueError, match="Only the assigned department"):
        db.save_manpower(day, "M", actor_dept="OM", **values)

    assert not db.get_daily_labor_capacity(day, "M")["has_manpower"]

    db.save_manpower(day, "M", actor_dept="M", **values)
    assert db.get_manpower(day, "M")["technicians"] == 1


def test_rent_technicians_increase_only_receiving_department_tech_capacity(today):
    day = today + timedelta(days=22)
    db.set_daily_workday_type(day, "NORMAL", "Test", "PLN")
    set_approved_headcount("M", 3)
    # Rent is received from another department and is not part of this department's Approved roster.
    db.save_manpower(
        day, "M", actor_dept="M", technicians=1, supervisors=0,
        other=2, rent=2,
    )
    first = make_work_order(day, "RENT-101")
    second = make_work_order(day, "RENT-102")

    db.add_labor(first, day, tech_hours=10, actor_dept="M")
    db.add_labor(second, day, tech_hours=5, actor_dept="M")
    capacity = db.get_daily_labor_capacity(day, "M")
    assert capacity["own_technicians"] == 1
    assert capacity["rent_technicians"] == 2
    assert capacity["technicians"] == 3
    assert capacity["capacity"] == 15
    assert capacity["used"] == 15

    with pytest.raises(ValueError, match="Regular technician hours exceed daily capacity"):
        db.add_labor(second, day, tech_hours=6, actor_dept="M")
