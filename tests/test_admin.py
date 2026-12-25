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


def test_long_suspension_threshold_is_admin_controlled_and_audited():
    try:
        db.create_admin_account("admin", "CorrectHorseBattery12")
    except ValueError:
        pass
    token = db.admin_login("admin", "CorrectHorseBattery12")
    assert token

    with pytest.raises(PermissionError):
        db.admin_set_suspension_alert_days(None, 21)
    with pytest.raises(ValueError):
        db.admin_set_suspension_alert_days(token, 0)
    with pytest.raises(ValueError):
        db.admin_set_suspension_alert_days(token, float("inf"))

    original = db.get_setting("suspension_alert_days")
    db.admin_set_suspension_alert_days(token, 21.5)
    assert float(db.get_setting("suspension_alert_days")) == 21.5
    audit = db.admin_audit_log()
    assert audit[0]["action"] == "LONG_SUSPENSION_THRESHOLD_CHANGED"
    assert audit[0]["new_value"] == "21.5"
    db.admin_set_suspension_alert_days(token, original)

    db.admin_logout(token)
    with pytest.raises(PermissionError):
        db.admin_set_suspension_alert_days(token, 14)


def test_department_daily_entry_cannot_change_approved():
    try:
        db.create_admin_account("admin", "CorrectHorseBattery12")
    except ValueError:
        pass  # Another test already bootstrapped the isolated test database.
    token = db.admin_login("admin", "CorrectHorseBattery12")
    assert token
    db.set_department_approved("M", 9, token)
    # The approved total includes technicians and supervisors; every person must be classified.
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
    second_request_id = db.request_daily_workday_type_change(
        day, "NON_WORKING", "Mechanical confirms the stoppage", "Mechanical User", "M"
    )
    with pytest.raises(ValueError, match="Your department already"):
        db.request_daily_workday_type_change(
            day, "NON_WORKING", "Duplicate department objection", "Electrical User", "E"
        )
    pending = db.list_daily_workday_type_change_requests("PENDING")
    assert {row["id"] for row in pending} >= {request_id, second_request_id}
    with pytest.raises(PermissionError):
        db.review_daily_workday_type_change(request_id, None, True)

    try:
        db.create_admin_account("admin", "CorrectHorseBattery12")
    except ValueError:
        pass
    token = db.admin_login("admin", "CorrectHorseBattery12")
    assert token
    with pytest.raises(ValueError, match="Admin decision"):
        db.review_daily_workday_type_change(request_id, token, True, " ")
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
    assert "Unexpected plant-wide stoppage" in history[-1]["reason"]
    assert "Verified against management instruction" in history[-1]["reason"]
    audit = db.query(
        "SELECT new_value FROM admin_audit_log "
        "WHERE action='DAILY_WORKDAY_TYPE_CORRECTION_APPROVED' ORDER BY id DESC LIMIT 1"
    )[0]["new_value"]
    assert "Verified against management instruction" in audit
    assert "Unexpected plant-wide stoppage" in audit
    assert not db.list_daily_workday_type_change_requests("PENDING")
    assert db.list_daily_workday_type_change_requests("APPROVED")[0]["id"] == request_id
    superseded = next(
        row for row in db.list_daily_workday_type_change_requests("SUPERSEDED")
        if row["id"] == second_request_id
    )
    assert superseded["status"] == "SUPERSEDED"
    db.admin_logout(token)


def test_day_type_creator_can_request_correction_for_admin_review():
    from datetime import date

    day = date(2098, 4, 16)
    db.set_daily_workday_type(day, "NORMAL", "Planning User", "PLN")
    request_id = db.request_daily_workday_type_change(
        day, "NON_WORKING", "Planning identified that today's classification was incorrect.",
        "Planning User", "PLN",
    )

    request = next(
        row for row in db.list_daily_workday_type_change_requests("PENDING")
        if row["id"] == request_id
    )
    assert request["creator_dept"] == "PLN"
    assert request["requested_dept"] == "PLN"
    assert db.get_daily_workday_type(day)["day_type"] == "NORMAL"

    try:
        db.create_admin_account("admin", "CorrectHorseBattery12")
    except ValueError:
        pass
    token = db.admin_login("admin", "CorrectHorseBattery12")
    assert token
    result = db.review_daily_workday_type_change(
        request_id, token, True, "Reviewed and confirmed with the department."
    )

    assert result["status"] == "APPROVED"
    assert db.get_daily_workday_type(day)["day_type"] == "NON_WORKING"
    history = db.query(
        "SELECT old_type,new_type,action,actor,reason FROM daily_workday_type_history "
        "WHERE work_date=? ORDER BY id",
        (day.isoformat(),),
    )
    assert history[-1]["old_type"] == "NORMAL"
    assert history[-1]["new_type"] == "NON_WORKING"
    assert history[-1]["action"] == "ADMIN_CORRECTION"
    assert "Planning identified" in history[-1]["reason"]
    assert "Reviewed and confirmed" in history[-1]["reason"]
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


