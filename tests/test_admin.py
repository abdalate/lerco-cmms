"""Administrator authentication and Approved headcount access controls."""
import pytest
import database as db


def test_admin_bootstrap_login_and_approved_audit():
    db.create_admin_account("admin", "CorrectHorseBattery12")
    assert db.admin_login("admin", "wrong-password") is None
    token = db.admin_login("admin", "CorrectHorseBattery12")
    assert token
    assert db.admin_session_valid(token)

    db.set_department_approved("M", 12, token)
    assert db.get_department_approved("M") == 12
    audit = db.admin_audit_log()
    assert audit[0]["action"] == "APPROVED_HEADCOUNT_CHANGED"
    assert audit[0]["old_value"] == "0"
    assert audit[0]["new_value"] == "12"
    db.admin_logout(token)
    assert not db.admin_session_valid(token)
    with pytest.raises(PermissionError):
        db.set_department_approved("M", 15, token)


def test_department_daily_entry_cannot_change_approved():
    try:
        db.create_admin_account("admin", "CorrectHorseBattery12")
    except ValueError:
        pass  # Another test already bootstrapped the isolated test database.
    token = db.admin_login("admin", "CorrectHorseBattery12")
    assert token
    db.set_department_approved("M", 9, token)
    # All nine approved technicians must be classified; only four are available.
    db.save_manpower(__import__("datetime").date.today(), "M", actor_dept="M",
                     approved=999, technicians=4, absent=5)
    saved = db.get_manpower(__import__("datetime").date.today(), "M")
    assert saved["approved"] == 9
    assert saved["technicians"] == 4
    assert saved["absent"] == 5


def test_expired_admin_session_is_rejected():
    import hashlib
    token = db.admin_login("admin", "CorrectHorseBattery12")
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with db.tx() as conn:
        conn.execute("UPDATE admin_sessions SET expires_at='2000-01-01 00:00:00' WHERE token_hash=?",
                     (digest,))
    assert not db.admin_session_valid(token)
    with pytest.raises(PermissionError):
        db.set_department_approved("E", 5, token)


def test_department_user_authentication_is_bound_to_one_department():
    try:
        db.create_admin_account("admin", "CorrectHorseBattery12")
    except ValueError:
        pass
    admin = db.admin_login("admin", "CorrectHorseBattery12")
    assert admin
    db.create_department_user(admin, "mechanical_user", "DepartmentPassword2026",
                              "M", "Mechanical User")
    assert db.department_user_login("mechanical_user", "incorrect-password") is None
    token = db.department_user_login("mechanical_user", "DepartmentPassword2026")
    assert token
    session = db.department_user_session(token)
    assert session["dept"] == "M"
    assert session["username"] == "mechanical_user"
    db.set_department_user_active(admin, "mechanical_user", False)
    assert db.department_user_session(token) is None
    assert db.department_user_login("mechanical_user", "DepartmentPassword2026") is None
    db.admin_logout(admin)


def test_department_user_creation_requires_admin_session():
    with pytest.raises(PermissionError):
        db.create_department_user(None, "unauthorized", "DepartmentPassword2026",
                                  "M", "Unauthorized User")


def test_shared_master_data_department_add_and_admin_review():
    try:
        db.create_admin_account("admin", "CorrectHorseBattery12")
    except ValueError:
        pass
    admin = db.admin_login("admin", "CorrectHorseBattery12")
    assert admin
    db.add_master_data("LOCATION", "North Tank Farm", "ref_user", "REF")
    rows = db.list_master_data("LOCATION")
    record = next(x for x in rows if x["value"] == "North Tank Farm")
    assert record["created_by"] == "ref_user"
    assert record["created_dept"] == "REF"
    with pytest.raises(ValueError, match="already exists"):
        db.add_master_data("LOCATION", "north tank farm", "om_user", "OM")
    db.admin_update_master_data(admin, record["id"], "North Tank Area")
    corrected = next(x for x in db.list_master_data("LOCATION") if x["id"] == record["id"])
    assert corrected["value"] == "North Tank Area"
    db.admin_set_master_data_active(admin, record["id"], False)
    assert record["id"] not in [x["id"] for x in db.list_master_data("LOCATION")]
    inactive = next(x for x in db.list_master_data("LOCATION", include_inactive=True)
                    if x["id"] == record["id"])
    assert inactive["active"] == 0
    audit_actions = [x["action"] for x in db.admin_audit_log(20)]
    assert "MASTER_DATA_ADDED" in audit_actions
    assert "MASTER_DATA_CORRECTED" in audit_actions
    assert "MASTER_DATA_STATUS_CHANGED" in audit_actions
    db.admin_logout(admin)


