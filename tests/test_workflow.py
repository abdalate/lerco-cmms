"""Core document cycle: WR -> WO -> work -> acceptance, and the Job Card rules."""
from datetime import datetime, timedelta

import pytest

import database as db
from ui.pages.job_details import active_job_return_event
from ui.pages.other_work_request import _external_work_status

from services.planning import build_planning_view_model


def set_normal_workday(work_day):
    if not db.get_daily_workday_type(work_day):
        db.set_daily_workday_type(work_day, "NORMAL", "Test", "PLN")


def set_approved_headcount(dept, count):
    """Set an explicit approved baseline so tests do not depend on test order."""
    try:
        db.create_admin_account("admin", "CorrectHorseBattery12")
    except ValueError:
        pass
    token = db.admin_login("admin", "CorrectHorseBattery12")
    assert token
    db.set_department_approved(dept, count, token)


def test_wo_requires_work_request(today):
    with pytest.raises(ValueError):
        db.create_job("WO", today, "M", "no request", actor="PLN")


def test_work_order_issuance_requires_planning_and_preserves_original_requester(today):
    wr = db.create_wr(today, "REF", "M", "Work Order authorization",
                      tag_no="AUTH-WO-01", actor="REF")
    before = db.query("SELECT COUNT(*) AS n FROM jobs")[0]["n"]

    for actor in (None, "REF", "M", "OM"):
        with pytest.raises(ValueError, match="Only Planning can issue Work Orders"):
            db.create_job("WO", today, "M", "Unauthorized issue", wr_no=wr,
                          actor=actor, requesting_dept="OM", tag_no="AUTH-WO-01")
    assert db.query("SELECT COUNT(*) AS n FROM jobs")[0]["n"] == before

    with pytest.raises(ValueError, match="Work Request does not exist"):
        db.create_job("WO", today, "M", "Missing request",
                      wr_no="WR-NOT-FOUND", actor="PLN", requesting_dept="REF",
                      tag_no="AUTH-WO-01")

    first = db.create_job("WO", today, "M", "First assigned department",
                          wr_no=wr, actor="PLN", requesting_dept="OM",
                          tag_no="AUTH-WO-01")
    second = db.create_job("WO", today, "E", "Additional assigned department",
                           wr_no=wr, actor="PLN", requesting_dept="OM",
                           tag_no="AUTH-WO-01")

    assert db.get_job(first)["requesting_dept"] == "REF"
    assert db.get_job(second)["requesting_dept"] == "REF"
    assert db.get_job(first)["exec_dept"] == "M"
    assert db.get_job(second)["exec_dept"] == "E"
    assert db.query("SELECT requesting_dept FROM work_requests WHERE doc_no=?", (wr,))[0]["requesting_dept"] == "REF"


def test_follow_up_work_request_parent_job_is_visible_both_ways(today):
    original_wr = db.create_wr(today, "REF", "M", "Original repair",
                               tag_no="PARENT-WR-01", actor="REF")
    wo = db.create_job("WO", today, "M", "Original repair", wr_no=original_wr,
                       actor="PLN", requesting_dept="REF", tag_no="PARENT-WR-01")
    follow_up_wr = db.create_wr(today, "REF", "M", "Additional work discovered",
                                parent_job=wo, actor="REF")

    assert wo in db.related_docs(follow_up_wr)
    assert follow_up_wr in db.related_docs(wo)
    assert original_wr in db.related_docs(follow_up_wr)


def test_related_docs_resolves_legacy_linked_wo_pointer(today):
    wr = db.create_wr(today, "REF", "M", "Legacy WO pointer", tag_no="LEG-WO-01", actor="REF")
    wo = db.create_job("WO", today, "M", "Legacy WO pointer", wr_no=wr,
                       actor="PLN", requesting_dept="REF", tag_no="LEG-WO-01")

    # Simulate a legacy database where the WR stores linked_wo but the job lacks wr_no.
    with db.tx() as conn:
        conn.execute("UPDATE jobs SET wr_no=NULL WHERE doc_no=?", (wo,))

    assert wo in db.related_docs(wr)
    assert wr in db.related_docs(wo)
    assert not any(e["event"] == "WR_CREATED" for e in db.timeline(wo))
    assert any(e["event"] == "WO_ISSUED" and e["doc_no"] == wo
               for e in db.timeline(wo))


def test_related_docs_resolves_legacy_linked_sr_pointer(today):
    wr = db.create_wr(today, "REF", "M", "Legacy SR pointer", tag_no="LEG-SR-01", actor="REF")
    sr = db.create_sr(today, "PAINT", "Painting", "REF", wr_no=wr,
                      actor="PLN", executor="Timeline Vendor", tag_no="LEG-SR-01")

    # Simulate a legacy database where the WR stores linked_sr but the SR lacks wr_no.
    with db.tx() as conn:
        conn.execute("UPDATE service_requests SET wr_no=NULL WHERE doc_no=?", (sr,))

    assert sr in db.related_docs(wr)
    assert wr in db.related_docs(sr)
    assert not any(e["event"] == "WR_CREATED" for e in db.timeline(sr))
    assert any(e["event"] == "SR_ISSUED" and e["doc_no"] == sr
               for e in db.timeline(sr))


def test_timeline_actor_records_display_name_and_department(today):
    wr = db.create_wr(today, "REF", "M", "Timeline actor identity",
                      tag_no="TL-ACTOR-01", actor="REF")

    db.set_event_actor_identity("Test Operator", "PLN")
    try:
        with db.tx() as conn:
            db.log_event(conn, wr, "WR_STUDY", "PLN")
            db.log_event(conn, wr, "TIR_STUDIED", None, "Study action")
            db.log_event(conn, wr, "JOB_PROGRESS", "Test Operator", "50%")
            db.log_event(conn, wr, "JOB_AUTO_CLOSED", "SYSTEM", "System closure")
            db.log_event(conn, wr, "WR_STATUS", "OM", "External department reference")
    finally:
        db.set_event_actor_identity(None, None)

    rows = db.query("SELECT event, actor FROM events WHERE doc_no=? ORDER BY id", (wr,))
    actors = {row["event"]: row["actor"] for row in rows}
    assert actors["WR_STUDY"] == "Test Operator — PLN"
    assert actors["TIR_STUDIED"] == "Test Operator — PLN"
    assert actors["JOB_PROGRESS"] == "Test Operator — PLN"
    assert actors["JOB_AUTO_CLOSED"] == "SYSTEM"
    assert actors["WR_STATUS"] == "OM"
    assert actors["WR_CREATED"] == "REF"


def test_each_document_timeline_contains_only_its_own_events(today):
    wr = db.create_wr(today, "REF", "M", "Issue related documents",
                      tag_no="TL-ISSUE-01", actor="REF")
    wo = db.create_job("WO", today, "M", "Issue related documents", wr_no=wr,
                       actor="PLN", requesting_dept="REF", tag_no="TL-ISSUE-01")
    sr = db.create_sr(today, "PAINT", "Painting support", "REF", wr_no=wr,
                      actor="PLN", executor="Timeline Vendor", tag_no="TL-ISSUE-01")

    wr_events = db.timeline(wr)
    wo_events = db.timeline(wo)
    sr_events = db.timeline(sr)

    assert all(event["doc_no"] == wr for event in wr_events)
    assert all(event["doc_no"] == wo for event in wo_events)
    assert all(event["doc_no"] == sr for event in sr_events)

    # Each document retains its own issuance event; related documents do not
    # contribute their events to the current document's timeline.
    assert any(event["event"] == "WR_CONVERTED" for event in wr_events)
    assert not any(event["event"] == "WO_ISSUED" for event in wr_events)
    assert any(event["event"] == "WO_ISSUED" for event in wo_events)
    assert not any(event["event"] == "WR_CONVERTED" for event in wo_events)
    assert any(event["event"] == "WR_TO_SR" for event in wr_events)
    assert not any(event["event"] == "SR_ISSUED" for event in wr_events)
    assert any(event["event"] == "SR_ISSUED" for event in sr_events)
    assert not any(event["event"] == "WR_TO_SR" for event in sr_events)


def test_wr_to_wo_to_acceptance(today):
    wr = db.create_wr(today, "REF", "M", "Repair pump", tag_no="P-101", actor="REF")
    wo = db.create_job("WO", today, "M", "Repair pump", wr_no=wr, actor="PLN", requesting_dept="REF",
                       tag_no="P-101", est_hours=8.0)
    assert wo.startswith("WO-M-")
    with pytest.raises(ValueError):                      # stock check is required before execution
        db.set_job_status(wo, "O", 0, actor="M")
    db.set_stock_checked(wo, True, "M")
    db.set_job_status(wo, "O", 20, actor="M")
    # Approved headcount includes both available technicians and supervisors.
    supervisors = 2
    set_approved_headcount("M", 9)
    db.save_manpower(today, "M", actor_dept="M", technicians=4,
                     supervisors=supervisors, other=3)
    db.add_labor(wo, today, 3, 8, 16, 2, 0, actor_dept="M")
    db.set_job_status(wo, "C", 100, actor="M")
    with pytest.raises(ValueError, match="Only the requesting department"):
        db.accept_job(wo, "OM", True)
    with pytest.raises(ValueError, match="Only the requesting department"):
        db.accept_job(wo, None, True)
    db.accept_job(wo, "REF", True)
    with pytest.raises(ValueError):                      # closed after acceptance
        db.set_job_status(wo, "O", 10, actor="M")


def test_maintenance_can_only_reopen_completed_wo_on_completion_day(today, monkeypatch):
    tomorrow = today + timedelta(days=1)
    set_normal_workday(today)
    set_normal_workday(tomorrow)

    wr = db.create_wr(
        today, "REF", "M", "Same-day Work Order correction",
        tag_no="WO-SAME-DAY-REOPEN-01", actor="REF",
    )
    wo = db.create_job(
        "WO", today, "M", "Same-day Work Order correction",
        wr_no=wr, actor="PLN", requesting_dept="REF",
        tag_no="WO-SAME-DAY-REOPEN-01",
    )
    db.set_stock_checked(wo, True, actor="M")
    db.set_job_status(wo, "O", 40, actor="M")
    db.set_job_status(wo, "C", 100, remarks="Initially marked complete", actor="M")

    with pytest.raises(ValueError, match="reason when reopening"):
        db.set_job_status(wo, "O", 90, actor="M")

    db.set_job_status(
        wo, "O", 90, remarks="Correcting the completion status today", actor="M"
    )
    assert db.get_job(wo)["status"] == "O"
    assert any(event["event"] == "JOB_REOPENED" for event in db.timeline(wo))

    db.set_job_status(wo, "C", 100, remarks="Completed again", actor="M")
    next_day_time = datetime.combine(tomorrow, datetime.min.time()).replace(hour=9)
    monkeypatch.setattr(db, "NOW_FN", lambda: next_day_time)

    with pytest.raises(ValueError, match="only reopen a completed Work Order on the day"):
        db.set_job_status(
            wo, "O", 90, remarks="Attempted next-day reopening",
            on_date=tomorrow, actor="M",
        )

    # The requester-return workflow remains available after the completion day.
    db.accept_job(
        wo, "REF", False,
        "Additional corrective work is required",
    )
    assert db.get_job(wo)["status"] == "O"
    assert db.get_job(wo)["completed_at"] is None


def test_material_availability_decision_sets_pending_or_starts_execution(today):
    wr = db.create_wr(today, "REF", "M", "Material availability decision",
                      tag_no="MATERIAL-DECISION-01", actor="REF")
    wo = db.create_job("WO", today, "M", "Material availability decision",
                       wr_no=wr, actor="PLN", requesting_dept="REF",
                       tag_no="MATERIAL-DECISION-01")

    with pytest.raises(ValueError, match="reason"):
        db.confirm_work_order_materials(wo, False, actor="M")

    reason = "Required seal kit is not available in stores"
    db.confirm_work_order_materials(wo, False, reason=reason, actor="M")
    pending = db.get_job(wo)
    assert pending["status"] == "P"
    assert pending["stock_checked"] == 0
    assert pending["remarks"] == reason
    events = db.timeline(wo)
    assert not any(event["event"] == "WO_MATERIALS_UNAVAILABLE" for event in events)
    assert any(
        event["event"] == "JOB_PENDING"
        and event["field"] == "Execution readiness: Materials / Spare Parts"
        for event in events
    )

    db.confirm_work_order_materials(wo, True, actor="M")
    started = db.get_job(wo)
    assert started["status"] == "O"
    assert started["stock_checked"] == 1
    assert started["remarks"] in (None, "")
    events = db.timeline(wo)
    assert any(event["event"] == "WO_MATERIALS_AVAILABLE" for event in events)
    assert any(event["event"] == "JOB_STARTED" for event in events)


def test_pending_reason_is_cleared_from_current_work_order_when_resumed(today):
    set_normal_workday(today)
    wr = db.create_wr(today, "REF", "M", "Pending reason lifecycle",
                      tag_no="PENDING-REASON-01", actor="REF")
    wo = db.create_job("WO", today, "M", "Pending reason lifecycle",
                       wr_no=wr, actor="PLN", requesting_dept="REF",
                       tag_no="PENDING-REASON-01")
    db.confirm_work_order_materials(wo, True, actor="M")
    reason = "Waiting for operating unit isolation"
    db.set_job_status(wo, "P", progress=25, remarks=reason, actor="M")
    assert db.get_job(wo)["remarks"] == reason

    db.set_job_status(wo, "O", progress=25, remarks=reason, actor="M")
    resumed = db.get_job(wo)
    assert resumed["status"] == "O"
    assert resumed["remarks"] in (None, "")
    events = db.timeline(wo)
    assert any(event["event"] == "JOB_PENDING" and event["note"] == reason for event in events)
    assert any(event["event"] == "JOB_STARTED" for event in events)


def test_execution_readiness_categories_are_validated_and_logged(today):
    wr = db.create_wr(today, "REF", "M", "Readiness category",
                      tag_no="READINESS-CATEGORY-01", actor="REF")
    wo = db.create_job("WO", today, "M", "Readiness category",
                       wr_no=wr, actor="PLN", requesting_dept="REF",
                       tag_no="READINESS-CATEGORY-01")
    with pytest.raises(ValueError, match="valid execution-readiness category"):
        db.confirm_work_order_materials(
            wo, False, reason="Crane is not available", actor="M", category="Invalid"
        )

    reason = "Required lifting equipment has not been mobilized"
    db.confirm_work_order_materials(
        wo, False, reason=reason, actor="M", category="Tools / Equipment"
    )
    pending = db.get_job(wo)
    assert pending["status"] == "P"
    assert pending["stock_checked"] == 0
    assert pending["remarks"] == reason
    events = db.timeline(wo)
    blocked = next(event for event in events if event["event"] == "JOB_PENDING")
    assert blocked["field"] == "Execution readiness: Tools / Equipment"
    assert blocked["new_value"] == "Pending — execution not ready"
    assert blocked["note"] == reason


def test_planning_home_shows_new_unacted_work_order_as_new(today):
    wr = db.create_wr(today, "REF", "M", "New Work Order display",
                      tag_no="NEW-WO-DISPLAY-01", actor="REF")
    wo = db.create_job("WO", today, "M", "New Work Order display",
                       wr_no=wr, actor="PLN", requesting_dept="REF",
                       tag_no="NEW-WO-DISPLAY-01")

    model = build_planning_view_model(
        cdb=lambda name: db.planning_overview(),
        db=db,
        job_rows=[],
        fmt_prio=lambda value: value or "—",
        fmt_status=lambda value: value or "—",
    )
    order = next(item for item in model["open_work_orders"]
                 if item.get("reference") == wo)
    document = next(item for item in model["open_execution_documents"]
                    if item.get("reference") == wo)
    alert = next(item for item in model["needs_attention"]
                 if item.get("reference") == wo)

    assert order["status"] == "New"
    assert order["status_key"] == "awaiting_readiness"
    assert document["status"] == "New"
    assert alert["reason"] == "New Work Order"


def test_planning_needs_attention_shows_material_pending_reason(today):
    wr = db.create_wr(today, "REF", "M", "Planning material follow-up",
                      tag_no="PLANNING-MATERIAL-01", actor="REF")
    wo = db.create_job("WO", today, "M", "Planning material follow-up",
                       wr_no=wr, actor="PLN", requesting_dept="REF",
                       tag_no="PLANNING-MATERIAL-01")
    reason = "Special bearing is not available"
    db.confirm_work_order_materials(wo, False, reason=reason, actor="M")
    from services.planning import _continuous_pending_starts
    assert _continuous_pending_starts(db, [db.get_job(wo)]) == {}

    model = build_planning_view_model(
        cdb=lambda name: db.planning_overview(),
        db=db,
        job_rows=[],
        fmt_prio=lambda value: value or "—",
        fmt_status=lambda value: value or "—",
    )
    order = next(item for item in model["open_work_orders"]
                 if item.get("reference") == wo)
    assert order["status"] == "Pending"
    assert order["status_key"] == "readiness_blocked"
    alert = next(item for item in model["needs_attention"]
                 if item.get("reference") == wo)
    assert "execution not ready" in alert["reason"].lower()
    assert "Materials / Spare Parts" in alert["notes"]
    assert reason in alert["notes"]
    assert alert["duration_days"] is not None
    assert model["long_suspended"] == 0