def test_non_working_day_requires_balanced_manpower_but_not_normal_capacity():
    from datetime import date

    day = date(2098, 4, 15)
    try:
        db.create_admin_account("admin", "CorrectHorseBattery12")
    except ValueError:
        pass
    token = db.admin_login("admin", "CorrectHorseBattery12")
    assert token
    db.set_department_approved("M", 5, token)
    db.admin_logout(token)

    db.set_daily_workday_type(day, "NON_WORKING", "Mechanical User", "M")
    db.save_manpower(
        day, "M", actor_dept="M", technicians=2, supervisors=1,
        contract=2, shift_rest=2,
    )
    manpower = db.get_manpower(day, "M")
    assert manpower["approved"] == 5
    assert manpower["technicians"] == 2
    assert manpower["shift_rest"] == 2
    assert manpower["supervisors"] == 1
    assert manpower["contract"] == 2

    with pytest.raises(ValueError, match="account for all 5 approved maintenance personnel"):
        db.save_manpower(
            day, "M", actor_dept="M", technicians=2, supervisors=1,
            contract=2, shift_rest=1,
        )

    capacity = db.get_daily_labor_capacity(day, "M")
    assert capacity["is_non_working_day"] is True
    assert capacity["attendance_required"] is True
    assert capacity["has_manpower"] is True
    assert capacity["capacity"] == 0
    assert capacity["contractor_capacity"] == 0
    assert capacity["supervisor_capacity"] == 0

    # Admin reclassifies the already-recorded day as a normal workday.
    # The original manpower distribution must remain intact and become
    # available for ordinary daily-capacity calculations.
    token = db.admin_login("admin", "CorrectHorseBattery12")
    assert token
    db.admin_set_daily_workday_type(
        day, "NORMAL", token, "Verified that the date was a normal workday"
    )
    db.admin_logout(token)

    corrected = db.get_daily_labor_capacity(day, "M")
    saved_manpower = db.get_manpower(day, "M")
    assert corrected["is_non_working_day"] is False
    assert corrected["attendance_required"] is True
    assert corrected["has_manpower"] is True
    assert corrected["technicians"] == 2
    assert corrected["capacity"] == 10
    assert saved_manpower["approved"] == 5
    assert saved_manpower["technicians"] == 2
    assert saved_manpower["supervisors"] == 1
    assert saved_manpower["shift_rest"] == 2
    assert saved_manpower["contract"] == 2

    # Reclassifying the same date back to a non-working day also preserves
    # the manpower record and only changes the capacity treatment.
    token = db.admin_login("admin", "CorrectHorseBattery12")
    assert token
    db.admin_set_daily_workday_type(
        day, "NON_WORKING", token, "Verified that the date was a non-working day"
    )
    db.admin_logout(token)
    restored = db.get_daily_labor_capacity(day, "M")
    assert restored["is_non_working_day"] is True
    assert restored["attendance_required"] is True
    assert restored["has_manpower"] is True
    assert db.get_manpower(day, "M") == saved_manpower