def test_master_data_requires_department_identity():
    with pytest.raises(ValueError):
        db.add_master_data("TAG", "P-1001", "", "REF")
    with pytest.raises(ValueError):
        db.add_master_data("INVALID", "anything", "user", "REF")


def test_legacy_equipment_and_executor_values_are_backfilled_to_shared_catalog():
    with db.tx() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO equipment(tag_no,name,location) VALUES(?,?,?)",
            ("MIG-TEST-9001", "Legacy Pump", "Old Tank Farm"))
        conn.execute("INSERT OR IGNORE INTO executors(name) VALUES(?)",
                     ("Legacy Workshop 9001",))
    db.init_db()
    values = {(r["category"], r["value"]) for r in db.list_master_data()}
    assert ("TAG", "MIG-TEST-9001") in values
    assert ("EQUIPMENT_NAME", "Legacy Pump") in values
    assert ("LOCATION", "Old Tank Farm") in values
    assert ("EXECUTOR", "Legacy Workshop 9001") in values



def test_department_work_schedule_is_department_specific_and_effective_dated():
    from datetime import date
    try:
        db.create_admin_account("admin", "CorrectHorseBattery12")
    except ValueError:
        pass
    token = db.admin_login("admin", "CorrectHorseBattery12")
    assert token

    # Before configuration, preserve legacy behavior: every weekday is a workday.
    initial = db.get_department_work_schedule("M", date(2026, 12, 1))
    assert initial["workdays"] == list(range(7))
    assert initial["rest_days"] == []

    db.set_department_work_schedule("M", [6, 0, 1, 2, 3], date(2026, 12, 10), token)
    db.set_department_work_schedule("E", [6, 0, 1, 2, 3, 4], date(2026, 12, 10), token)

    mechanical = db.get_department_work_schedule("M", date(2026, 12, 14))
    electrical = db.get_department_work_schedule("E", date(2026, 12, 14))
    assert mechanical["workdays"] == [0, 1, 2, 3, 6]
    assert mechanical["rest_days"] == [4, 5]
    assert electrical["workdays"] == [0, 1, 2, 3, 4, 6]
    assert electrical["rest_days"] == [5]

    # A later schedule applies only from its effective date onward.
    db.set_department_work_schedule("M", [6, 0, 1, 2, 3, 4], date(2027, 1, 1), token)
    before_change = db.get_department_work_schedule("M", date(2026, 12, 31))
    after_change = db.get_department_work_schedule("M", date(2027, 1, 1))
    assert before_change["rest_days"] == [4, 5]
    assert after_change["rest_days"] == [5]
    db.admin_logout(token)


def test_department_work_schedule_requires_admin_and_valid_department():
    import pytest
    from datetime import date
    with pytest.raises(PermissionError):
        db.set_department_work_schedule("M", [0, 1, 2, 3, 6], date.today(), None)
    with pytest.raises(ValueError, match="maintenance department"):
        db.get_department_work_schedule("PLN", date.today())
    try:
        db.create_admin_account("admin", "CorrectHorseBattery12")
    except ValueError:
        pass
    token = db.admin_login("admin", "CorrectHorseBattery12")
    assert token
    with pytest.raises(ValueError, match="working day and one weekly rest day"):
        db.set_department_work_schedule("M", list(range(7)), date.today(), token)
    with pytest.raises(ValueError, match="valid weekdays"):
        db.set_department_work_schedule("M", [0, 1, 7], date.today(), token)
    db.admin_logout(token)


def test_department_calendar_exception_is_scoped_and_audited():
    from datetime import date
    try:
        db.create_admin_account("admin", "CorrectHorseBattery12")
    except ValueError:
        pass
    token = db.admin_login("admin", "CorrectHorseBattery12")
    assert token
    db.set_department_work_schedule("M", [6, 0, 1, 2, 3], date(2026, 12, 10), token)

    # Friday is already a weekly rest day; a dated exception also marks a normal workday as rest.
    db.set_department_calendar_exception("M", date(2026, 12, 14), "Annual mechanical shutdown", token)
    assert db.get_department_calendar_day("M", date(2026, 12, 14)) == {
        "day_type": "EXCEPTIONAL_REST", "reason": "Annual mechanical shutdown"}
    assert db.get_department_calendar_day("E", date(2026, 12, 14))["day_type"] == "WORKING"
    assert db.get_department_calendar_day("M", date(2026, 12, 18))["day_type"] == "WEEKLY_REST"
    rows = db.get_department_calendar_exceptions("M", date(2026, 12, 14))
    assert len(rows) == 1
    assert rows[0]["reason"] == "Annual mechanical shutdown"
    assert any(x["action"] == "DEPARTMENT_CALENDAR_EXCEPTION_CHANGED"
               for x in db.admin_audit_log(50))
    db.admin_logout(token)