def test_unaccepted_work_order_is_not_automatically_closed(today):
    wr = db.create_wr(today, "REF", "M", "No administrative closure",
                      tag_no="NO-AUTO-CLOSE-01", actor="REF")
    wo = db.create_job("WO", today, "M", "No administrative closure",
                       wr_no=wr, actor="PLN", requesting_dept="REF",
                       tag_no="NO-AUTO-CLOSE-01")
    db.set_stock_checked(wo, True, actor="M")
    db.set_job_status(wo, "O", 50, actor="M")
    db.set_job_status(wo, "C", 100, remarks="Work completed", actor="M")
    with db.tx() as conn:
        conn.execute(
            "UPDATE jobs SET completed_at=? WHERE doc_no=?",
            ((datetime.now() - timedelta(days=30)).isoformat(timespec="seconds"), wo),
        )

    assert db.auto_close_unaccepted_jobs(now=datetime.now() + timedelta(days=30)) == 0
    job = db.get_job(wo)
    assert job["status"] == "C"
    assert job["accepted_date"] is None
    assert job["auto_closed_at"] is None


def test_job_return_reason_is_visible_and_return_history_is_preserved(today):
    wr = db.create_wr(today, "REF", "M", "Requester return reason",
                      tag_no="RETURN-REASON-01", actor="REF")
    wo = db.create_job("WO", today, "M", "Requester return reason",
                       wr_no=wr, actor="PLN", requesting_dept="REF",
                       tag_no="RETURN-REASON-01")
    db.set_stock_checked(wo, True, actor="M")
    db.set_job_status(wo, "O", 25, actor="M")

    first_reason = "Equipment was not tested under operating conditions"
    db.set_job_status(wo, "C", 100, remarks="Initial work completion", actor="M")
    db.accept_job(wo, "REF", False, first_reason)

    events = db.timeline(wo)
    assert active_job_return_event(events, wo)["note"] == first_reason

    second_reason = "Leak remains at the flange connection"
    db.set_job_status(wo, "C", 100, remarks="Follow-up completion", actor="M")
    db.accept_job(wo, "REF", False, second_reason)

    events = db.timeline(wo)
    returned = [event for event in events if event["event"] == "JOB_RETURNED"]
    assert [event["note"] for event in returned] == [first_reason, second_reason]
    assert active_job_return_event(events, wo)["note"] == second_reason

    db.set_job_status(wo, "C", 100, remarks="Corrective work completed", actor="M")
    events = db.timeline(wo)
    assert active_job_return_event(events, wo) is None
    assert [event["note"] for event in events if event["event"] == "JOB_RETURNED"] == [
        first_reason, second_reason
    ]


def test_labor_entry_updates_existing_job_date_instead_of_duplicate(today):
    # Use a separate date so records from other workflow tests cannot affect capacity.
    work_day = today + timedelta(days=9100)
    set_normal_workday(work_day)
    supervisors = 1
    set_approved_headcount("M", 9)
    wr = db.create_wr(work_day, "REF", "M", "Repair pump", tag_no="P-104", actor="REF")
    wo = db.create_job("WO", work_day, "M", "Repair pump", wr_no=wr, actor="PLN",
                       requesting_dept="REF", est_hours=8.0)
    db.save_manpower(work_day, "M", actor_dept="M", technicians=4,
                     supervisors=supervisors, other=4)
    db.add_labor(wo, work_day, 0, 0, 10, 0, 0, "First entry", actor_dept="M")
    db.add_labor(wo, work_day, 0, 2, 12, 1, 0, "Corrected entry", actor_dept="M")
    rows = db.query("SELECT * FROM labor_log WHERE job_no=? AND work_date=?",
                    (wo, work_day.isoformat()))
    assert len(rows) == 1
    assert rows[0]["spv_hours"] == 2
    assert rows[0]["tech_hours"] == 12
    assert rows[0]["ot_hours"] == 1
    assert rows[0]["note"] == "Corrected entry"


def test_service_request_only_from_planning_and_preserves_original_requester(today):
    wr = db.create_wr(today, "REF", "M", "Need scaffolding", tag_no="P-102", actor="REF")
    before = db.query("SELECT COUNT(*) AS n FROM service_requests")[0]["n"]

    for actor in (None, "REF", "M", "OM"):
        with pytest.raises(ValueError, match="Service Requests are issued by Planning only"):
            db.create_sr(today, "SCAFFOLD", "Unauthorized issue", "OM",
                         wr_no=wr, actor=actor, executor="A", tag_no="P-102")
    assert db.query("SELECT COUNT(*) AS n FROM service_requests")[0]["n"] == before

    with pytest.raises(ValueError, match="Work Request does not exist"):
        db.create_sr(today, "SCAFFOLD", "Missing request", "REF",
                     wr_no="WR-NOT-FOUND", actor="PLN", executor="A",
                     tag_no="P-102")

    first = db.create_sr(today, "SCAFFOLD", "First service", "OM",
                         wr_no=wr, actor="PLN", executor="A", tag_no="P-102")
    second = db.create_sr(today, "SCAFFOLD", "Additional service", "OM",
                          wr_no=wr, actor="PLN", executor="B", tag_no="P-102")
    assert first.startswith("SR-PLN-")
    assert second.startswith("SR-PLN-")
    rows = db.query("SELECT doc_no, requesting_dept FROM service_requests"
                    " WHERE doc_no IN (?,?) ORDER BY doc_no", (first, second))
    assert len(rows) == 2
    assert all(row["requesting_dept"] == "REF" for row in rows)
    assert db.query("SELECT requesting_dept FROM work_requests WHERE doc_no=?",
                    (wr,))[0]["requesting_dept"] == "REF"


def test_job_card_is_closed_manually_by_requesting_production(today):
    jc = db.create_job("JC", today, "M", "minor repair", requesting_dept="REF",
                       actor="REF", tag_no="P-103")
    for actor in ("M", "PLN", "OM", None):
        with pytest.raises(ValueError, match="Only the requesting Production department"):
            db.close_job_card(jc, "Work completed", actor)
    with pytest.raises(ValueError, match="outcome note"):
        db.close_job_card(jc, "   ", "REF")

    db.close_job_card(jc, "Work completed; remaining inspection required", "REF")
    saved = db.get_job(jc)
    assert saved["status"] == "C"
    assert saved["accepted_date"] is None
    assert saved["close_note"] == "Work completed; remaining inspection required"
    assert db.is_job_closed(jc)
    assert any(e["event"] == "JC_CLOSED_BY_PRODUCTION" for e in db.timeline(jc))
    requester_item = next(item for item in db.my_items("REF") if item["doc_no"] == jc)
    assert requester_item["stage"] == "Closed by Production"
    assert requester_item["progress"] is None
    assert requester_item["awaiting"] == []
    daily_row = next(row for row in db.daily_report("M", today) if row["doc_no"] == jc)
    assert daily_row["status"] == "C"
    assert daily_row["progress"] is None
    assert daily_row["remarks"] == "Work completed; remaining inspection required"
    with pytest.raises(ValueError, match="requester acceptance does not apply"):
        db.accept_job(jc, actor="REF", accept=True)

    with pytest.raises(ValueError, match="already closed"):
        db.close_job_card(jc, "Duplicate closure", "REF")
    with pytest.raises(ValueError, match="closed by Production"):
        db.add_labor(jc, today, tech_hours=1, actor_dept="M")

    # A follow-up Work Request is a separate document and is not source-linked.
    with pytest.raises(ValueError, match="cannot be parent documents"):
        db.create_wr(today, "REF", "M", "Improperly linked request",
                     parent_job=jc, tag_no="P-103", actor="REF")
    wr = db.create_wr(today, "REF", "M", "Further repair", tag_no="P-103", actor="REF")
    assert db.query("SELECT src_jc FROM work_requests WHERE doc_no=?", (wr,))[0]["src_jc"] is None
    with pytest.raises(ValueError, match="independently"):
        db.link_wr_to_jc(wr, jc, "REF")
    with pytest.raises(ValueError, match="closed manually"):
        db.close_job_planning(jc, "WELD", "Legacy", "M")


def test_job_card_is_not_closed_automatically_at_end_of_day_or_later(today):
    jc = db.create_job("JC", today, "E", "motor", requesting_dept="OM", actor="OM", tag_no="M-1")
    end_of_day = datetime(today.year, today.month, today.day, 23, 59)
    next_day = end_of_day + timedelta(days=1)

    assert db.jc_auto_close(end_of_day) == 0
    assert db.jc_auto_close(next_day) == 0

    job = db.get_job(jc)
    assert job["status"] == "P"
    assert job["close_reason"] is None
    assert job["accepted_date"] is None
    assert job["auto_closed_at"] is None
    assert not any(event["event"] == "JC_AUTO_CLOSED" for event in db.timeline(jc))


def test_settings_roundtrip():
    old_shift = db.get_setting("shift_hours")
    old_target = db.get_setting("util_target")
    old_admin_min = db.get_setting("supervisor_admin_min_hours")
    try:
        db.create_admin_account("admin", "CorrectHorseBattery12")
    except ValueError:
        pass
    admin = db.admin_login("admin", "CorrectHorseBattery12")
    assert admin
    db.admin_set_labor_settings(
        admin, shift_hours=6, util_target=85, supervisor_admin_min_hours=2.5
    )
    assert db.get_setting("shift_hours") == 6
    assert db.get_setting("util_target") == 85
    assert db.get_setting("supervisor_admin_min_hours") == 2.5
    db.admin_set_labor_settings(
        admin, shift_hours=old_shift, util_target=old_target,
        supervisor_admin_min_hours=old_admin_min,
    )
    db.admin_logout(admin)



def test_service_request_progress_acceptance_and_return(today):
    wr = db.create_wr(today, "REF", "M", "Thermal insulation", tag_no="V-205", actor="REF")
    sr = db.create_sr(today, "INSUL", "Apply thermal insulation", "REF",
                      wr_no=wr, actor="PLN", executor="Insulation Contractor",
                      tag_no="V-205")
    assert db.query("SELECT service_type FROM service_requests WHERE doc_no=?", (sr,))[0]["service_type"] == "INSUL"

    db.set_sr_status(sr, "O", actor="PLN", progress=45)
    row = db.query("SELECT status, progress FROM service_requests WHERE doc_no=?", (sr,))[0]
    assert row["status"] == "O" and row["progress"] == 45
    assert "SR_PROGRESS" in [e["event"] for e in db.timeline(sr)]

    with pytest.raises(ValueError):
        db.set_sr_status(sr, "P", actor="PLN", progress=45)

    with pytest.raises(ValueError, match="completing a Service Request without recorded work hours"):
        db.set_sr_status(sr, "C", actor="PLN")
    db.set_sr_status(sr, "C",
                     remarks="Service completed; no separate labor hours were recorded",
                     actor="PLN", delay_evaluation="Service Delivered on Time")
    row = db.query("SELECT status, progress, accepted_date FROM service_requests WHERE doc_no=?", (sr,))[0]
    assert row["status"] == "C" and row["progress"] == 100 and row["accepted_date"] is None
    requester_item = next(x for x in db.my_items("REF") if x["doc_no"] == wr)
    assert sr in requester_item["awaiting_sr"]

    with pytest.raises(ValueError, match="Only the requesting department"):
        db.accept_sr(sr, "OM", True)
    with pytest.raises(ValueError, match="Only the requesting department"):
        db.accept_sr(sr, None, True)
    with pytest.raises(ValueError):
        db.accept_sr(sr, "REF", False, "")

    db.accept_sr(sr, "REF", False, "Insulation thickness is incomplete")
    row = db.query("SELECT status, progress, accepted_date FROM service_requests WHERE doc_no=?", (sr,))[0]
    assert row["status"] == "O" and row["progress"] == 90 and row["accepted_date"] is None
    returned = [e for e in db.timeline(sr) if e["event"] == "SR_RETURNED"]
    assert returned and returned[-1]["note"] == "Insulation thickness is incomplete"

    db.set_sr_status(sr, "C", remarks="Service completed; no separate labor hours were required", actor="PLN", delay_evaluation="Service Delivered on Time")
    db.accept_sr(sr, "REF", True)
    row = db.query("SELECT accepted_date, accepted_by FROM service_requests WHERE doc_no=?", (sr,))[0]
    assert row["accepted_date"] and row["accepted_by"] == "REF"
    with pytest.raises(ValueError):
        db.set_sr_status(sr, "O", actor="PLN")


def test_daily_report_excludes_jobs_that_start_after_selected_date(today):
    from datetime import timedelta

    job_no = db.create_job(
        "JC", today, "M", "Future-start report filter test",
        actor="REF", requesting_dept="REF", tag_no="DAILY-FUTURE-01",
    )
    later_start = today + timedelta(days=1)
    with db.tx() as conn:
        conn.execute(
            "UPDATE jobs SET status='O', start_date=? WHERE doc_no=?",
            (later_start.isoformat(), job_no),
        )

    before_start = {row["doc_no"]: row for row in db.daily_report("M", today)}[job_no]
    on_start = {row["doc_no"]: row for row in db.daily_report("M", later_start)}[job_no]
    assert before_start["status"] == "O"
    assert before_start["progress"] is None
    assert before_start["start_date"] is None
    assert on_start["doc_no"] == job_no


def test_legacy_auto_closed_job_card_is_open_before_legacy_closure_date(today):
    from datetime import timedelta

    jc = db.create_job(
        "JC", today, "M", "Legacy automatic closure reporting test",
        actor="REF", requesting_dept="REF", tag_no="JC-LEGACY-AUTO-01",
    )
    closure_date = today + timedelta(days=1)
    with db.tx() as conn:
        conn.execute(
            "UPDATE jobs SET status='C', close_reason='AUTO', auto_closed_at=?, "
            "completed_at=?, end_date=? WHERE doc_no=?",
            (closure_date.isoformat() + "T23:59:00",
             closure_date.isoformat() + "T23:59:00",
             closure_date.isoformat(), jc),
        )

    before_closure = {
        row["doc_no"]: row for row in db.daily_report("M", today)
    }[jc]
    on_closure = {
        row["doc_no"]: row for row in db.daily_report("M", closure_date)
    }[jc]
    requester_item = next(item for item in db.my_items("REF") if item["doc_no"] == jc)

    assert before_closure["status"] == "O"
    assert before_closure["progress"] is None
    assert on_closure["status"] == "C"
    assert on_closure["progress"] is None
    assert requester_item["stage"] == "Closed automatically — legacy historical record"


def test_open_job_card_has_one_open_requester_status():
    stage, label = db.job_stage({
        "doc_type": "JC",
        "status": "P",
        "close_reason": None,
        "auto_closed_at": None,
    })
    assert stage == 4
    assert label == "Open"


def test_legacy_job_card_auto_close_text_is_not_attributed_to_production():
    stage, label = db.job_stage({
        "doc_type": "JC",
        "status": "C",
        "close_reason": "Closed automatically — work not completed by end of day",
        "auto_closed_at": None,
    })
    assert stage == 6
    assert label == "Closed automatically — legacy historical record"


def test_daily_report_uses_status_and_progress_as_of_selected_date(today):
    from datetime import timedelta

    wr_no = db.create_wr(
        today, "REF", "M", "Historical daily report snapshot test",
        actor="REF", tag_no="DAILY-HISTORY-01",
    )
    job_no = db.create_job(
        "WO", today, "M", "Historical daily report snapshot test",
        actor="PLN", requesting_dept="REF", wr_no=wr_no,
        tag_no="DAILY-HISTORY-01",
    )
    next_day = today + timedelta(days=1)
    with db.tx() as conn:
        conn.execute(
            "UPDATE jobs SET status='P', progress=75, start_date=?, end_date=NULL WHERE doc_no=?",
            (today.isoformat(), job_no),
        )
        conn.execute(
            "INSERT INTO events(doc_no,ts,event,old_value,new_value) VALUES(?,?,?,?,?)",
            (job_no, today.isoformat() + "T10:00:00", "JOB_STATUS", "P", "O"),
        )
        conn.execute(
            "INSERT INTO events(doc_no,ts,event,old_value,new_value) VALUES(?,?,?,?,?)",
            (job_no, today.isoformat() + "T11:00:00", "JOB_PROGRESS", "0", "25"),
        )
        conn.execute(
            "INSERT INTO events(doc_no,ts,event,old_value,new_value) VALUES(?,?,?,?,?)",
            (job_no, next_day.isoformat() + "T10:00:00", "JOB_STATUS", "O", "P"),
        )
        conn.execute(
            "INSERT INTO events(doc_no,ts,event,old_value,new_value) VALUES(?,?,?,?,?)",
            (job_no, next_day.isoformat() + "T11:00:00", "JOB_PROGRESS", "25", "75"),
        )

    first_day = {row["doc_no"]: row for row in db.daily_report("M", today)}[job_no]
    second_day = {row["doc_no"]: row for row in db.daily_report("M", next_day)}[job_no]
    assert first_day["status"] == "O"
    assert first_day["progress"] == 25
    assert second_day["status"] == "P"
    assert second_day["progress"] == 75