def test_auto_classifies_only_inactive_past_days_as_non_working(monkeypatch):
    from datetime import date, datetime, timedelta

    activation = date(2098, 7, 1)
    activity_day = activation + timedelta(days=1)
    as_of = activation + timedelta(days=2)
    previous_activation = db.query(
        "SELECT setting_value FROM daily_workday_type_settings "
        "WHERE setting_key='activation_date'"
    )[0]["setting_value"]

    with db.tx() as conn:
        conn.execute(
            "UPDATE daily_workday_type_settings SET setting_value=? "
            "WHERE setting_key='activation_date'",
            (activation.isoformat(),),
        )

    try:
        monkeypatch.setattr(
            db, "NOW_FN", lambda: datetime.combine(as_of, datetime.min.time())
        )
        # A recorded department action prevents the system from guessing the day type.
        approved = db.get_department_approved("M")
        db.save_manpower(
            activity_day, "M", actor_dept="M", technicians=approved
        )
        alerts = db.list_unclassified_active_workdays()
        assert any(row["activity_date"] == activity_day.isoformat() for row in alerts)
        assert db.auto_classify_unselected_days() == 1

        rest_day = db.get_daily_workday_type(activation)
        assert rest_day["day_type"] == "NON_WORKING"
        assert rest_day["created_dept"] == "SYSTEM"
        assert db.get_daily_workday_type(activity_day) is None
        auto_alerts = db.list_auto_classified_non_working_days()
        assert any(row["work_date"] == activation.isoformat() for row in auto_alerts)
        history = db.query(
            "SELECT action,actor,reason FROM daily_workday_type_history "
            "WHERE work_date=?",
            (activation.isoformat(),),
        )
        assert len(history) == 1
        assert history[0]["action"] == "AUTO_NON_WORKING"
        assert history[0]["actor"] == "SYSTEM"
        assert "no activity" in history[0]["reason"].lower()

        # Processing is idempotent; today's date is not classified before it ends.
        assert db.auto_classify_unselected_days() == 0
        assert db.get_daily_workday_type(as_of) is None
    finally:
        with db.tx() as conn:
            conn.execute(
                "UPDATE daily_workday_type_settings SET setting_value=? "
                "WHERE setting_key='activation_date'",
                (previous_activation,),
            )



def test_admin_can_directly_classify_or_correct_day_type_and_resolve_pending_objection():
    from datetime import date

    day = date(2098, 7, 10)
    db.set_daily_workday_type(day, "NORMAL", "Mechanical User", "M")
    request_id = db.request_daily_workday_type_change(
        day, "NON_WORKING", "Electrical reports an unplanned full-day stoppage",
        "Electrical User", "E",
    )

    try:
        db.create_admin_account("admin", "CorrectHorseBattery12")
    except ValueError:
        pass
    token = db.admin_login("admin", "CorrectHorseBattery12")
    assert token

    with pytest.raises(PermissionError):
        db.admin_set_daily_workday_type(day, "NON_WORKING", None, "Confirmed by management")

    with pytest.raises(ValueError, match="reason"):
        db.admin_set_daily_workday_type(day, "NON_WORKING", token, "  ")

    result = db.admin_set_daily_workday_type(
        day, "NON_WORKING", token, "Confirmed after coordination with both departments"
    )
    assert result == {
        "work_date": day.isoformat(),
        "old_type": "NORMAL",
        "new_type": "NON_WORKING",
    }
    assert db.get_daily_workday_type(day)["day_type"] == "NON_WORKING"

    request = next(
        row for row in db.list_daily_workday_type_change_requests(None)
        if row["id"] == request_id
    )
    assert request["status"] == "SUPERSEDED"
    assert "Confirmed after coordination" in request["review_note"]

    history = db.query(
        "SELECT old_type,new_type,action,actor,actor_dept,reason "
        "FROM daily_workday_type_history WHERE work_date=? ORDER BY id",
        (day.isoformat(),),
    )
    assert history[-1]["action"] == "ADMIN_DIRECT_CORRECTION"
    assert history[-1]["actor"] == "admin"
    assert history[-1]["actor_dept"] == "ADMIN"
    assert "Confirmed after coordination" in history[-1]["reason"]

    audit = db.query(
        "SELECT action,old_value,new_value FROM admin_audit_log "
        "WHERE action='ADMIN_DIRECT_CORRECTION' ORDER BY id DESC LIMIT 1"
    )[0]
    assert audit["old_value"] == "NORMAL"
    assert "NON_WORKING" in audit["new_value"]
    assert "Confirmed after coordination" in audit["new_value"]
    db.admin_logout(token)