def test_department_calendar_exception_requires_reason_and_admin():
    import pytest
    from datetime import date
    with pytest.raises(ValueError, match="reason"):
        db.set_department_calendar_exception("M", date.today(), "", None)
    with pytest.raises(PermissionError):
        db.set_department_calendar_exception("M", date.today(), "Plant stoppage", None)



def test_shared_daily_workday_type_is_set_once_for_all_departments():
    from datetime import date
    day = date(2098, 4, 12)
    db.set_daily_workday_type(day, "NON_WORKING", "Mechanical User", "M")
    saved = db.get_daily_workday_type(day)
    assert saved["day_type"] == "NON_WORKING"
    assert saved["created_dept"] == "M"
    with pytest.raises(ValueError, match="already been set"):
        db.set_daily_workday_type(day, "NORMAL", "Planning User", "PLN")
    history = db.query(
        "SELECT old_type,new_type,action FROM daily_workday_type_history WHERE work_date=?",
        (day.isoformat(),),
    )
    assert len(history) == 1
    assert history[0]["old_type"] is None
    assert history[0]["new_type"] == "NON_WORKING"
    assert history[0]["action"] == "INITIAL_SET"


def test_daily_workday_type_correction_requires_admin_and_preserves_history():
    from datetime import date
    day = date(2098, 4, 13)
    db.set_daily_workday_type(day, "NORMAL", "Planning User", "PLN")
    request_id = db.request_daily_workday_type_change(
        day, "NON_WORKING", "Unexpected plant-wide stoppage", "Electrical User", "E"
    )
    pending = db.list_daily_workday_type_change_requests("PENDING")
    assert any(row["id"] == request_id for row in pending)
    with pytest.raises(PermissionError):
        db.review_daily_workday_type_change(request_id, None, True)

    try:
        db.create_admin_account("admin", "CorrectHorseBattery12")
    except ValueError:
        pass
    token = db.admin_login("admin", "CorrectHorseBattery12")
    assert token
    result = db.review_daily_workday_type_change(
        request_id, token, True, "Verified against management instruction"
    )
    assert result["status"] == "APPROVED"
    assert db.get_daily_workday_type(day)["day_type"] == "NON_WORKING"
    history = db.query(
        "SELECT old_type,new_type,action,actor,reason FROM daily_workday_type_history "
        "WHERE work_date=? ORDER BY id",
        (day.isoformat(),),
    )
    assert [(row["old_type"], row["new_type"]) for row in history] == [
        (None, "NORMAL"), ("NORMAL", "NON_WORKING")
    ]
    assert history[-1]["action"] == "ADMIN_CORRECTION"
    assert history[-1]["actor"] == "admin"
    assert history[-1]["reason"] == "Unexpected plant-wide stoppage"
    assert not db.list_daily_workday_type_change_requests("PENDING")
    assert db.list_daily_workday_type_change_requests("APPROVED")[0]["id"] == request_id
    db.admin_logout(token)


def test_daily_workday_type_correction_can_be_rejected():
    from datetime import date
    day = date(2098, 4, 14)
    db.set_daily_workday_type(day, "NORMAL", "Mechanical User", "M")
    request_id = db.request_daily_workday_type_change(
        day, "NON_WORKING", "Request submitted in error", "Planning User", "PLN"
    )
    try:
        db.create_admin_account("admin", "CorrectHorseBattery12")
    except ValueError:
        pass
    token = db.admin_login("admin", "CorrectHorseBattery12")
    assert token
    result = db.review_daily_workday_type_change(request_id, token, False, "Not approved")
    assert result["status"] == "REJECTED"
    assert db.get_daily_workday_type(day)["day_type"] == "NORMAL"
    assert db.list_daily_workday_type_change_requests("REJECTED")[0]["review_note"] == "Not approved"
    db.admin_logout(token)


def test_non_working_day_allows_manpower_without_attendance_distribution():
    from datetime import date
    day = date(2098, 4, 15)
    db.set_daily_workday_type(day, "NON_WORKING", "Mechanical User", "M")
    db.save_manpower(day, "M", actor_dept="M", technicians=0, supervisors=0)
    capacity = db.get_daily_labor_capacity(day, "M")
    assert capacity["is_non_working_day"] is True
    assert capacity["attendance_required"] is False