def test_daily_report_replays_requester_return_and_recompletion(today, monkeypatch):
    day_two = today + timedelta(days=1)
    day_three = today + timedelta(days=2)

    wr = db.create_wr(
        today, "REF", "M", "Daily report requester return history",
        tag_no="DAILY-RETURN-01", actor="REF",
    )
    wo = db.create_job(
        "WO", today, "M", "Daily report requester return history",
        wr_no=wr, actor="PLN", requesting_dept="REF",
        tag_no="DAILY-RETURN-01",
    )
    db.set_stock_checked(wo, True, actor="M")

    for work_day in (day_two, day_three):
        set_normal_workday(work_day)

    def set_clock(work_day, hour=9):
        fixed_now = datetime.combine(work_day, datetime.min.time()).replace(hour=hour)
        monkeypatch.setattr(db, "NOW_FN", lambda value=fixed_now: value)

    def record_hours(work_day, hours):
        with db.tx() as conn:
            conn.execute(
                "INSERT INTO labor_log(job_no,work_date,workers,spv_hours,tech_hours,"
                "ot_hours,cont_hours) VALUES(?,?,1,0,?,0,0)",
                (wo, work_day.isoformat(), hours),
            )

    # Day 1: execution starts at 0%; five technician hours are recorded.
    set_clock(today)
    db.set_job_status(wo, "O", 0, on_date=today, actor="M")
    record_hours(today, 5)

    # Day 2: the work is completed at 100%, then returned by the requester.
    set_clock(day_two)
    record_hours(day_two, 10)
    db.set_job_status(wo, "C", 100, on_date=day_two, actor="M")
    db.accept_job(
        wo, "REF", False,
        "A remaining item needs corrective work",
    )

    # Day 3: the corrective work is completed and progress returns to 100%.
    set_clock(day_three)
    record_hours(day_three, 3)
    db.set_job_status(wo, "C", 100, on_date=day_three, actor="M")

    first_day = {row["doc_no"]: row for row in db.daily_report("M", today)}[wo]
    second_day = {row["doc_no"]: row for row in db.daily_report("M", day_two)}[wo]
    third_day = {row["doc_no"]: row for row in db.daily_report("M", day_three)}[wo]

    assert (first_day["status"], first_day["progress"], first_day["tech"]) == ("O", 0, 5)
    assert (second_day["status"], second_day["progress"], second_day["tech"]) == ("O", 90, 10)
    assert (third_day["status"], third_day["progress"], third_day["tech"]) == ("C", 100, 3)


def test_daily_report_distinguishes_awaiting_acceptance_from_closed(today, monkeypatch):
    day_one = today + timedelta(days=12000)
    day_two = day_one + timedelta(days=1)
    day_three = day_one + timedelta(days=2)
    for work_day in (day_one, day_two, day_three):
        set_normal_workday(work_day)

    def set_clock(work_day, hour=9):
        fixed_now = datetime.combine(work_day, datetime.min.time()).replace(hour=hour)
        monkeypatch.setattr(db, "NOW_FN", lambda value=fixed_now: value)

    set_clock(day_one)
    wr = db.create_wr(
        day_one, "REF", "M", "Daily report acceptance state",
        tag_no="DAILY-ACCEPT-STATE-01", actor="REF",
    )
    wo = db.create_job(
        "WO", day_one, "M", "Daily report acceptance state",
        wr_no=wr, actor="PLN", requesting_dept="REF",
        tag_no="DAILY-ACCEPT-STATE-01",
    )

    set_clock(day_one)
    db.set_stock_checked(wo, True, actor="M")
    db.set_job_status(wo, "O", 0, on_date=day_one, actor="M")

    set_clock(day_two)
    db.set_job_status(
        wo, "C", 100, remarks="Execution completed; no hours recorded on the completion date",
        on_date=day_two, actor="M",
    )
    awaiting = {
        row["doc_no"]: row for row in db.daily_report("M", day_two)
    }[wo]
    assert awaiting["status_label"] == "Awaiting Acceptance"

    set_clock(day_three)
    db.accept_job(wo, "REF", True)
    historical = {
        row["doc_no"]: row for row in db.daily_report("M", day_two)
    }[wo]
    closed = {
        row["doc_no"]: row for row in db.daily_report("M", day_three)
    }[wo]

    assert historical["status_label"] == "Awaiting Acceptance"
    assert closed["status_label"] == "Complete"


def test_daily_report_available_hours_breakdown(today):
    work_day = today + timedelta(days=100)
    set_normal_workday(work_day)
    set_approved_headcount("M", 3)
    db.save_manpower(work_day, "M", actor_dept="M", technicians=2, supervisors=1, contract=3)
    cap = db.get_daily_labor_capacity(work_day, "M")
    shift = db.get_setting("shift_hours")
    assert cap["capacity"] == 2 * shift
    assert cap["contractor_capacity"] == 3 * shift
    assert cap["supervisor_capacity"] == 1 * shift
    assert cap["supervisor_limit"] == shift
    assert cap["supervisor_admin_hours"] == shift
    assert cap["supervisor_admin_target"] == 2



def test_work_group_remains_open_until_requester_accepts_service():
    pending_acceptance = [{"status": "C", "closed": False, "progress": 100}]
    accepted = [{"status": "C", "closed": True, "progress": 100}]
    assert db.suggest_group_status(pending_acceptance) == "O"
    assert db.suggest_group_status(accepted) == "C"



def test_job_card_rejects_spare_parts(today):
    jc = db.create_job("JC", today, "M", "Minor repair", tag_no="JC-TEST-01", requesting_dept="REF", actor="REF")
    with pytest.raises(ValueError, match="Spare parts cannot be recorded against a Job Card"):
        db.add_spare(jc, "SP-1", "Bearing", "EA", 1)


def test_work_order_spare_parts_require_assigned_maintenance_department(today):
    wr = db.create_wr(today, "REF", "M", "Spare part authorization",
                      tag_no="AUTH-SPARE-01", actor="REF")
    wo = db.create_job("WO", today, "M", "Spare part authorization", wr_no=wr,
                       actor="PLN", requesting_dept="REF", tag_no="AUTH-SPARE-01")

    for actor_dept in (None, "E", "PLN"):
        with pytest.raises(ValueError, match="assigned maintenance department"):
            db.add_spare(wo, "SP-AUTH-01", "Bearing", "EA", 1,
                         actor="Unauthorized User", actor_dept=actor_dept)

    assert not db.query("SELECT 1 FROM spare_parts WHERE job_no=?", (wo,))
    db.add_spare(wo, "SP-AUTH-01", "Bearing", "EA", 1,
                 actor="Mechanical User", actor_dept="M")
    assert db.query("SELECT 1 FROM spare_parts WHERE job_no=?", (wo,))


def test_service_request_materials_require_planning_actor(today):
    wr = db.create_wr(today, "REF", "M", "SR material authorization",
                      tag_no="AUTH-SRMAT-01", actor="REF")
    sr = db.create_sr(today, "PAINT", "Painting", "REF", wr_no=wr,
                      actor="PLN", executor="Material Vendor", tag_no="AUTH-SRMAT-01")

    for actor in (None, "OM", "M"):
        with pytest.raises(ValueError, match="Only Planning can record materials"):
            db.add_sr_material(sr, "MAT-AUTH-01", "Paint", "L", 5, actor=actor)

    assert not db.query("SELECT 1 FROM sr_materials WHERE sr_no=?", (sr,))
    db.add_sr_material(sr, "MAT-AUTH-01", "Paint", "L", 5, actor="PLN")
    assert db.query("SELECT 1 FROM sr_materials WHERE sr_no=?", (sr,))



def test_service_request_daily_hours_require_planning_actor(today):
    wr = db.create_wr(today, "REF", "M", "SR labor authorization",
                      tag_no="AUTH-SR-HOURS-01", actor="REF")
    sr = db.create_sr(today, "PAINT", "Painting", "REF", wr_no=wr,
                      actor="PLN", executor="Labor Vendor", tag_no="AUTH-SR-HOURS-01")

    for actor_dept in (None, "OM", "M"):
        with pytest.raises(ValueError, match="Only Planning can record or modify Service Request hours"):
            db.set_sr_daily_hours(sr, today, workers=2, hours=6,
                                  actor="Unauthorized User", actor_dept=actor_dept)

    assert not db.query("SELECT 1 FROM sr_labor_log WHERE sr_no=?", (sr,))
    db.set_sr_daily_hours(sr, today, workers=2, hours=6, note="Painting crew",
                          actor="Planning User", actor_dept="PLN")
    row = db.query("SELECT workers, hours, note FROM sr_labor_log WHERE sr_no=?",
                   (sr,))[0]
    assert row["workers"] == 2 and row["hours"] == 6
    assert row["note"] == "Painting crew"
    assert "SR_LABOR_RECORDED" in [e["event"] for e in db.timeline(sr)]

def test_job_card_rejects_service_request_link(today):
    jc = db.create_job("JC", today, "M", "Minor repair", tag_no="JC-TEST-01", requesting_dept="REF", actor="REF")
    wr = db.create_wr(today, "REF", "M", "Additional service", tag_no="JC-TEST-01", actor="REF")
    with pytest.raises(ValueError, match="Service Request cannot be linked to a Job Card"):
        db.create_sr(today, "SCAFFOLD", "Scaffolding", "REF", job_no=jc,
                     wr_no=wr, actor="PLN", executor="Vendor A")


def test_job_card_labor_must_be_on_issue_date(today):
    jc = db.create_job("JC", today, "M", "Minor repair", tag_no="JC-TEST-01", requesting_dept="REF", actor="REF")
    with pytest.raises(ValueError, match="Job Card is valid for its issue date only"):
        db.add_labor(jc, today + timedelta(days=1), tech_hours=1, actor_dept="M")


def test_job_card_does_not_use_work_order_status_or_progress(today):
    jc = db.create_job("JC", today, "M", "Minor repair", tag_no="JC-TEST-01",
                       requesting_dept="REF", actor="REF")
    with pytest.raises(ValueError, match="do not use status or progress"):
        db.set_job_status(jc, "O", 10, on_date=today, actor="M")
    next_day = today + timedelta(days=1)
    set_normal_workday(next_day)
    with pytest.raises(ValueError, match="do not use status or progress"):
        db.set_job_status(jc, "O", 10, on_date=next_day, actor="M")


def test_workflow_status_updates_require_authorized_department(today):
    wr = db.create_wr(today, "REF", "M", "Role protection", tag_no="AUTH-01", actor="REF")
    wo = db.create_job("WO", today, "M", "Role protection", wr_no=wr,
                       actor="PLN", requesting_dept="REF", tag_no="AUTH-01")

    with pytest.raises(ValueError, match="assigned maintenance department"):
        db.set_job_status(wo, "P", remarks="Awaiting permit", actor="E")
    with pytest.raises(ValueError, match="assigned maintenance department"):
        db.set_job_status(wo, "P", remarks="Awaiting permit")
    db.set_job_status(wo, "P", remarks="Awaiting permit", actor="M")

    jc = db.create_job("JC", today, "M", "Daily job card", requesting_dept="REF",
                       actor="REF", tag_no="AUTH-JC-01")
    with pytest.raises(ValueError, match="do not use status or progress"):
        db.set_job_status(jc, "P", remarks="Awaiting access", actor="M")


def test_work_request_review_requires_planning(today):
    wr = db.create_wr(today, "REF", "M", "Review role protection",
                      tag_no="AUTH-WR-01", actor="REF")
    with pytest.raises(ValueError, match="Only Planning"):
        db.wr_review(wr, "STUDY", actor="REF")
    with pytest.raises(ValueError, match="Only Planning"):
        db.wr_review(wr, "STUDY")
    db.wr_review(wr, "STUDY", actor="PLN")
    assert db.query("SELECT status FROM work_requests WHERE doc_no=?", (wr,))[0]["status"] == "STUDY"


def test_work_request_status_updates_require_planning_and_review_states(today):
    wr = db.create_wr(today, "REF", "M", "WR status authorization",
                      tag_no="AUTH-WR-STATUS-01", actor="REF")

    for actor in (None, "REF", "OM", "M"):
        with pytest.raises(ValueError, match="Only Planning"):
            db.set_wr_status(wr, "STUDY", actor=actor)
    assert db.query("SELECT status FROM work_requests WHERE doc_no=?", (wr,))[0]["status"] == "NEW"

    for status in ("REJECTED", "CONVERTED", "SERVICE", "INVALID"):
        with pytest.raises(ValueError, match="must be NEW or STUDY"):
            db.set_wr_status(wr, status, actor="PLN")
    assert db.query("SELECT status FROM work_requests WHERE doc_no=?", (wr,))[0]["status"] == "NEW"

    db.set_wr_status(wr, "STUDY", actor="PLN", note="Planning review started")
    row = db.query("SELECT status FROM work_requests WHERE doc_no=?", (wr,))[0]
    assert row["status"] == "STUDY"
    event = [e for e in db.timeline(wr) if e["event"] == "WR_STATUS"][-1]
    assert event["actor"] == "PLN"
    assert event["note"] == "Planning review started"


def test_service_request_status_requires_planning(today):
    wr = db.create_wr(today, "REF", "M", "Service status role protection",
                      tag_no="AUTH-SR-01", actor="REF")
    sr = db.create_sr(today, "SCAFFOLD", "Scaffolding", "REF", wr_no=wr,
                      actor="PLN", executor="Vendor Auth", tag_no="AUTH-SR-01")
    with pytest.raises(ValueError, match="Only Planning"):
        db.set_sr_status(sr, "P", remarks="Awaiting site access", actor="REF")
    with pytest.raises(ValueError, match="Only Planning"):
        db.set_sr_status(sr, "P", remarks="Awaiting site access")
    db.set_sr_status(sr, "P", remarks="Awaiting site access", actor="PLN")
    assert db.query("SELECT status FROM service_requests WHERE doc_no=?", (sr,))[0]["status"] == "P"


def test_work_order_progress_change_is_recorded_in_timeline(today):
    wr = db.create_wr(today, "REF", "M", "Progress test", tag_no="P-900", actor="REF")
    wo = db.create_job("WO", today, "M", "Progress test", wr_no=wr,
                       actor="PLN", requesting_dept="REF", tag_no="P-900")
    db.set_stock_checked(wo, True, "M")
    db.set_job_status(wo, "O", 20, actor="M")
    db.set_job_status(wo, "O", 55, actor="M")
    events = [e for e in db.timeline(wo) if e["event"] == "JOB_PROGRESS"]
    assert events and events[-1]["note"] == "55%"



def test_job_card_rejects_contractor_hours(today):
    jc = db.create_job("JC", today, "M", "Minor repair", tag_no="JC-TEST-01", requesting_dept="REF", actor="REF")
    with pytest.raises(ValueError, match="Contractor hours cannot be recorded against a Job Card"):
        db.add_labor(jc, today, cont_hours=1, actor_dept="M")


def test_job_card_issue_requires_requesting_production_department(today):
    for actor in (None, "OM", "PLN", "M"):
        with pytest.raises(ValueError, match="requesting Production department"):
            db.create_job("JC", today, "M", "Unauthorized issue",
                          requesting_dept="REF", actor=actor)
    jc = db.create_job("JC", today, "M", "Production-issued card",
                       requesting_dept="REF", actor="REF", tag_no="AUTH-JC-ISSUE-01")
    assert db.get_job(jc)["doc_type"] == "JC"


def test_job_card_is_excluded_from_planning_classification_and_stock_checks(today):
    jc = db.create_job("JC", today, "M", "Quick repair",
                       requesting_dept="REF", actor="REF", tag_no="JC-NO-PLANNING-01")
    assert jc not in [row["doc_no"] for row in db.unclassified_jobs()]
    with pytest.raises(ValueError, match="Work Orders only"):
        db.set_job_category(jc, "PM", actor="PLN")
    with pytest.raises(ValueError, match="Work Orders only"):
        db.set_stock_checked(jc, True, actor="M")
    saved = db.get_job(jc)
    assert saved["cat_set"] == 0
    assert saved["stock_checked"] == 1


def test_job_card_closure_is_not_a_maintenance_action(today):
    jc = db.create_job("JC", today, "M", "Close authorization",
                       requesting_dept="REF", actor="REF", tag_no="AUTH-JC-CLOSE-01")
    with pytest.raises(ValueError, match="closed manually"):
        db.close_job_planning(jc, "OTHER", "Needs planning", "M")
    with pytest.raises(ValueError, match="Only the requesting Production department"):
        db.close_job_card(jc, "Outcome note", "E")
    db.close_job_card(jc, "Outcome note", "REF")

    wr = db.create_wr(today, "REF", "M", "Stock authorization", tag_no="AUTH-STK-01", actor="REF")
    wo = db.create_job("WO", today, "M", "Stock authorization", wr_no=wr,
                       actor="PLN", requesting_dept="REF", tag_no="AUTH-STK-01")
    with pytest.raises(ValueError, match="assigned maintenance department"):
        db.set_stock_checked(wo, True, "E")
    with pytest.raises(ValueError, match="assigned maintenance department"):
        db.set_stock_checked(wo, True)
    assert db.get_job(wo)["stock_checked"] == 0
    db.set_stock_checked(wo, True, "M")
    assert db.get_job(wo)["stock_checked"] == 1

    db.set_job_status(
        wo, "C", 100, remarks="No work required after field inspection", actor="M"
    )
    with pytest.raises(ValueError, match="Completed or finally accepted"):
        db.set_stock_checked(wo, False, "M")
    assert db.get_job(wo)["stock_checked"] == 1