def test_admin_can_classify_an_unclassified_day_with_recorded_activity():
    from datetime import date

    day = date(2098, 7, 11)
    # Admin can resolve an active date that the automatic process deliberately leaves unclassified.
    with db.tx() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO manpower_daily(report_date,dept,technicians,supervisors,contract) "
            "VALUES(?, 'M', 0, 0, 0)",
            (day.isoformat(),),
        )

    try:
        db.create_admin_account("admin", "CorrectHorseBattery12")
    except ValueError:
        pass
    token = db.admin_login("admin", "CorrectHorseBattery12")
    assert token
    result = db.admin_set_daily_workday_type(
        day, "NORMAL", token, "Reviewed existing activity and confirmed this was a normal workday"
    )
    assert result["old_type"] is None
    assert db.get_daily_workday_type(day)["day_type"] == "NORMAL"
    history = db.query(
        "SELECT action,old_type,new_type FROM daily_workday_type_history WHERE work_date=?",
        (day.isoformat(),),
    )
    assert history[-1]["action"] == "ADMIN_INITIAL_CLASSIFICATION"
    assert history[-1]["old_type"] is None
    db.admin_logout(token)


def test_daily_excel_report_does_not_assume_normal_capacity_for_unclassified_date():
    from datetime import date
    from io import BytesIO
    from openpyxl import load_workbook
    import report

    day = date(2098, 7, 12)
    workbook_bytes = report.build_daily_xlsx(
        "M", day, [], db.get_manpower(day, "M")
    )
    sheet = load_workbook(BytesIO(workbook_bytes)).active
    assert sheet["A4"].value.startswith("DAY TYPE: NOT CLASSIFIED")
    values = [
        str(cell.value)
        for row in sheet.iter_rows()
        for cell in row
        if cell.value is not None
    ]
    assert any("normal capacity evaluation is withheld until admin review" in value.lower() for value in values)
    assert not any(value == "Available Daily Hours" for value in values)


def test_workday_settings_schema_guard_is_safe_to_rerun(monkeypatch):
    from datetime import date, datetime

    today = date(2098, 7, 15)
    monkeypatch.setattr(
        db, "NOW_FN", lambda: datetime.combine(today, datetime.min.time())
    )
    before = db.query(
        "SELECT setting_value FROM daily_workday_type_settings "
        "WHERE setting_key='activation_date'"
    )
    db._ensure_daily_workday_type_settings()
    after_first = db.query(
        "SELECT setting_value FROM daily_workday_type_settings "
        "WHERE setting_key='activation_date'"
    )
    db._ensure_daily_workday_type_settings()
    after_second = db.query(
        "SELECT setting_value FROM daily_workday_type_settings "
        "WHERE setting_key='activation_date'"
    )

    table = db.query(
        "SELECT name FROM sqlite_master WHERE type='table' "
        "AND name='daily_workday_type_settings'"
    )
    assert table
    assert after_first and after_second
    expected = before[0]["setting_value"] if before else today.isoformat()
    assert after_first[0]["setting_value"] == expected
    assert after_second[0]["setting_value"] == expected


def test_priority_work_request_sla_defaults_persist_and_are_admin_only():
    defaults = db.get_attention_sla_settings()
    assert defaults == {
        "Emergency": {"response_hours": 4.0, "processing_hours": 4.0},
        "Urgent": {"response_hours": 4.0, "processing_hours": 4.0},
        "Shutdown": {"response_hours": 4.0, "processing_hours": 4.0},
        "Normal": {"response_hours": 4.0, "processing_hours": 4.0},
    }

    with pytest.raises(PermissionError):
        db.admin_set_attention_sla_settings(None, defaults)

    try:
        db.create_admin_account("admin", "CorrectHorseBattery12")
    except ValueError:
        pass
    token = db.admin_login("admin", "CorrectHorseBattery12")
    assert token

    changed = {
        priority: dict(values)
        for priority, values in defaults.items()
    }
    changed["Emergency"]["response_hours"] = 2
    changed["Normal"]["processing_hours"] = 7
    saved = db.admin_set_attention_sla_settings(token, changed)
    assert saved["Emergency"]["response_hours"] == 2
    assert saved["Normal"]["processing_hours"] == 7
    # Values are stored in the shared settings table and survive a fresh read.
    assert db.get_attention_sla_settings() == saved

    audit = db.admin_audit_log()
    assert audit[0]["action"] == "WORK_REQUEST_SLA_UPDATED"
    assert "Emergency" in audit[0]["old_value"]
    assert "Emergency" in audit[0]["new_value"]

    db.admin_logout(token)
    with pytest.raises(PermissionError):
        db.admin_set_attention_sla_settings(token, defaults)


def test_priority_work_request_sla_rejects_missing_or_invalid_values():
    try:
        db.create_admin_account("admin", "CorrectHorseBattery12")
    except ValueError:
        pass
    token = db.admin_login("admin", "CorrectHorseBattery12")
    assert token
    values = db.get_attention_sla_settings()

    invalid = {priority: dict(item) for priority, item in values.items()}
    invalid["Urgent"]["response_hours"] = 0
    with pytest.raises(ValueError, match="greater than zero"):
        db.admin_set_attention_sla_settings(token, invalid)

    missing = {priority: dict(item) for priority, item in values.items()}
    del missing["Normal"]
    with pytest.raises(ValueError, match="Missing SLA values"):
        db.admin_set_attention_sla_settings(token, missing)
    db.admin_logout(token)


def test_department_work_calendar_is_admin_managed_and_applies_effective_dates_and_overrides():
    from datetime import date

    try:
        db.create_admin_account("admin", "CorrectHorseBattery12")
    except ValueError:
        pass
    token = db.admin_login("admin", "CorrectHorseBattery12")
    assert token

    start = date(2099, 1, 1)  # Thursday
    schedule = {weekday: weekday in (6, 0, 1, 2, 3) for weekday in range(7)}
    with pytest.raises(PermissionError):
        db.admin_set_department_work_calendar(None, "M", schedule, start)
    saved = db.admin_set_department_work_calendar(token, "M", schedule, start)
    assert len(saved) == 7
    assert db.list_department_working_dates("M", start, date(2099, 1, 7)) == [
        "2099-01-01", "2099-01-04", "2099-01-05", "2099-01-06", "2099-01-07"
    ]

    # A later effective schedule changes only dates from its effective date onward.
    later = date(2099, 1, 5)
    revised = {weekday: weekday in (0, 1, 2, 3, 4) for weekday in range(7)}
    db.admin_set_department_work_calendar(token, "M", revised, later)
    assert db.list_department_working_dates("M", start, date(2099, 1, 7)) == [
        "2099-01-01", "2099-01-04", "2099-01-05", "2099-01-06", "2099-01-07"
    ]

    # Shared NON_WORKING days and department-specific exceptions override the schedule.
    db.set_daily_workday_type(date(2099, 1, 6), "NON_WORKING", "Planning User", "PLN")
    db.admin_set_department_calendar_exception(
        token, "M", date(2099, 1, 7), "Mechanical department shutdown"
    )
    assert db.list_department_working_dates("M", start, date(2099, 1, 7)) == [
        "2099-01-01", "2099-01-04", "2099-01-05"
    ]
    assert db.list_department_calendar_exceptions("M")[0]["reason"] == "Mechanical department shutdown"
    db.admin_delete_department_calendar_exception(token, "M", date(2099, 1, 7))
    assert db.list_department_working_dates("M", start, date(2099, 1, 7)) == [
        "2099-01-01", "2099-01-04", "2099-01-05", "2099-01-07"
    ]

    audit_actions = [row["action"] for row in db.admin_audit_log(20)]
    assert "DEPARTMENT_WORK_CALENDAR_UPDATED" in audit_actions
    assert "DEPARTMENT_CALENDAR_EXCEPTION_SET" in audit_actions
    assert "DEPARTMENT_CALENDAR_EXCEPTION_REMOVED" in audit_actions
    db.admin_logout(token)


def test_department_work_calendar_falls_back_to_shared_classification_without_schedule():
    from datetime import date

    start = date(2099, 2, 1)
    db.set_daily_workday_type(start, "NORMAL", "Planning User", "PLN")
    db.set_daily_workday_type(date(2099, 2, 2), "NON_WORKING", "Planning User", "PLN")
    assert db.list_department_working_dates("E", start, date(2099, 2, 2)) == [
        "2099-02-01"
    ]