def test_labor_changes_require_assigned_maintenance_department(today):
    # Keep the Job Card on its issue date; isolate only the Work Order labor date.
    labor_date = today + timedelta(days=9101)
    set_normal_workday(labor_date)
    wr = db.create_wr(today, "REF", "M", "Labor authorization", tag_no="AUTH-LAB-01", actor="REF")
    wo = db.create_job("WO", today, "M", "Labor authorization", wr_no=wr,
                       actor="PLN", requesting_dept="REF", tag_no="AUTH-LAB-01")
    jc = db.create_job("JC", today, "M", "Labor authorization", requesting_dept="REF",
                       actor="REF", tag_no="AUTH-LAB-02")

    for job, job_labor_date in ((wo, labor_date), (jc, today)):
        with pytest.raises(ValueError, match="assigned maintenance department"):
            db.add_labor(job, job_labor_date, tech_hours=1)
        with pytest.raises(ValueError, match="assigned maintenance department"):
            db.add_labor(job, job_labor_date, tech_hours=1, actor_dept="E")
        with pytest.raises(ValueError, match="assigned maintenance department"):
            db.set_daily_labor(job, job_labor_date, 1, 0, 1, 0, 0)
        with pytest.raises(ValueError, match="assigned maintenance department"):
            db.set_daily_labor(job, job_labor_date, 1, 0, 1, 0, 0, actor_dept="E")

        assert not db.query("SELECT 1 FROM labor_log WHERE job_no=?", (job,))

    # The shared test database may already contain labor on either date.
    # Technician and supervisor hour limits are separate; both headcounts belong to Approved.
    existing_by_date = {}
    supervisors_by_date = {}
    for work_date in (today, labor_date):
        existing = db.query(
            """SELECT COALESCE(SUM(l.tech_hours), 0) AS tech_hours,
                      COALESCE(SUM(l.spv_hours), 0) AS supervisor_hours
               FROM labor_log l JOIN jobs j ON j.doc_no=l.job_no
               WHERE j.exec_dept=? AND l.work_date=?""",
            ("M", work_date.isoformat()),
        )[0]
        existing_by_date[work_date] = float(existing["tech_hours"] or 0)
        supervisors_by_date[work_date] = max(
            0, int((float(existing["supervisor_hours"] or 0) + 3.999999) // 4)
        )

    hours_per_technician = db._shift_hours_per_day()
    technicians_needed = max(
        1,
        max(
            int((existing_by_date[work_date] + 1 + hours_per_technician - 1) // hours_per_technician)
            for work_date in (today, labor_date)
        ),
    )
    max_supervisors = max(supervisors_by_date.values(), default=0)
    approved_manpower = technicians_needed + max_supervisors
    set_approved_headcount("M", approved_manpower)
    for work_date in (today, labor_date):
        db.save_manpower(
            work_date, "M", actor_dept="M", technicians=technicians_needed,
            supervisors=supervisors_by_date[work_date],
            other=max_supervisors - supervisors_by_date[work_date],
        )

    db.add_labor(wo, labor_date, tech_hours=1, actor="Maintenance User", actor_dept="M")
    db.set_daily_labor(jc, today, 1, 0, 1, 0, 0, actor="Maintenance User", actor_dept="M")
    assert db.query("SELECT 1 FROM labor_log WHERE job_no=?", (wo,))
    assert db.query("SELECT 1 FROM labor_log WHERE job_no=?", (jc,))


def test_work_order_progress_must_be_between_zero_and_one_hundred(today):
    wr = db.create_wr(today, "REF", "M", "Progress bounds", tag_no="WO-TEST-01", actor="REF")
    wo = db.create_job("WO", today, "M", "Progress bounds", wr_no=wr,
                       actor="PLN", requesting_dept="REF", tag_no="WO-TEST-01")
    with pytest.raises(ValueError, match="Progress must be between 0 and 100"):
        db.set_job_status(wo, "P", 120, actor="M")


def test_work_order_requires_reason_when_pending_or_completed_without_hours(today):
    wr = db.create_wr(today, "REF", "M", "Reason validation", tag_no="P-901", actor="REF")
    wo = db.create_job("WO", today, "M", "Reason validation", wr_no=wr,
                       actor="PLN", requesting_dept="REF", tag_no="P-901")
    with pytest.raises(ValueError, match="reason when a Work Order is set to Pending"):
        db.set_job_status(wo, "P", 0, actor="M")
    db.set_job_status(wo, "P", 0, remarks="Awaiting isolation permit", actor="M")
    pending_events = [e for e in db.timeline(wo) if e["event"] == "JOB_PENDING"]
    assert pending_events and pending_events[-1]["note"] == "Awaiting isolation permit"
    db.set_stock_checked(wo, True, "M")
    with pytest.raises(ValueError, match="completing a Work Order without recorded work hours"):
        db.set_job_status(wo, "C", 100, actor="M")
    db.set_job_status(wo, "C", 100, remarks="Cancelled after field inspection; no work required", actor="M")
    assert db.get_job(wo)["status"] == "C"
    completed_events = [e for e in db.timeline(wo) if e["event"] == "JOB_COMPLETED"]
    assert completed_events and completed_events[-1]["note"] == "Cancelled after field inspection; no work required"


def test_service_request_requires_reason_when_pending_or_completed_without_hours(today):
    wr = db.create_wr(today, "REF", "M", "Service reason validation", tag_no="V-901", actor="REF")
    sr = db.create_sr(today, "SCAFFOLD", "Scaffolding", "REF", wr_no=wr,
                      actor="PLN", executor="Vendor A", tag_no="V-901")
    with pytest.raises(ValueError, match="reason when a Service Request is set to Pending"):
        db.set_sr_status(sr, "P", actor="PLN", progress=0)
    db.set_sr_status(sr, "P", remarks="Worksite not yet released", actor="PLN", progress=0)
    pending_events = [e for e in db.timeline(sr) if e["event"] == "SR_PENDING"]
    assert pending_events and "Worksite not yet released" in pending_events[-1]["note"]
    with pytest.raises(ValueError, match="completing a Service Request without recorded work hours"):
        db.set_sr_status(sr, "C", actor="PLN")
    db.set_sr_status(sr, "C", remarks="Service cancelled by requester; no work performed", actor="PLN", delay_evaluation="Service Delivered on Time")
    row = db.query("SELECT status, progress, remarks FROM service_requests WHERE doc_no=?", (sr,))[0]
    assert row["status"] == "C" and row["progress"] == 100
    assert row["remarks"] == "Service cancelled by requester; no work performed"
    completed_events = [e for e in db.timeline(sr) if e["event"] == "SR_COMPLETED"]
    assert completed_events and "Service cancelled by requester; no work performed" in completed_events[-1]["note"]



def test_work_order_completion_checks_hours_on_completion_date_only(today):
    previous_day = today - timedelta(days=1)
    set_normal_workday(previous_day)
    wr = db.create_wr(today, "REF", "M", "Completion day hours", tag_no="WO-DAY-01", actor="REF")
    wo = db.create_job("WO", today, "M", "Completion day hours", wr_no=wr,
                       actor="PLN", requesting_dept="REF", tag_no="WO-DAY-01")
    db.set_stock_checked(wo, True, "M")
    supervisors = 1
    set_approved_headcount("M", 2)
    db.save_manpower(previous_day, "M", actor_dept="M", other=1,
                     supervisors=supervisors)
    db.add_labor(wo, previous_day, spv_hours=2, actor_dept="M")
    with pytest.raises(ValueError, match="completion date"):
        db.set_job_status(wo, "C", 100, on_date=today, actor="M")
    db.set_job_status(wo, "C", 100, remarks="No work was performed today", on_date=today, actor="M")


def test_service_request_completion_checks_hours_on_completion_date_only(today):
    previous_day = today - timedelta(days=1)
    wr = db.create_wr(today, "REF", "M", "Service completion day hours", tag_no="SR-DAY-01", actor="REF")
    sr = db.create_sr(today, "PAINT", "Painting", "REF", wr_no=wr,
                      actor="PLN", executor="Painting Contractor", tag_no="SR-DAY-01")
    db.set_sr_daily_hours(sr, previous_day, workers=2, hours=6, actor="PLN", actor_dept="PLN")
    with pytest.raises(ValueError, match="completion date"):
        db.set_sr_status(sr, "C", actor="PLN")
    db.set_sr_status(sr, "C", remarks="No service hours were recorded today", actor="PLN", delay_evaluation="Service Delivered on Time")



def test_work_order_start_from_new_records_job_started_with_transition_reason(today):
    wr = db.create_wr(today, "REF", "M", "Timeline initial start", tag_no="TL-WO-START-01", actor="REF")
    wo = db.create_job("WO", today, "M", "Timeline initial start", wr_no=wr,
                       actor="PLN", requesting_dept="REF", tag_no="TL-WO-START-01")
    db.set_stock_checked(wo, True, "M")
    db.set_job_status(wo, "O", 25, remarks="Permit released", actor="M")
    events = db.timeline(wo)
    started = [event for event in events if event["event"] == "JOB_STARTED"]
    assert started and "Permit released" in started[-1]["note"]
    assert not [event for event in events if event["event"] == "JOB_REOPENED"]
    assert not [event for event in events if event["event"] == "JOB_STATUS"]


def test_legacy_automatic_pending_note_is_shortened_for_display_and_keeps_date_in_timeline():
    from services.work_order_state import display_work_order_event_note, display_work_order_note

    legacy = (
        "Automatically moved to Pending: no work hours were recorded "
        "on normal workday 2026-12-22."
    )
    assert display_work_order_note(legacy) == "No work hours recorded"
    assert display_work_order_note(legacy, "O") == ""
    assert display_work_order_note("No work hours recorded", "O") == ""
    assert display_work_order_note(legacy, "P") == "No work hours recorded"
    assert display_work_order_event_note(legacy) == (
        "Automatically moved to Pending — no work hours recorded on 2026-12-22."
    )
    assert display_work_order_note("Waiting for operating unit isolation") == (
        "Waiting for operating unit isolation"
    )


def test_work_order_remarks_and_status_transitions_are_logged_without_duplicates(today):
    wr = db.create_wr(today, "REF", "M", "Timeline transitions", tag_no="TL-WO-01", actor="REF")
    wo = db.create_job("WO", today, "M", "Timeline transitions", wr_no=wr,
                       actor="PLN", requesting_dept="REF", tag_no="TL-WO-01")
    db.set_stock_checked(wo, True, "M")
    db.set_job_status(wo, "O", 25, remarks="Permit released", actor="M")
    events = db.timeline(wo)
    started = [e for e in events if e["event"] == "JOB_STARTED"]
    assert started and "Permit released" in started[-1]["note"]
    assert not [e for e in events if e["event"] == "JOB_STATUS"]

    db.set_job_status(wo, "O", 25, remarks="Updated field note", actor="M")
    db.set_job_status(wo, "O", 25, remarks="", actor="M")
    remark_events = [e for e in db.timeline(wo) if e["event"] == "JOB_REMARKS_UPDATED"]
    assert len(remark_events) == 2
    assert remark_events[-1]["old_value"] == "Updated field note"
    assert remark_events[-1]["new_value"] == ""


def test_service_labor_records_update_and_removal_are_distinct_events(today):
    wr = db.create_wr(today, "REF", "M", "Service labor timeline", tag_no="TL-SR-01", actor="REF")
    sr = db.create_sr(today, "PAINT", "Painting", "REF", wr_no=wr,
                      actor="PLN", executor="Timeline Vendor", tag_no="TL-SR-01")
    db.set_sr_daily_hours(sr, today, workers=2, hours=4, note="Initial entry", actor="PLN", actor_dept="PLN")
    db.set_sr_daily_hours(sr, today, workers=3, hours=6, note="Corrected entry", actor="PLN", actor_dept="PLN")
    db.set_sr_daily_hours(sr, today, workers=0, hours=0, actor="PLN", actor_dept="PLN")
    events = [e for e in db.timeline(sr) if e["event"].startswith("SR_LABOR_")]
    assert [e["event"] for e in events] == [
        "SR_LABOR_RECORDED", "SR_LABOR_UPDATED", "SR_LABOR_REMOVED"
    ]
    assert "Corrected entry" in events[1]["new_value"]


def test_daily_job_labor_timeline_distinguishes_record_update_and_removal(today):
    # Isolate this timeline test from labor-capacity records created by other tests.
    work_day = today + timedelta(days=7003)
    set_normal_workday(work_day)
    set_approved_headcount("M", 2)
    db.save_manpower(work_day, "M", actor_dept="M", technicians=1, supervisors=1)
    wr = db.create_wr(work_day, "REF", "M", "Daily labor timeline",
                      tag_no="TL-LAB-01", actor="REF")
    wo = db.create_job("WO", work_day, "M", "Daily labor timeline", wr_no=wr,
                       actor="PLN", requesting_dept="REF", tag_no="TL-LAB-01")

    # An empty save with no previous row is not an activity.
    db.set_daily_labor(wo, work_day, 0, 0, 0, 0, 0, actor_dept="M")
    assert not [e for e in db.timeline(wo) if e["event"].startswith("LABOR_")]

    db.set_daily_labor(wo, work_day, 2, 1, 4, 0, 0, actor_dept="M")
    db.set_daily_labor(wo, work_day, 3, 2, 5, 0, 0, actor_dept="M")
    db.set_daily_labor(wo, work_day, 0, 0, 0, 0, 0, actor_dept="M")

    events = [e for e in db.timeline(wo) if e["event"].startswith("LABOR_")]
    assert [e["event"] for e in events] == [
        "LABOR_RECORDED", "LABOR_UPDATED", "LABOR_REMOVED"
    ]


def test_daily_labor_update_preserves_existing_labor_note(today):
    wr = db.create_wr(today, "REF", "M", "Preserve labor note", tag_no="TL-LAB-02", actor="REF")
    wo = db.create_job("WO", today, "M", "Preserve labor note", wr_no=wr,
                       actor="PLN", requesting_dept="REF", tag_no="TL-LAB-02")
    existing = db.query(
        """SELECT COALESCE(SUM(l.tech_hours), 0) AS tech_hours,
                  COALESCE(SUM(l.spv_hours), 0) AS supervisor_hours
           FROM labor_log l JOIN jobs j ON j.doc_no=l.job_no
           WHERE j.exec_dept=? AND l.work_date=?""", ("M", today.isoformat())
    )[0]
    shift = db._shift_hours_per_day()
    technicians = max(1, int((float(existing["tech_hours"] or 0) + shift - 1e-9) // shift))
    supervisors = max(
        1, int((float(existing["supervisor_hours"] or 0) + 2 + 3.999999) // 4)
    )
    set_approved_headcount("M", technicians + supervisors)
    db.save_manpower(today, "M", actor_dept="M", technicians=technicians,
                     supervisors=supervisors)
    db.add_labor(wo, today, workers=2, spv_hours=1, note="Permit reference recorded", actor_dept="M")
    db.set_daily_labor(wo, today, workers=3, spv_hours=2, actor_dept="M")

    row = db.query("SELECT note FROM labor_log WHERE job_no=? AND work_date=?",
                   (wo, today.isoformat()))[0]
    assert row["note"] == "Permit reference recorded"


def test_work_group_actions_require_planning_actor(today):
    wr = db.create_wr(today, "REF", "M", "Work Group authorization",
                      tag_no="WG-AUTH-01", actor="REF")

    with pytest.raises(ValueError, match="Only Planning can create Work Groups"):
        db.create_group(today, "Unauthorized group", requesting_dept="REF")
    with pytest.raises(ValueError, match="Only Planning can create Work Groups"):
        db.create_group(today, "Unauthorized group", requesting_dept="REF", actor="OM")

    group = db.create_group(today, "Authorized group", requesting_dept="REF", actor="PLN")
    assert db.query("SELECT group_no FROM work_groups WHERE group_no=?", (group,))[0]["group_no"] == group

    for actor in (None, "OM"):
        with pytest.raises(ValueError, match="Only Planning can link or unlink"):
            db.link_to_group(wr, group, actor=actor)
        with pytest.raises(ValueError, match="Only Planning can link or unlink"):
            db.link_to_group(wr, None, actor=actor)

    # Denied actions must not change the Work Request's membership.
    assert db.query("SELECT group_no FROM work_requests WHERE doc_no=?", (wr,))[0]["group_no"] is None

    db.link_to_group(wr, group, actor="PLN")
    assert db.query("SELECT group_no FROM work_requests WHERE doc_no=?", (wr,))[0]["group_no"] == group
    db.link_to_group(wr, None, actor="PLN")
    assert db.query("SELECT group_no FROM work_requests WHERE doc_no=?", (wr,))[0]["group_no"] is None


def test_work_group_reassignment_logs_unlink_and_link_once(today):
    wr = db.create_wr(today, "REF", "M", "Move between groups", tag_no="TL-WG-02", actor="REF")
    old_group = db.create_group(today, "Original group", requesting_dept="REF",
                                actor="PLN", wr_nos=[wr])
    new_group = db.create_group(today, "New group", requesting_dept="REF", actor="PLN")

    db.link_to_group(wr, new_group, actor="PLN")
    db.link_to_group(wr, new_group, actor="PLN")  # Repeating the same link is a no-op.

    old_events = [
        e for e in db.timeline(old_group)
        if e["event"] == "WG_UNLINKED" and e["doc_no"] == old_group
    ]
    new_events = [
        e for e in db.timeline(new_group)
        if e["event"] == "WG_LINKED" and e["doc_no"] == new_group
    ]
    historical_links = [
        e for e in db.timeline(new_group)
        if e["event"] == "WG_LINKED" and e["doc_no"] == old_group
    ]
    assert len(old_events) == 1
    assert len(new_events) == 1
    assert len(historical_links) == 0  # Events recorded under another group stay in that group's timeline.
    assert old_events[0]["new_value"] == new_group
    assert wr in db.related_docs(old_group)
    assert wr in db.related_docs(new_group)


def test_work_group_related_members_remain_linked_after_unlink(today):
    wr = db.create_wr(today, "REF", "M", "Grouped repair", tag_no="TL-WG-01", actor="REF")
    group = db.create_group(today, "Grouped repair", requesting_dept="REF",
                            tag_no="TL-WG-01", actor="PLN", wr_nos=[wr])
    wo = db.create_job("WO", today, "M", "Grouped repair", wr_no=wr,
                       actor="PLN", requesting_dept="REF", tag_no="TL-WG-01")
    assert db.get_job(wo)["group_no"] == group

    db.link_to_group(wr, None, actor="PLN")
    related = db.related_docs(group)
    assert wr in related and wo in related
    events = db.timeline(group)
    assert events
    assert all(event["doc_no"] == group for event in events)
    assert any(event["event"] == "WG_CREATED" for event in events)
    assert not any(event["event"] in ("WR_CREATED", "WO_ISSUED") for event in events)


def test_work_requests_are_independent_of_job_cards(today):
    jc = db.create_job("JC", today, "M", "Follow-up", requesting_dept="REF",
                       actor="REF", tag_no="AUTH-JC-01")
    db.close_job_card(jc, "Minor work completed; further work separately requested", "REF")
    wr = db.create_wr(today, "REF", "M", "Independent follow-up", tag_no="AUTH-JC-01", actor="REF")
    assert db.query("SELECT src_jc FROM work_requests WHERE doc_no=?", (wr,))[0]["src_jc"] is None
    with pytest.raises(ValueError, match="independently"):
        db.link_wr_to_jc(wr, jc, "REF")
    assert not any(e["event"] == "WR_FROM_JC" for e in db.timeline(wr))


def test_equipment_data_updates_require_assigned_roles(today):
    equipment_id = db.save_equipment("AUTH-EQ-01", "Authorization Test Pump", "Unit 1")

    for actor in (None, "INSP", "M", "OM"):
        with pytest.raises(ValueError, match="Only Planning"):
            db.update_equipment_data(
                equipment_id, actor=actor, eq_class="Pumps"
            )
    row = db.query("SELECT eq_class FROM equipment WHERE id=?", (equipment_id,))[0]
    assert row["eq_class"] is None

    db.update_equipment_data(
        equipment_id, actor="PLN", eq_class="Pumps",
        maint_dept="M", overhaul_interval=12000
    )
    row = db.query(
        "SELECT eq_class, maint_dept, overhaul_interval FROM equipment WHERE id=?",
        (equipment_id,)
    )[0]
    assert row == {"eq_class": "Pumps", "maint_dept": "M", "overhaul_interval": 12000.0}

    with pytest.raises(ValueError, match="Only Inspection"):
        db.update_equipment_data(equipment_id, actor="PLN", condition="GOOD")
    with pytest.raises(ValueError, match="Only Inspection"):
        db.update_equipment_data(equipment_id, actor=None, condition="GOOD")
    db.update_equipment_data(equipment_id, actor="INSP", condition="GOOD")
    row = db.query("SELECT condition FROM equipment WHERE id=?", (equipment_id,))[0]
    assert row["condition"] == "GOOD"

    with pytest.raises(ValueError, match="Vibration readings are not implemented"):
        db.update_equipment_data(equipment_id, actor="INSP", vibration=2.5)
    with pytest.raises(ValueError, match="not currently editable"):
        db.update_equipment_data(equipment_id, actor="PLN", run_hours=500)


def test_tir_actions_require_their_authorized_roles(today):
    wr = db.create_wr(today, "REF", "M", "TIR authorization", tag_no="TIR-AUTH-01", actor="REF")
    tir = db.create_tir(today, wr, "Visual inspection", actor="PLN")

    with pytest.raises(ValueError, match="issued by Planning"):
        db.create_tir(today, wr, "Visual inspection", actor=None)
    with pytest.raises(ValueError, match="issued by Planning"):
        db.create_tir(today, wr, "Visual inspection", actor="INSP")

    for actor in (None, "PLN", "REF"):
        with pytest.raises(ValueError, match="Only Inspection"):
            db.tir_study(tir, [], actor=actor)
        with pytest.raises(ValueError, match="Only Inspection"):
            db.save_tir_form(tir, {"notes": "Draft"}, actor=actor)
        with pytest.raises(ValueError, match="Only Inspection"):
            db.submit_tir(tir, "Findings", actor=actor)
        with pytest.raises(ValueError, match="Only Inspection"):
            db.set_tir_status(tir, "O", actor=actor)

    with pytest.raises(ValueError, match="Only Planning"):
        db.tir_link_req(tir, "R1", "WO-UNKNOWN", actor=None)
    with pytest.raises(ValueError, match="Only Planning"):
        db.tir_link_req(tir, "R1", "WO-UNKNOWN", actor="INSP")



def test_planning_work_request_status_tracks_requester_closure(today):
    wr = db.create_wr(today, "REF", "M", "Inspection-only request status",
                      tag_no="TIR-STATUS-01", actor="REF")
    tir = db.create_tir(today, wr, "Visual inspection", actor="PLN")

    def planning_view():
        return build_planning_view_model(
            cdb=lambda name: db.planning_overview(),
            db=db,
            job_rows=[],
            fmt_prio=lambda value: value or "—",
            fmt_status=lambda value: value or "—",
        )

    open_row = next(row for row in planning_view()["work_requests"]
                    if row["reference"] == wr)
    assert open_row["status"] == "In Progress"
    assert open_row["status_key"] == "in_progress"

    db.submit_tir(tir, "Inspection findings", recommendations="No further work", actor="INSP")
    db.tir_send(tir, "PLN", has_recs=False)

    awaiting_view = planning_view()
    awaiting_row = next(row for row in awaiting_view["work_requests"]
                        if row["reference"] == wr)
    assert not db.is_wr_closed(wr)
    assert awaiting_row["status"] == "Completed — Awaiting Requester Closure"
    assert awaiting_row["status_key"] == "awaiting_acceptance"
    assert awaiting_view["work_request_counts"]["open_total"] == (
        awaiting_view["work_request_counts"]["new"]
        + awaiting_view["work_request_counts"]["under_review"]
        + awaiting_view["work_request_counts"]["in_progress"]
        + awaiting_view["work_request_counts"]["awaiting_acceptance"]
        + awaiting_view["work_request_counts"]["returned"]
    )

    db.accept_wr(wr, actor="REF")
    closed_view = planning_view()
    closed_row = next(row for row in closed_view["work_requests"]
                      if row["reference"] == wr)
    assert db.is_wr_closed(wr)
    assert closed_row["status"] == "Accepted"
    assert closed_row["status_key"] == "accepted"


def test_work_request_stays_open_after_inspection_dispatch_until_requester_closes(today):
    wr = db.create_wr(today, "REF", "M", "Inspection report acceptance",
                      tag_no="TIR-CLOSE-01", actor="REF")
    tir = db.create_tir(today, wr, "Visual inspection", actor="PLN")
    db.submit_tir(tir, "Inspection findings", recommendations="No further work", actor="INSP")

    assert db.get_tir(tir)["status"] == "C"
    assert not db.is_wr_closed(wr)
    assert not db.wr_ready_for_requester_close(wr)
    before_dispatch = db.my_items("REF", only=wr)[0]
    assert before_dispatch["step"] == 4
    assert before_dispatch["stage"] == "Inspection report completed — awaiting Planning dispatch"
    with pytest.raises(ValueError, match="completed and sent"):
        db.accept_wr(wr, actor="REF")

    db.tir_send(tir, "PLN", has_recs=False)
    assert not db.is_wr_closed(wr)
    assert db.wr_ready_for_requester_close(wr)

    item = db.my_items("REF", only=wr)[0]
    assert item["step"] == 5
    assert item["stage"] == "Completed — Awaiting Requester Closure"

    with pytest.raises(ValueError, match="Only the requesting department"):
        db.accept_wr(wr, actor="OM")

    db.accept_wr(wr, actor="REF")
    assert db.is_wr_closed(wr)
    closed_item = db.my_items("REF", only=wr)[0]
    assert closed_item["step"] == 6
    assert closed_item["stage"] == "Closed — accepted by requesting department"
    accepted = db.query(
        "SELECT accepted_date, accepted_by FROM work_requests WHERE doc_no=?",
        (wr,),
    )[0]
    assert accepted["accepted_date"] == today.isoformat()
    assert accepted["accepted_by"] == "REF"
    assert any(
        event["event"] == "WR_ACCEPTED" and event["actor"] == "REF"
        for event in db.timeline(wr)
    )
    with pytest.raises(ValueError, match="fully accepted and closed"):
        db.create_job(
            "WO", today, "M", "Work issued after requester closure",
            wr_no=wr, actor="PLN", tag_no="TIR-CLOSE-01",
        )


def test_planning_can_issue_follow_up_documents_until_requester_closes_work_request(today):
    wr = db.create_wr(today, "REF", "M", "Follow-up after inspection",
                      tag_no="TIR-FOLLOWUP-01", actor="REF")
    tir = db.create_tir(today, wr, "Visual inspection", actor="PLN")
    db.submit_tir(tir, "Inspection findings", recommendations="Repair is required", actor="INSP")
    db.tir_send(tir, "PLN", has_recs=True)

    assert not db.is_wr_closed(wr)
    follow_up_wo = db.create_job(
        "WO", today, "M", "Repair identified during inspection",
        wr_no=wr, actor="PLN", tag_no="TIR-FOLLOWUP-01",
    )
    assert db.get_job(follow_up_wo)["wr_no"] == wr
    assert not db.is_wr_closed(wr)
    assert not db.wr_ready_for_requester_close(wr)


def test_work_request_stays_open_until_service_request_is_accepted(today):
    wr = db.create_wr(today, "REF", "M", "Service request acceptance",
                      tag_no="SR-CLOSE-01", actor="REF")
    sr = db.create_sr(today, "PAINT", "Painting support", "REF",
                      wr_no=wr, actor="PLN", executor="Painting Contractor",
                      tag_no="SR-CLOSE-01")
    db.set_sr_status(sr, "C", remarks="Completed; no labor hours recorded today", actor="PLN", progress=100,
                     delay_evaluation="Service Delivered on Time")

    assert not db.is_wr_closed(wr)

    db.accept_sr(sr, actor="REF", accept=True)
    assert db.is_wr_closed(wr)


def test_link_work_request_to_tir_requires_original_requesting_department(today):
    source_wr = db.create_wr(today, "REF", "M", "TIR recommendation source",
                             tag_no="TIR-LINK-01", actor="REF")
    tir = db.create_tir(today, source_wr, "Visual inspection", actor="PLN")
    db.submit_tir(tir, "Inspection findings", recommendations="Repair required", actor="INSP")
    db.tir_send(tir, "PLN", has_recs=True)

    other_wr = db.create_wr(today, "OM", "M", "Unrelated follow-up",
                            tag_no="TIR-LINK-02", actor="OM")
    with pytest.raises(ValueError, match="Only the requesting department"):
        db.link_wr_to_tir(other_wr, tir, actor="OM")
    with pytest.raises(ValueError, match="Only the requesting department"):
        db.link_wr_to_tir(other_wr, tir, actor="REF")

    follow_up_wr = db.create_wr(today, "REF", "M", "Authorized follow-up",
                                tag_no="TIR-LINK-03", actor="REF")
    db.link_wr_to_tir(follow_up_wr, tir, actor="REF")
    row = db.query("SELECT src_tir FROM work_requests WHERE doc_no=?", (follow_up_wr,))[0]
    assert row["src_tir"] == tir


def test_job_classification_requires_planning_actor(today):
    wr = db.create_wr(today, "REF", "M", "Classification authorization",
                      tag_no="AUTH-CAT-01", actor="REF")
    wo = db.create_job("WO", today, "M", "Classification authorization",
                       wr_no=wr, actor="PLN", requesting_dept="REF",
                       tag_no="AUTH-CAT-01")

    for actor in (None, "OM", "M"):
        with pytest.raises(ValueError, match="Only Planning can classify Work Orders"):
            db.set_job_category(wo, "PM", actor=actor)
        assert db.get_job(wo)["category"] == "CM"

    db.set_job_category(wo, "PM", actor="PLN")
    assert db.get_job(wo)["category"] == "PM"
    events = [e for e in db.timeline(wo) if e["event"] == "JOB_CLASSIFIED"]
    assert events and events[-1]["actor"] == "PLN"



def test_annual_plan_item_changes_require_planning_and_respect_issued_requests(today):
    equipment_id = db.save_equipment("PM-AUTH-01", "PM authorization test", "Test Area")
    with db.tx() as conn:
        cur = conn.execute(
            "INSERT INTO pm_schedule(year, dept, plan_type, eq_class, equipment_id, month) "
            "VALUES(?,?,?,?,?,?)",
            (today.year, "M", "PM", "PUMP", equipment_id, 3),
        )
        item_id = cur.lastrowid

    for actor in (None, "OM", "M"):
        with pytest.raises(ValueError, match="Only Planning can move"):
            db.pm_move(item_id, 4, actor=actor)
        with pytest.raises(ValueError, match="Only Planning can remove"):
            db.pm_remove(item_id, actor=actor)
    row = db.query("SELECT month, wr_no FROM pm_schedule WHERE id=?", (item_id,))[0]
    assert row["month"] == 3
    assert row["wr_no"] is None

    db.pm_move(item_id, 5, actor="PLN")
    assert db.query("SELECT month FROM pm_schedule WHERE id=?", (item_id,))[0]["month"] == 5

    with db.tx() as conn:
        conn.execute("UPDATE pm_schedule SET wr_no=? WHERE id=?", ("WR-LOCKED-001", item_id))
    with pytest.raises(ValueError, match="Work Request has been issued"):
        db.pm_move(item_id, 6, actor="PLN")
    with pytest.raises(ValueError, match="Work Request has been issued"):
        db.pm_remove(item_id, actor="PLN")
    assert db.query("SELECT month, wr_no FROM pm_schedule WHERE id=?", (item_id,))[0] == {
        "month": 5, "wr_no": "WR-LOCKED-001"
    }


def test_annual_plan_import_requires_planning_actor(today):
    prod_dept = db.dept_codes("PRODUCTION")[0]
    preview = [{
        "key": "PUMP|1|PLAN-AUTH-01",
        "item_key": "PUMP|1",
        "eq_type": "PUMP",
        "row": 1,
        "tag": "PLAN-AUTH-01",
        "location": "Test Area",
        "ptype": "PM",
        "depts": ["M"],
        "months": [3],
        "notes": "Authorization test",
        "status": "NEW",
        "match_id": None,
        "match_tag": None,
        "warn": "",
    }]

    before_equipment = db.query(
        "SELECT id, tag_no FROM equipment WHERE tag_no=?", ("PLAN-AUTH-01",)
    )
    before_items = db.query(
        "SELECT id, year, prod_dept, eq_type FROM plan_items WHERE year=? AND prod_dept=?",
        (today.year, prod_dept),
    )
    before_header = db.plan_header(today.year, prod_dept)

    for actor in (None, "OM", "M"):
        with pytest.raises(
            ValueError, match="Annual Plan can only be uploaded by Planning"
        ):
            db.plan_import(today.year, prod_dept, preview, actor=actor)

        assert db.query(
            "SELECT id, tag_no FROM equipment WHERE tag_no=?", ("PLAN-AUTH-01",)
        ) == before_equipment
        assert db.query(
            "SELECT id, year, prod_dept, eq_type FROM plan_items WHERE year=? AND prod_dept=?",
            (today.year, prod_dept),
        ) == before_items
        assert db.plan_header(today.year, prod_dept) == before_header

    result = db.plan_import(today.year, prod_dept, preview, actor="PLN")
    assert result["items"] == 1
    assert result["new_equipment"] == 1
    equipment = db.query(
        "SELECT id FROM equipment WHERE tag_no=?", ("PLAN-AUTH-01",)
    )
    assert len(equipment) == 1
    items = db.query(
        "SELECT * FROM plan_items WHERE year=? AND prod_dept=? AND equipment_id=?",
        (today.year, prod_dept, equipment[0]["id"]),
    )
    assert len(items) == 1
    header = db.plan_header(today.year, prod_dept)
    assert header["imported_by"] == "PLN"
    events = db.query(
        "SELECT actor FROM events WHERE doc_no=? AND event='PLAN_IMPORTED'",
        (f"PLAN-{prod_dept}-{today.year}",),
    )
    assert events and events[-1]["actor"] == "PLN"


def test_supervisor_technical_hours_share_the_standard_shift(today):
    work_day = today + timedelta(days=5000)
    set_normal_workday(work_day)
    set_approved_headcount("M", 3)
    db.save_manpower(work_day, "M", actor_dept="M", technicians=1, supervisors=2)
    wr = db.create_wr(work_day, "REF", "M", "Supervisor daily limit",
                      tag_no="SPV-LIMIT-01", actor="REF")
    first = db.create_job("WO", work_day, "M", "Supervisor daily limit",
                          wr_no=wr, actor="PLN", requesting_dept="REF",
                          tag_no="SPV-LIMIT-01")
    second = db.create_job("WO", work_day, "M", "Supervisor daily limit follow-up",
                           wr_no=wr, actor="PLN", requesting_dept="REF",
                           tag_no="SPV-LIMIT-01")

    assert db.get_setting("shift_hours") == 5
    capacity = db.get_daily_labor_capacity(work_day, "M")
    assert capacity["supervisor_capacity"] == 10
    assert capacity["supervisor_admin_target"] == 4
    assert capacity["supervisor_admin_hours"] == 10
    assert capacity["supervisor_admin_status"] == "MET"

    db.add_labor(first, work_day, spv_hours=4, actor="Maintenance User", actor_dept="M")
    db.add_labor(second, work_day, spv_hours=4, actor="Maintenance User", actor_dept="M")
    with pytest.raises(ValueError, match="Supervisor hours exceed the daily limit"):
        db.add_labor(second, work_day, spv_hours=7, actor="Maintenance User", actor_dept="M")

    capacity = db.get_daily_labor_capacity(work_day, "M")
    assert capacity["supervisor_used"] == 8
    assert capacity["supervisor_remaining"] == 2
    assert capacity["supervisor_admin_hours"] == 2
    assert capacity["supervisor_admin_status"] == "BELOW_MINIMUM"


def test_supervisor_limit_validates_replacement_and_manpower_reduction(today):
    work_day = today + timedelta(days=5001)
    set_normal_workday(work_day)
    set_approved_headcount("M", 3)
    db.save_manpower(work_day, "M", actor_dept="M", technicians=1, supervisors=2)
    wr = db.create_wr(work_day, "REF", "M", "Supervisor replacement limit",
                      tag_no="SPV-LIMIT-02", actor="REF")
    first = db.create_job("WO", work_day, "M", "Supervisor replacement limit",
                          wr_no=wr, actor="PLN", requesting_dept="REF",
                          tag_no="SPV-LIMIT-02")
    second = db.create_job("WO", work_day, "M", "Supervisor replacement limit",
                           wr_no=wr, actor="PLN", requesting_dept="REF",
                           tag_no="SPV-LIMIT-02")
    db.add_labor(first, work_day, spv_hours=4, actor_dept="M")
    db.add_labor(second, work_day, spv_hours=4, actor_dept="M")

    with pytest.raises(ValueError, match="Supervisor hours exceed the daily limit"):
        db.add_labor(first, work_day, spv_hours=7, actor_dept="M")
    with pytest.raises(ValueError, match="supervisor hours are already recorded"):
        db.save_manpower(work_day, "M", actor_dept="M", technicians=1,
                         supervisors=1, other=1)

    db.add_labor(first, work_day, spv_hours=3, actor_dept="M")
    capacity = db.get_daily_labor_capacity(work_day, "M")
    assert capacity["supervisor_used"] == 7
    assert capacity["supervisor_remaining"] == 3


def test_labor_settings_are_system_admin_controlled(today):
    work_day = today + timedelta(days=5002)
    set_normal_workday(work_day)
    set_approved_headcount("M", 2)
    db.save_manpower(work_day, "M", actor_dept="M", technicians=1, supervisors=1)
    try:
        with pytest.raises(PermissionError, match="system administrator"):
            db.set_setting("shift_hours", 6, actor="PLN")
        with pytest.raises(ValueError, match="Only Planning"):
            db.set_setting("shift_hours", 6, actor="M")
        try:
            db.create_admin_account("admin", "CorrectHorseBattery12")
        except ValueError:
            pass
        admin = db.admin_login("admin", "CorrectHorseBattery12")
        assert admin
        db.admin_set_labor_settings(
            admin, shift_hours=6, util_target=82,
            supervisor_admin_min_hours=2.5,
        )
        capacity = db.get_daily_labor_capacity(work_day, "M")
        assert capacity["shift_hours"] == 6
        assert capacity["supervisor_capacity"] == 6
        assert capacity["supervisor_admin_target"] == 2.5
        with pytest.raises(ValueError, match="cannot exceed the standard shift"):
            db.admin_set_labor_settings(
                admin, shift_hours=4, util_target=82,
                supervisor_admin_min_hours=4.5,
            )
        db.admin_logout(admin)
    finally:
        try:
            admin = db.admin_login("admin", "CorrectHorseBattery12")
            if admin:
                db.admin_set_labor_settings(
                    admin, shift_hours=5, util_target=80,
                    supervisor_admin_min_hours=2,
                )
                db.admin_logout(admin)
        except (NameError, ValueError, PermissionError):
            pass


def _make_daily_capacity_work_orders(work_day, tag):
    set_normal_workday(work_day)
    wr = db.create_wr(work_day, "REF", "M", f"Daily capacity {tag}", tag_no=tag, actor="REF")
    first = db.create_job(
        "WO", work_day, "M", f"Daily capacity {tag} first", wr_no=wr,
        actor="PLN", requesting_dept="REF", tag_no=tag,
    )
    second = db.create_job(
        "WO", work_day, "M", f"Daily capacity {tag} second", wr_no=wr,
        actor="PLN", requesting_dept="REF", tag_no=tag,
    )
    return first, second


def test_set_daily_labor_enforces_technician_capacity_on_replacement(today):
    work_day = today + timedelta(days=7000)
    set_normal_workday(work_day)
    set_approved_headcount("M", 1)
    db.save_manpower(work_day, "M", actor_dept="M", technicians=1)
    first, second = _make_daily_capacity_work_orders(work_day, "EDIT-TECH-01")

    db.add_labor(first, work_day, tech_hours=4, actor_dept="M")
    db.add_labor(second, work_day, tech_hours=1, actor_dept="M")

    # A replacement must exclude the current row, not add the new value to its old value.
    db.set_daily_labor(first, work_day, tech_hours=3, actor_dept="M")
    assert db.get_daily_labor_capacity(work_day, "M")["used"] == 4

    with pytest.raises(ValueError, match="Regular technician hours exceed daily capacity"):
        db.set_daily_labor(first, work_day, tech_hours=5, actor_dept="M")
    assert db.get_daily_labor_capacity(work_day, "M")["used"] == 4


def test_set_daily_labor_enforces_contractor_capacity_on_replacement(today):
    work_day = today + timedelta(days=7001)
    set_normal_workday(work_day)
    set_approved_headcount("M", 1)
    db.save_manpower(work_day, "M", actor_dept="M", technicians=1, contract=1)
    first, second = _make_daily_capacity_work_orders(work_day, "EDIT-CONT-01")

    db.add_labor(first, work_day, cont_hours=4, actor_dept="M")
    db.add_labor(second, work_day, cont_hours=1, actor_dept="M")

    db.set_daily_labor(first, work_day, cont_hours=3, actor_dept="M")
    assert db.get_daily_labor_capacity(work_day, "M")["contractor_used"] == 4

    with pytest.raises(ValueError, match="Contractor hours exceed daily capacity"):
        db.set_daily_labor(first, work_day, cont_hours=5, actor_dept="M")
    assert db.get_daily_labor_capacity(work_day, "M")["contractor_used"] == 4


def test_set_daily_labor_enforces_supervisor_capacity_on_replacement(today):
    work_day = today + timedelta(days=7002)
    set_normal_workday(work_day)
    set_approved_headcount("M", 3)
    db.save_manpower(work_day, "M", actor_dept="M", technicians=1, supervisors=2)
    first, second = _make_daily_capacity_work_orders(work_day, "EDIT-SPV-01")

    db.add_labor(first, work_day, spv_hours=4, actor_dept="M")
    db.add_labor(second, work_day, spv_hours=4, actor_dept="M")

    db.set_daily_labor(first, work_day, spv_hours=3, actor_dept="M")
    assert db.get_daily_labor_capacity(work_day, "M")["supervisor_used"] == 7

    with pytest.raises(ValueError, match="Supervisor hours exceed the daily limit"):
        db.set_daily_labor(first, work_day, spv_hours=7, actor_dept="M")
    assert db.get_daily_labor_capacity(work_day, "M")["supervisor_used"] == 7

def test_external_work_request_records_required_paper_reference(today):
    with pytest.raises(ValueError, match="Only Planning can register external"):
        db.create_wr(
            today, "OTH", "E", "Unauthorized external lighting request",
            tag_no="EXT-LIGHT-UNAUTHORIZED", actor="REF",
            requesting_entity="Administration", legacy_no="ADM-REQ-16",
            paper_request_date=today,
        )

    with pytest.raises(ValueError, match="Paper request number is required"):
        db.create_wr(
            today, "OTH", "E", "Repair administration lighting",
            tag_no="EXT-LIGHT-MISSING-NO", actor="PLN",
            requesting_entity="Administration", paper_request_date=today,
        )

    with pytest.raises(ValueError, match="Paper request date is required"):
        db.create_wr(
            today, "OTH", "E", "Repair administration lighting",
            tag_no="EXT-LIGHT-MISSING-DATE", actor="PLN",
            requesting_entity="Administration", legacy_no="ADM-REQ-17",
        )

    with pytest.raises(ValueError, match="Paper request date must be a valid date"):
        db.create_wr(
            today, "OTH", "E", "Repair administration lighting",
            tag_no="EXT-LIGHT-INVALID-DATE", actor="PLN",
            requesting_entity="Administration", legacy_no="ADM-REQ-17",
            paper_request_date="not-a-date",
        )

    wr = db.create_wr(
        today, "OTH", "E", "Repair administration lighting",
        tag_no="EXT-LIGHT-01", actor="PLN",
        requesting_entity="Administration", legacy_no="ADM-REQ-18",
        paper_request_date=today,
    )
    saved = db.query(
        "SELECT requesting_dept, requesting_entity, legacy_no, paper_request_date "
        "FROM work_requests WHERE doc_no=?", (wr,)
    )[0]
    assert saved["requesting_dept"] == "OTH"
    assert saved["requesting_entity"] == "Administration"
    assert saved["legacy_no"] == "ADM-REQ-18"
    assert saved["paper_request_date"] == today.isoformat()


def test_planning_can_accept_or_return_external_work_order(today):
    wr = db.create_wr(
        today, "OTH", "E", "Repair external office lighting",
        tag_no="EXT-LIGHT-02", actor="PLN",
        requesting_entity="Administration", legacy_no="ADM-REQ-19",
        paper_request_date=today,
    )
    wo = db.create_job(
        "WO", today, "E", "Repair external office lighting",
        wr_no=wr, actor="PLN", tag_no="EXT-LIGHT-02",
    )
    assert db.get_job(wo)["requesting_dept"] == "OTH"

    db.set_stock_checked(wo, True, actor="E")
    db.set_job_status(wo, "O", 40, actor="E")
    db.set_job_status(
        wo, "C", 100, remarks="Work completed for requester review", actor="E"
    )

    with pytest.raises(ValueError, match="Only the requesting department"):
        db.accept_job(wo, "REF", True)
    with pytest.raises(ValueError, match="Only the requesting department"):
        db.accept_job(wo, "OTH", True)

    db.accept_job(wo, "PLN", False, "Part of the lighting area remains incomplete")
    returned = db.get_job(wo)
    assert returned["status"] == "O"
    assert any(
        event["event"] == "JOB_RETURNED"
        and event["note"] == "Part of the lighting area remains incomplete"
        and event["actor"] == "PLN"
        for event in db.timeline(wo)
    )

    db.set_job_status(
        wo, "C", 100, remarks="Remaining lighting completed", actor="E"
    )
    db.accept_job(wo, "PLN", True)
    accepted = db.get_job(wo)
    assert accepted["accepted_by"] == "PLN"
    assert accepted["accepted_date"]


def test_planning_can_accept_or_return_external_service_request(today):
    wr = db.create_wr(
        today, "OTH", "I", "Calibrate external measurement equipment",
        tag_no="EXT-INSTR-01", actor="PLN",
        requesting_entity="Quality Department", legacy_no="QAD-REQ-04",
        paper_request_date=today,
    )
    sr = db.create_sr(
        today, "OTHER", "Calibration support", "OTH",
        wr_no=wr, actor="PLN", executor="Calibration Contractor",
        tag_no="EXT-INSTR-01",
    )
    db.set_sr_status(
        sr, "C", remarks="Calibration completed for requester review", actor="PLN",
        delay_evaluation="Service Delivered on Time"
    )

    with pytest.raises(ValueError, match="Only the requesting department"):
        db.accept_sr(sr, "OTH", True)

    db.accept_sr(sr, "PLN", False, "Calibration certificate is missing")
    returned = db.query(
        "SELECT status, accepted_date FROM service_requests WHERE doc_no=?", (sr,)
    )[0]
    assert returned["status"] == "O"
    assert returned["accepted_date"] is None
    assert any(
        event["event"] == "SR_RETURNED"
        and event["note"] == "Calibration certificate is missing"
        and event["actor"] == "PLN"
        for event in db.timeline(sr)
    )

    db.set_sr_status(
        sr, "C", remarks="Calibration certificate received", actor="PLN",
        delay_evaluation="Service Delivered on Time"
    )
    db.accept_sr(sr, "PLN", True)
    accepted = db.query(
        "SELECT accepted_by, accepted_date FROM service_requests WHERE doc_no=?",
        (sr,),
    )[0]
    assert accepted["accepted_by"] == "PLN"
    assert accepted["accepted_date"]

@pytest.mark.parametrize(
    "external_request,jobs,service_requests,inspections,expected",
    [
        ({"status": "NEW"}, [], [], [], "Pending Review"),
        ({"status": "STUDY"}, [], [], [], "Under Review"),
        ({"status": "NEW"}, [], [],
         [{"status": "P", "sent_at": None}], "Awaiting Inspection"),
        ({"status": "CONVERTED"},
         [{"status": "P", "progress": 0}], [], [], "Awaiting Execution"),
        ({"status": "CONVERTED"},
         [{"status": "O", "progress": 40}], [], [], "In Progress"),
        ({"status": "CONVERTED"},
         [{"status": "C", "progress": 100}], [], [], "Awaiting Planning Confirmation"),
        ({"status": "CONVERTED"},
         [{"status": "C", "accepted_date": "2026-12-14"}], [], [], "Completed"),
        ({"status": "CONVERTED"}, [], [],
         [{"status": "P", "sent_at": None}], "Awaiting Inspection"),
        ({"status": "CONVERTED"}, [], [],
         [{"status": "O", "sent_at": None}], "Inspection in Progress"),
        ({"status": "CONVERTED"}, [], [],
         [{"status": "C", "sent_at": None}], "Awaiting Report Dispatch"),
        ({"status": "CONVERTED"}, [], [],
         [{"status": "C", "sent_at": "2026-12-14"}], "Completed"),
    ],
)
def test_external_work_status_summarizes_workflow(
    external_request, jobs, service_requests, inspections, expected
):
    assert _external_work_status(
        external_request, jobs, service_requests, inspections
    ) == expected




def test_planning_cannot_issue_or_review_without_shared_day_type(monkeypatch):
    from datetime import date, datetime
    day = date(2098, 6, 1)
    monkeypatch.setattr(db, "NOW_FN", lambda: datetime.combine(day, datetime.min.time()))
    with pytest.raises(ValueError, match="shared day type has not been set"):
        db.create_wr(day, "REF", "M", "Planning gate test", tag_no="DAYTYPE-GATE-01", actor="PLN")
    db.set_daily_workday_type(day, "NORMAL", "Planning User", "PLN")
    wr = db.create_wr(
        day, "REF", "M", "Planning gate test",
        tag_no="DAYTYPE-GATE-01", actor="PLN",
    )
    assert wr


def test_non_working_day_allows_emergency_hours_without_attendance(monkeypatch):
    from datetime import date, datetime
    day = date(2098, 6, 2)
    monkeypatch.setattr(db, "NOW_FN", lambda: datetime.combine(day, datetime.min.time()))
    db.set_daily_workday_type(day, "NON_WORKING", "Planning User", "PLN")
    wr = db.create_wr(
        day, "REF", "M", "Emergency maintenance on a non-working day",
        tag_no="DAYTYPE-EMERGENCY-01", actor="PLN",
    )
    wo = db.create_job(
        "WO", day, "M", "Emergency maintenance on a non-working day",
        wr_no=wr, actor="PLN", tag_no="DAYTYPE-EMERGENCY-01",
    )
    db.set_daily_labor(
        wo, day, workers=2, tech_hours=12, ot_hours=2, actor_dept="M"
    )
    # The legacy labor API must apply the same non-working-day exemption.
    db.add_labor(
        wo, day, workers=2, tech_hours=12, ot_hours=2,
        actor="M", actor_dept="M",
    )
    set_approved_headcount("M", 5)
    db.save_manpower(
        day, "M", actor_dept="M", technicians=1, shift_rest=4,
    )
    manpower = db.get_manpower(day, "M")
    assert manpower["approved"] == 5
    assert manpower["technicians"] == 1
    assert manpower["shift_rest"] == 4

    capacity = db.get_daily_labor_capacity(day, "M")
    assert capacity["is_non_working_day"] is True
    assert capacity["attendance_required"] is True
    assert capacity["used"] == 12
    assert capacity["capacity"] == 0
    assert capacity["used"] > capacity["capacity"]


def test_maintenance_departments_require_shared_day_type_and_can_record_rest_day_work(monkeypatch):
    from datetime import date, datetime

    day = date(2098, 6, 3)
    monkeypatch.setattr(db, "NOW_FN", lambda: datetime.combine(day, datetime.min.time()))

    for department in ("M", "E", "I"):
        with pytest.raises(ValueError, match="shared day type has not been set"):
            db.create_wr(
                day, department, "E", "Maintenance daily request",
                tag_no=f"DAYTYPE-MAINT-GATE-{department}-01", actor=department,
            )

    # Electrical is the first department to classify the shared day.
    db.set_daily_workday_type(day, "NON_WORKING", "Electrical User", "E")

    # The selecting department can request a correction if it discovers an error.
    correction_id = db.request_daily_workday_type_change(
        day, "NORMAL", "Electrical identified an incorrect day classification",
        "Electrical User", "E",
    )
    assert correction_id
    assert db.get_daily_workday_type(day)["day_type"] == "NON_WORKING"

    # Mechanical can independently object; neither request changes the active type.
    objection_id = db.request_daily_workday_type_change(
        day, "NORMAL", "Mechanical considers this a regular workday",
        "Mechanical User", "M",
    )
    assert objection_id
    pending_ids = {
        row["id"] for row in db.list_daily_workday_type_change_requests("PENDING")
        if row["work_date"] == day.isoformat()
    }
    assert {correction_id, objection_id} <= pending_ids
    assert db.get_daily_workday_type(day)["day_type"] == "NON_WORKING"

    # Work remains possible as an emergency while the Admin decision is pending.
    wr = db.create_wr(
        day, "M", "E", "Electrical emergency request",
        tag_no="DAYTYPE-MAINT-GATE-01", actor="M",
    )
    wo = db.create_job(
        "WO", day, "E", "Electrical emergency repair",
        wr_no=wr, actor="PLN", tag_no="DAYTYPE-MAINT-GATE-01",
    )
    db.set_stock_checked(wo, True, actor="E")
    db.set_daily_labor(
        wo, day, workers=2, tech_hours=10, ot_hours=2,
        actor="Electrical User", actor_dept="E",
    )
    capacity = db.get_daily_labor_capacity(day, "E")
    assert capacity["is_non_working_day"] is True
    assert capacity["attendance_required"] is True
    assert capacity["used"] == 10



def test_auto_suspend_only_runs_for_unworked_normal_days(monkeypatch):
    from datetime import date, datetime, timedelta
    normal_day = date(2098, 6, 10)
    next_day = normal_day + timedelta(days=1)
    monkeypatch.setattr(db, "NOW_FN", lambda: datetime.combine(normal_day, datetime.min.time()))
    db.set_daily_workday_type(normal_day, "NORMAL", "Planning User", "PLN")
    wr = db.create_wr(
        normal_day, "REF", "M", "Automatic pending test",
        tag_no="AUTO-PENDING-01", actor="PLN",
    )
    wo = db.create_job(
        "WO", normal_day, "M", "Automatic pending test",
        wr_no=wr, actor="PLN", tag_no="AUTO-PENDING-01",
    )
    db.set_stock_checked(wo, True, actor="M")
    db.set_job_status(wo, "O", 30, actor="M")
    monkeypatch.setattr(db, "NOW_FN", lambda: datetime.combine(next_day, datetime.min.time()))
    # Missing hours are not evidence that execution must be suspended.
    assert db.auto_suspend_unworked_work_orders(from_date=normal_day) == 0
    saved = db.get_job(wo)
    assert saved["status"] == "O"
    assert saved["progress"] == 30
    assert not any(
        event["event"] == "JOB_PENDING" and event["actor"] == "SYSTEM"
        for event in db.timeline(wo)
    )
    # Compatibility calls remain harmless and idempotent.
    assert db.auto_suspend_unworked_work_orders(from_date=normal_day) == 0



def test_auto_suspend_does_not_suspend_work_before_its_start_date(monkeypatch):
    from datetime import date, datetime, timedelta
    normal_day = date(2098, 6, 20)
    start_day = normal_day + timedelta(days=1)
    as_of = start_day + timedelta(days=1)
    monkeypatch.setattr(db, "NOW_FN", lambda: datetime.combine(normal_day, datetime.min.time()))
    db.set_daily_workday_type(normal_day, "NORMAL", "Planning User", "PLN")
    wr = db.create_wr(
        normal_day, "REF", "M", "Later-starting work order test",
        tag_no="AUTO-PENDING-LATER-01", actor="PLN",
    )
    wo = db.create_job(
        "WO", normal_day, "M", "Later-starting work order test",
        wr_no=wr, actor="PLN", tag_no="AUTO-PENDING-LATER-01",
    )
    db.set_stock_checked(wo, True, actor="M")
    db.set_job_status(wo, "O", 20, on_date=start_day, actor="M")
    monkeypatch.setattr(db, "NOW_FN", lambda: datetime.combine(as_of, datetime.min.time()))
    db.auto_suspend_unworked_work_orders(from_date=normal_day)
    assert db.get_job(wo)["status"] == "O"


def test_auto_suspend_skips_non_working_days(monkeypatch):
    from datetime import date, datetime, timedelta
    rest_day = date(2098, 6, 12)
    next_day = rest_day + timedelta(days=1)
    monkeypatch.setattr(db, "NOW_FN", lambda: datetime.combine(rest_day, datetime.min.time()))
    db.set_daily_workday_type(rest_day, "NON_WORKING", "Mechanical User", "M")
    wr = db.create_wr(
        rest_day, "REF", "M", "Emergency rest-day job",
        tag_no="AUTO-PENDING-REST-01", actor="PLN",
    )
    wo = db.create_job(
        "WO", rest_day, "M", "Emergency rest-day job",
        wr_no=wr, actor="PLN", tag_no="AUTO-PENDING-REST-01",
    )
    db.set_stock_checked(wo, True, actor="M")
    db.set_job_status(wo, "O", 20, actor="M")
    monkeypatch.setattr(db, "NOW_FN", lambda: datetime.combine(next_day, datetime.min.time()))
    assert db.auto_suspend_unworked_work_orders(from_date=rest_day) == 0
    assert db.get_job(wo)["status"] == "O"


def test_planning_work_group_actions_require_shared_day_type(monkeypatch):
    from datetime import date, datetime

    day = date(2098, 6, 4)
    monkeypatch.setattr(db, "NOW_FN", lambda: datetime.combine(day, datetime.min.time()))

    with pytest.raises(ValueError, match="shared day type has not been set"):
        db.create_group(day, "Daily planning group", actor="PLN")
    with pytest.raises(ValueError, match="shared day type has not been set"):
        db.link_to_group("WR-NOT-YET-CREATED", "WG-NOT-YET-CREATED", actor="PLN")
    with pytest.raises(ValueError, match="shared day type has not been set"):
        db.plan_keep("PLAN-NOT-YET-CREATED", "Retention reason", actor="PLN")

    db.set_daily_workday_type(day, "NORMAL", "Planning User", "PLN")
    group = db.create_group(day, "Daily planning group", actor="PLN")
    wr = db.create_wr(
        day, "REF", "M", "Daily planning group member",
        tag_no="DAYTYPE-WG-01", actor="REF",
    )
    db.link_to_group(wr, group, actor="PLN")
    saved = db.query(
        "SELECT group_no FROM work_requests WHERE doc_no=?", (wr,)
    )[0]["group_no"]
    assert saved == group


def test_admin_rest_day_correction_restores_work_orders_auto_suspended_for_that_day(monkeypatch):
    from datetime import date, datetime, timedelta

    day = date(2098, 6, 25)
    next_day = day + timedelta(days=1)
    monkeypatch.setattr(db, "NOW_FN", lambda: datetime.combine(day, datetime.min.time()))
    db.set_daily_workday_type(day, "NORMAL", "Planning User", "PLN")
    wr = db.create_wr(
        day, "REF", "M", "Admin rest-day correction test",
        tag_no="DAYTYPE-REST-RESTORE-01", actor="PLN",
    )
    wo = db.create_job(
        "WO", day, "M", "Admin rest-day correction test",
        wr_no=wr, actor="PLN", tag_no="DAYTYPE-REST-RESTORE-01",
    )
    db.set_stock_checked(wo, True, actor="M")
    db.set_job_status(wo, "O", 45, actor="M")

    monkeypatch.setattr(db, "NOW_FN", lambda: datetime.combine(next_day, datetime.min.time()))
    assert db.auto_suspend_unworked_work_orders(from_date=day) == 0
    assert db.get_job(wo)["status"] == "O"
    assert db.get_job(wo)["progress"] == 45

    try:
        db.create_admin_account("admin", "CorrectHorseBattery12")
    except ValueError:
        pass
    token = db.admin_login("admin", "CorrectHorseBattery12")
    assert token
    db.admin_set_daily_workday_type(
        day, "NON_WORKING", token,
        "Department coordination confirmed that this was a weekly rest day",
    )

    restored = db.get_job(wo)
    assert restored["status"] == "O"
    assert restored["progress"] == 45
    assert "Automatically moved to Pending" not in (restored["remarks"] or "")
    timeline = db.timeline(wo)
    assert not any(
        event["event"] == "JOB_PENDING" and event["actor"] == "SYSTEM"
        for event in timeline
    )
    assert db.get_daily_workday_type(day)["day_type"] == "NON_WORKING"
    db.admin_logout(token)


def test_admin_changes_rest_day_to_normal_and_rechecks_auto_pending(monkeypatch):
    from datetime import date, datetime, timedelta

    day = date(2098, 6, 26)
    next_day = day + timedelta(days=1)
    monkeypatch.setattr(db, "NOW_FN", lambda: datetime.combine(day, datetime.min.time()))
    db.set_daily_workday_type(day, "NON_WORKING", "Mechanical User", "M")
    wr = db.create_wr(
        day, "REF", "E", "Admin normal-day correction test",
        tag_no="DAYTYPE-REST-NORMAL-01", actor="PLN",
    )
    wo = db.create_job(
        "WO", day, "E", "Admin normal-day correction test",
        wr_no=wr, actor="PLN", tag_no="DAYTYPE-REST-NORMAL-01",
    )
    db.set_stock_checked(wo, True, actor="E")
    db.set_job_status(wo, "O", 30, actor="E")

    monkeypatch.setattr(db, "NOW_FN", lambda: datetime.combine(next_day, datetime.min.time()))
    assert db.auto_suspend_unworked_work_orders(from_date=day) == 0
    assert db.get_job(wo)["status"] == "O"

    try:
        db.create_admin_account("admin", "CorrectHorseBattery12")
    except ValueError:
        pass
    token = db.admin_login("admin", "CorrectHorseBattery12")
    assert token
    db.admin_set_daily_workday_type(
        day, "NORMAL", token,
        "Reviewed the records and confirmed that this was a normal workday",
    )

    assert db.get_daily_workday_type(day)["day_type"] == "NORMAL"
    assert db.get_job(wo)["status"] == "O"
    assert db.get_job(wo)["progress"] == 30
    assert not any(
        event["event"] == "JOB_PENDING" and event["actor"] == "SYSTEM"
        for event in db.timeline(wo)
    )
    db.admin_logout(token)


def test_simultaneous_conflicting_daily_workday_selection_keeps_first_saved_type(monkeypatch):
    """A later conflicting department selection must never overwrite the shared day."""
    from datetime import date, datetime

    day = date(2099, 12, 31)
    # Keep this test independent from persistent/system-classified test databases.
    with db.tx() as conn:
        conn.execute("DELETE FROM daily_workday_type_history WHERE work_date=?", (day.isoformat(),))
        conn.execute("DELETE FROM daily_workday_types WHERE work_date=?", (day.isoformat(),))
    monkeypatch.setattr(
        db, "NOW_FN", lambda: datetime.combine(day, datetime.min.time())
    )

    db.set_daily_workday_type(day, "NORMAL", "Mechanical User", "M")

    with pytest.raises(ValueError, match="conflicting selection was not saved"):
        db.set_daily_workday_type(day, "NON_WORKING", "Electrical User", "E")

    current = db.get_daily_workday_type(day)
    assert current["day_type"] == "NORMAL"
    assert current["created_by"] == "Mechanical User"
    assert current["created_dept"] == "M"

    history = db.query(
        "SELECT old_type,new_type,action,actor_dept "
        "FROM daily_workday_type_history WHERE work_date=? ORDER BY id",
        (day.isoformat(),),
    )
    assert len(history) == 1
    assert history[0]["action"] == "INITIAL_SET"
    assert history[0]["new_type"] == "NORMAL"
    assert history[0]["actor_dept"] == "M"


def test_new_work_request_can_be_returned_edited_and_resubmitted_same_number(today):
    wr = db.create_wr(today, "REF", "M", "Initial description",
                      tag_no="WR-RETURN-01", actor="REF")
    with pytest.raises(ValueError, match="reason"):
        db.wr_review(wr, "RETURN", "PLN", "")
    db.wr_review(wr, "RETURN", "PLN", "Clarify the equipment location")

    returned = db.query("SELECT * FROM work_requests WHERE doc_no=?", (wr,))[0]
    assert returned["status"] == "RETURNED"
    assert returned["reject_reason"] == "Clarify the equipment location"

    with pytest.raises(ValueError, match="original requesting department"):
        db.update_returned_wr(wr, {"description": "Unauthorized edit"}, "OM")

    same_number = db.update_returned_wr(
        wr,
        {"description": "Corrected description", "location": "North Unit"},
        "REF",
    )
    assert same_number == wr
    resubmitted = db.query("SELECT * FROM work_requests WHERE doc_no=?", (wr,))[0]
    assert resubmitted["status"] == "NEW"
    assert resubmitted["description"] == "Corrected description"
    assert resubmitted["location"] == "North Unit"
    events = [event["event"] for event in db.timeline(wr)]
    assert "WR_RETURNED_FOR_CORRECTION" in events
    assert "WR_RESUBMITTED" in events



def test_studied_work_request_can_be_returned_for_correction(today):
    wr = db.create_wr(today, "REF", "M", "Request under study",
                      tag_no="WR-STUDY-RETURN-01", actor="REF")
    db.wr_review(wr, "STUDY", "PLN")

    with pytest.raises(ValueError, match="reason"):
        db.wr_review(wr, "RETURN", "PLN", "")
    db.wr_review(wr, "RETURN", "PLN", "Clarify the required maintenance scope")

    returned = db.query(
        "SELECT status, reject_reason FROM work_requests WHERE doc_no=?", (wr,)
    )[0]
    assert returned["status"] == "RETURNED"
    assert returned["reject_reason"] == "Clarify the required maintenance scope"

    events = [event["event"] for event in db.timeline(wr)]
    assert "WR_STUDY" in events
    assert "WR_RETURNED_FOR_CORRECTION" in events

    same_number = db.update_returned_wr(
        wr, {"description": "Clarified maintenance scope"}, "REF"
    )
    assert same_number == wr
    resubmitted = db.query(
        "SELECT status, description FROM work_requests WHERE doc_no=?", (wr,)
    )[0]
    assert resubmitted["status"] == "NEW"
    assert resubmitted["description"] == "Clarified maintenance scope"


def test_returned_work_request_can_be_cancelled_only_by_requester_with_reason(today):
    wr = db.create_wr(today, "REF", "M", "Request to cancel",
                      tag_no="WR-CANCEL-01", actor="REF")
    db.wr_review(wr, "RETURN", "PLN", "Please clarify scope")

    with pytest.raises(ValueError, match="reason"):
        db.cancel_returned_wr(wr, "REF", "")
    with pytest.raises(ValueError, match="original requesting department"):
        db.cancel_returned_wr(wr, "OM", "No longer required")

    db.cancel_returned_wr(wr, "REF", "Work is no longer required")
    row = db.query("SELECT status, reject_reason FROM work_requests WHERE doc_no=?", (wr,))[0]
    assert row["status"] == "CANCELLED"
    assert row["reject_reason"] == "Work is no longer required"
    assert any(event["event"] == "WR_CANCELLED" for event in db.timeline(wr))


def test_work_request_with_child_document_cannot_be_returned(today):
    wr = db.create_wr(today, "REF", "M", "Already issued",
                      tag_no="WR-CHILD-01", actor="REF")
    db.create_job("WO", today, "M", "Already issued", wr_no=wr,
                  actor="PLN", requesting_dept="REF", tag_no="WR-CHILD-01")
    with pytest.raises(ValueError, match="supporting documents"):
        db.wr_review(wr, "RETURN", "PLN", "Please correct")


def test_unclassified_date_does_not_accept_work_hours(today):
    from datetime import timedelta
    # Keep separate from the planning-daily workday fixture's +8000..+8002 dates.
    work_day = today + timedelta(days=9000)
    wr = db.create_wr(work_day, "REF", "M", "Unclassified date", tag_no="UNCLASSIFIED-01", actor="REF")
    wo = db.create_job("WO", work_day, "M", "Unclassified date", wr_no=wr,
                       actor="PLN", requesting_dept="REF", tag_no="UNCLASSIFIED-01")
    assert db.get_daily_workday_type(work_day) is None
    with pytest.raises(ValueError, match="No work can be recorded for an unclassified date"):
        db.add_labor(wo, work_day, tech_hours=1, actor_dept="M")
    with pytest.raises(ValueError, match="No work can be recorded for an unclassified date"):
        db.add_labor(wo, work_day, ot_hours=1, actor_dept="M")
    capacity = db.get_daily_labor_capacity(work_day, "M")
    assert capacity["capacity"] == 0
    assert capacity["contractor_capacity"] == 0
    assert capacity["supervisor_capacity"] == 0


def test_timeline_records_authenticated_department_username(today):
    db.set_event_actor_identity(
        "Refinery Supervisor", "REF", username="ref.supervisor"
    )
    try:
        wr = db.create_wr(
            today, "REF", "M", "Account identity audit test",
            tag_no="ACCOUNT-AUDIT-IDENTITY-01", actor="REF",
        )
        events = db.timeline(wr)
        assert events
        assert events[-1]["actor"] == "Refinery Supervisor [ref.supervisor] — REF"
    finally:
        db.set_event_actor_identity(None, None, None)

def test_inspection_linked_service_request_has_inspection_acceptance_and_links(today):
    set_normal_workday(today)
    wr = db.create_wr(
        today, "REF", "M", "Prepare equipment for inspection",
        tag_no="SR-TIR-LINK-01", actor="REF",
    )
    tir = db.create_tir(today, wr, "Visual inspection", actor="PLN")
    db.tir_study(
        tir, [{"kind": "SCAFFOLD", "detail": "Access platform"}], actor="INSP"
    )
    sr = db.create_sr(
        today, "OTHER", "Provide access platform", wr_no=wr,
        actor="PLN", executor="Scaffolding Contractor",
        tag_no="SR-TIR-LINK-01",
    )
    db.tir_link_req(tir, "R1", sr, actor="PLN")

    assert db.sr_inspection_links(sr) == [
        {"tir_no": tir, "requirement_id": "R1"}
    ]
    assert db.query(
        "SELECT requesting_dept FROM service_requests WHERE doc_no=?", (sr,)
    )[0]["requesting_dept"] == "INSP"

    db.set_sr_status(
        sr, "C", remarks="Access platform installed", actor="PLN",
        delay_evaluation="Service Delivered on Time"
    )
    with pytest.raises(ValueError, match="Only Inspection"):
        db.accept_sr(sr, "REF", True)

    db.accept_sr(sr, "INSP", False, "Access platform needs a guardrail")
    returned = db.query(
        "SELECT status, accepted_date FROM service_requests WHERE doc_no=?", (sr,)
    )[0]
    assert returned["status"] == "O"
    assert returned["accepted_date"] is None
    assert any(
        event["event"] == "SR_RETURNED"
        and event["actor"] == "INSP"
        and event["note"] == "Access platform needs a guardrail"
        for event in db.timeline(sr)
    )

    db.set_sr_status(
        sr, "C", remarks="Guardrail installed", actor="PLN",
        delay_evaluation="Service Delivered on Time"
    )
    db.accept_sr(sr, "INSP", True)
    accepted = db.query(
        "SELECT accepted_by, accepted_date FROM service_requests WHERE doc_no=?",
        (sr,),
    )[0]
    assert accepted["accepted_by"] == "INSP"
    assert accepted["accepted_date"]


def test_service_request_returned_material_cannot_exceed_quantity(today):
    set_normal_workday(today)
    wr = db.create_wr(
        today, "REF", "M", "Service material quantity validation",
        tag_no="SR-MAT-RETURN-01", actor="REF",
    )
    sr = db.create_sr(
        today, "OTHER", "External service", wr_no=wr,
        actor="PLN", executor="Service Contractor",
        tag_no="SR-MAT-RETURN-01",
    )

    with pytest.raises(ValueError, match="Returned quantity cannot exceed"):
        db.add_sr_material(
            sr, "MAT-RETURN-01", "Consumable material", "kg",
            qty=2, returned=3, actor="PLN",
        )
    assert not db.query("SELECT 1 FROM sr_materials WHERE sr_no=?", (sr,))

    db.add_sr_material(
        sr, "MAT-RETURN-01", "Consumable material", "kg",
        qty=2, returned=2, actor="PLN",
    )
    material = db.query(
        "SELECT qty, returned FROM sr_materials WHERE sr_no=?", (sr,)
    )[0]
    assert material["qty"] == 2
    assert material["returned"] == 2



def test_annual_plan_return_cancel_and_manual_resubmission_keep_document_history(today):
    equipment_id = db.save_equipment(
        "PLAN-LIFECYCLE-01", "Annual plan lifecycle equipment", "Test Area"
    )
    plan_code = "AP-LIFECYCLE-01"
    item_key = "PUMP|1"
    with db.tx() as conn:
        conn.execute(
            "INSERT INTO plan_items(year, prod_dept, dept, plan_type, equipment_id, "
            "month, notes, item_key, plan_code) VALUES(?,?,?,?,?,?,?,?,?)",
            (today.year, "REF", "M", "PM", equipment_id, today.month,
             "Lifecycle test", item_key, plan_code),
        )
    ref = f"{today.year}|REF|{item_key}|{today.month}"

    first_wr = db.plan_send_wr(ref, "REF")
    db.wr_review(first_wr, "RETURN", "PLN", "Clarify inspection scope")

    returned = next(
        item for item in db.plan_due_items("REF", today)
        if item["ref"] == ref
    )
    assert returned["state"] == "SENT"
    assert returned["wr_no"] == first_wr
    assert returned["wr_status"] == "RETURNED"
    assert returned["wr_reason"] == "Clarify inspection scope"

    db.cancel_returned_wr(first_wr, "REF", "Work no longer required")
    due = next(
        item for item in db.plan_due_items("REF", today)
        if item["ref"] == ref
    )
    assert due["state"] == "DUE"
    assert due["wr_no"] is None
    assert due["cancelled_wr_no"] == first_wr
    assert due["cancelled_wr_reason"] == "Work no longer required"

    history = db.plan_code_docs(plan_code)
    assert any(row["doc_no"] == first_wr and row["status"] == "CANCELLED"
               for row in history)

    second_wr = db.plan_send_wr(ref, "REF")
    assert second_wr != first_wr
    assert db.query(
        "SELECT plan_code, plan_ref FROM work_requests WHERE doc_no=?",
        (second_wr,),
    )[0] == {"plan_code": plan_code, "plan_ref": ref}
    history = db.plan_code_docs(plan_code)
    assert {row["doc_no"] for row in history if row["kind"] == "Work Request"} == {
        first_wr, second_wr
    }
    # The permanent plan_ref must still reveal an active WR if a legacy or
    # inconsistent plan_items pointer is missing.
    with db.tx() as conn:
        conn.execute("UPDATE plan_items SET wr_no=NULL WHERE plan_code=?", (plan_code,))
    linked = next(
        item for item in db.plan_due_items("REF", today)
        if item["ref"] == ref
    )
    assert linked["wr_no"] == second_wr
    with pytest.raises(ValueError, match="already been submitted"):
        db.plan_send_wr(ref, "REF")
    active = db.query(
        "SELECT doc_no FROM work_requests WHERE plan_ref=? "
        "AND status NOT IN ('CANCELLED','REJECTED')",
        (ref,),
    )
    assert [row["doc_no"] for row in active] == [second_wr]



def test_annual_plan_closed_work_request_does_not_block_new_request(today):
    set_normal_workday(today)
    tag = "PLAN-CLOSED-REISSUE-01"
    equipment_id = db.save_equipment(
        tag, "Annual plan completed equipment", "Test Area"
    )
    plan_code = "AP-CLOSED-REISSUE-01"
    item_key = "PUMP|CLOSED-REISSUE-1"
    with db.tx() as conn:
        conn.execute(
            "INSERT INTO plan_items(year, prod_dept, dept, plan_type, equipment_id, "
            "month, item_key, plan_code) VALUES(?,?,?,?,?,?,?,?)",
            (today.year, "REF", "M", "PM", equipment_id, today.month,
             item_key, plan_code),
        )
    ref = f"{today.year}|REF|{item_key}|{today.month}"

    completed_wr = db.create_wr(
        today, "REF", "M", "Completed annual plan work",
        tag_no=tag, actor="REF", plan_ref=ref, plan_code=plan_code,
    )
    completed_wo = db.create_job(
        "WO", today, "M", "Completed annual plan work order",
        actor="PLN", wr_no=completed_wr, tag_no=tag, plan_code=plan_code,
    )
    with db.tx() as conn:
        conn.execute(
            "UPDATE jobs SET status='C', accepted_date=?, accepted_by='REF' WHERE doc_no=?",
            (today.isoformat(), completed_wo),
        )
        conn.execute(
            "UPDATE work_requests SET status='CLOSED', accepted_date=?, accepted_by='REF' "
            "WHERE doc_no=?",
            (today.isoformat(), completed_wr),
        )
        conn.execute(
            "UPDATE plan_items SET wr_no=? WHERE plan_code=?",
            (completed_wr, plan_code),
        )

    completed = next(
        item for item in db.plan_due_items("REF", today)
        if item["code"] == plan_code
    )
    assert completed["wr_no"] == completed_wr
    assert completed["wr_status"] == "CLOSED"
    assert completed["status"] == "C"

    new_wr = db.plan_send_wr(ref, "REF")
    assert new_wr != completed_wr
    current = next(
        item for item in db.plan_due_items("REF", today)
        if item["code"] == plan_code
    )
    assert current["wr_no"] == new_wr
    assert current["wr_status"] == "NEW"
    assert current["status"] == "REQ"
    assert {
        row["doc_no"] for row in db.plan_code_docs(plan_code)
        if row["kind"] == "Work Request"
    } == {completed_wr, new_wr}


def test_annual_plan_planning_notes_record_obstacles_without_changing_due_state(today):
    set_normal_workday(today)
    equipment_id = db.save_equipment(
        "PLAN-NOTE-01", "Annual plan note equipment", "Test Area"
    )
    plan_code = "AP-PLANNING-NOTE-01"
    # item_key is the grouping key for multi-equipment plan rows; keep this
    # fixture distinct from the lifecycle test's plan item.
    item_key = "PUMP|PLANNING-NOTE-1"
    with db.tx() as conn:
        conn.execute(
            "INSERT INTO plan_items(year, prod_dept, dept, plan_type, equipment_id, "
            "month, item_key, plan_code) VALUES(?,?,?,?,?,?,?,?)",
            (today.year, "REF", "M", "PM", equipment_id, today.month,
             item_key, plan_code),
        )

    before = next(
        item for item in db.plan_due_items("REF", today)
        if item["code"] == plan_code
    )
    db.plan_add_note(plan_code, "Spare parts are not available", "PLN")
    after_first = next(
        item for item in db.plan_due_items("REF", today)
        if item["code"] == plan_code
    )
    assert after_first["state"] == before["state"]
    assert after_first["status"] == before["status"]
    assert after_first["year"] == before["year"]
    assert after_first["month"] == before["month"]
    assert after_first["decision"] == "NOTE"
    assert after_first["reason"] == "Spare parts are not available"

    db.plan_add_note(plan_code, "Specialist company is unavailable this month", "PLN")
    history = db.plan_events(plan_code)
    assert [event["event"] for event in history] == ["PLAN_NOTE", "PLAN_NOTE"]
    assert [event["note"] for event in history] == [
        "Spare parts are not available",
        "Specialist company is unavailable this month",
    ]
    latest = next(
        item for item in db.plan_due_items("REF", today)
        if item["code"] == plan_code
    )
    assert latest["state"] == before["state"]
    assert latest["reason"] == "Specialist company is unavailable this month"


def test_annual_plan_completion_waits_for_inspection_report_dispatch(today):
    wr = db.create_wr(
        today, "REF", "M", "Annual plan inspection completion",
        tag_no="PLAN-INSP-COMPLETE-01", actor="REF",
    )
    plan_code = "AP-INSP-COMPLETE-01"
    with db.tx() as conn:
        conn.execute(
            "UPDATE work_requests SET plan_code=? WHERE doc_no=?",
            (plan_code, wr),
        )
    tir = db.create_tir(
        today, wr, "Annual plan inspection", actor="PLN",
        types=["VISUAL"], reason="PLAN",
    )
    assert db.pm_status(wr) == "WO"

    db.tir_study(tir, [], "INSP")
    db.set_tir_status(tir, "O", "INSP")
    db.submit_tir(tir, "Inspection findings", actor="INSP")
    assert db.pm_status(wr) == "O"

    db.tir_send(tir, "PLN")
    assert db.pm_status(wr) == "C"


def test_daily_work_request_history_preserves_cancellation_date_and_reason():
    request = {"doc_no": "WR-CANCEL-HISTORY-01"}
    events = [
        {
            "doc_no": "WR-CANCEL-HISTORY-01",
            "event": "WR_RETURNED_FOR_CORRECTION",
            "ts": "2026-12-27 09:00:00",
            "note": "Clarify scope",
        },
        {
            "doc_no": "WR-CANCEL-HISTORY-01",
            "event": "WR_CANCELLED",
            "ts": "2026-12-28 11:35:00",
            "note": "Work is no longer required",
        },
    ]

    result = db._apply_daily_work_request_history([request], events)[0]
    assert result["status"] == "CANCELLED"
    assert result["reject_reason"] == "Work is no longer required"
    assert result["cancelled_date"] == "2026-12-28"

    entry = db._wr_entry(
        {
            "doc_no": "WR-CANCEL-HISTORY-01",
            "description": "Cancellation audit",
            "doc_date": "2026-12-26",
            "tag_no": None,
            "equipment_name": None,
            "location": None,
            "requesting_dept": "REF",
            "exec_dept": "M",
            "status": result["status"],
            "group_no": "WG-CANCEL-HISTORY-01",
            "reject_reason": result["reject_reason"],
            "cancelled_date": result["cancelled_date"],
            "accepted_date": None,
            "accepted_by": None,
            "notes": "Original request note",
        },
        [],
    )
    assert entry["cancelled_date"] == "2026-12-28"
    assert entry["reject_reason"] == "Work is no longer required"


def test_work_group_progress_uses_work_request_progress_and_excludes_cancelled():
    requests = [
        {"wr_status": "CONVERTED", "status": "O", "progress": 60, "children": []},
        {"wr_status": "CLOSED", "status": "C", "progress": 100, "children": []},
        {"wr_status": "CANCELLED", "status": "P", "progress": 0, "children": []},
    ]
    summary = db._group_summary(requests)
    assert summary["progress"] == 80
    assert summary["status"] == "O"


def test_work_group_returned_new_and_study_requests_block_completion():
    complete = {"wr_status": "CLOSED", "status": "C", "progress": 100, "children": []}
    for state in ("RETURNED", "NEW", "STUDY"):
        pending = {"wr_status": state, "status": "P", "progress": 0, "children": []}
        assert db.suggest_group_status([], [complete, pending]) == "P"


def test_work_group_cancelled_request_is_excluded_but_does_not_complete_empty_group():
    cancelled = {"wr_status": "CANCELLED", "status": "P", "progress": 0, "children": []}
    summary = db._group_summary([cancelled])
    assert summary["progress"] == 0
    assert summary["status"] == "P"


def test_closed_work_request_is_one_hundred_percent_without_execution_children():
    request = {
        "doc_no": "WR-M-26-999", "description": "Accepted work",
        "doc_date": "2026-12-28", "tag_no": None, "equipment_name": None,
        "location": None, "requesting_dept": "REF", "exec_dept": "M",
        "status": "CLOSED", "group_no": "WG-PLN-26-001",
        "reject_reason": None, "accepted_date": "2026-12-28",
        "accepted_by": "REF", "notes": None,
    }
    entry = db._wr_entry(request, [])
    assert entry["progress"] == 100
    assert entry["status"] == "C"