def test_department_work_calendar_requires_complete_valid_week_and_reasoned_exception():
    from datetime import date

    try:
        db.create_admin_account("admin", "CorrectHorseBattery12")
    except ValueError:
        pass
    token = db.admin_login("admin", "CorrectHorseBattery12")
    assert token

    with pytest.raises(ValueError, match="all seven weekdays"):
        db.admin_set_department_work_calendar(token, "M", {0: True}, date(2099, 3, 1))
    with pytest.raises(ValueError, match="valid maintenance department"):
        db.admin_set_department_work_calendar(
            token, "REF", {weekday: True for weekday in range(7)}, date(2099, 3, 1)
        )
    with pytest.raises(ValueError, match="reason"):
        db.admin_set_department_calendar_exception(token, "M", date(2099, 3, 2), " ")
    db.admin_logout(token)


def test_admin_historical_workforce_and_labor_corrections_are_audited_and_archived():
    from datetime import date, timedelta
    import json

    day = date(2099, 3, 15)
    try:
        db.create_admin_account("admin", "CorrectHorseBattery12")
    except ValueError:
        pass
    admin = db.admin_login("admin", "CorrectHorseBattery12")
    assert admin
    db.set_department_approved("M", 3, admin)
    db.set_daily_workday_type(day, "NORMAL", "Test", "PLN")
    db.save_manpower(
        day, "M", actor_dept="M", technicians=1, supervisors=1,
        other=1, rent=1, contract=1,
    )
    wr = db.create_wr(day, "REF", "M", "Historical correction", tag_no="CORR-01", actor="REF")
    wo = db.create_job(
        "WO", day, "M", "Historical correction", wr_no=wr,
        actor="PLN", requesting_dept="REF", tag_no="CORR-01",
    )
    db.add_labor(wo, day, workers=1, spv_hours=1, tech_hours=4,
                 ot_hours=2, cont_hours=3, actor_dept="M")

    report_id_1 = db.archive_report_version(
        "DAILY", "M", day, day, "daily-v1.xlsx", b"original report",
        "Mechanical User",
    )
    with pytest.raises(PermissionError):
        db.admin_correct_daily_manpower(None, day, "M", "Unauthorized", technicians=1)
    with pytest.raises(ValueError, match="reason is required"):
        db.admin_correct_daily_manpower(
            admin, day, "M", "   ", technicians=1, supervisors=1, other=1,
            rent=1, contract=1,
        )
    with pytest.raises(ValueError, match="finite whole number"):
        db.admin_correct_daily_manpower(
            admin, day, "M", "Invalid fractional headcount", technicians=1.5,
        )
    with pytest.raises(ValueError, match="finite non-negative work-hour values"):
        db.admin_correct_daily_labor(
            admin, wo, day, "Invalid non-finite hour value", tech_hours=float("nan"),
        )

    db.admin_correct_daily_manpower(
        admin, day, "M", "Corrected attendance from signed daily sheet",
        technicians=1, supervisors=1, other=1, rent=2, contract=1,
    )
    db.admin_correct_daily_labor(
        admin, wo, day, "Corrected hours from supervisor-approved timesheet",
        workers=1, spv_hours=2, tech_hours=5, ot_hours=2, cont_hours=3,
    )

    audit = db.list_daily_data_correction_audit(admin, limit=10)
    assert len(audit) >= 2
    manpower_audit = next(row for row in audit if row["data_type"] == "MANPOWER")
    labor_audit = next(row for row in audit if row["data_type"] == "LABOR")
    assert manpower_audit["admin_username"] == "admin"
    assert manpower_audit["reason"] == "Corrected attendance from signed daily sheet"
    assert json.loads(manpower_audit["old_values"])["rent"] == 1
    assert json.loads(manpower_audit["new_values"])["rent"] == 2
    assert json.loads(labor_audit["old_values"])["tech_hours"] == 4
    assert json.loads(labor_audit["new_values"])["tech_hours"] == 5

    report_id_2 = db.archive_report_version(
        "DAILY", "M", day, day, "daily-v2.xlsx", b"corrected report",
        "Mechanical User",
    )
    assert report_id_2 > report_id_1
    versions = [row for row in db.list_report_versions(admin, 10)
                if row["report_type"] == "DAILY" and row["period_start"] == day.isoformat()]
    assert [row["version"] for row in versions] == [2, 1]
    assert "correction" in versions[0]["note"].lower()
    assert db.get_report_version(admin, report_id_2)["content"] == b"corrected report"
    db.admin_logout(admin)
