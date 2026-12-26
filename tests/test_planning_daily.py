"""Historical snapshot projection for the Planning Daily report."""

from copy import deepcopy
from datetime import datetime, timedelta

import database as db
from database import (
    _apply_daily_historical_state,
    _apply_daily_work_request_history,
)


def _events_through(events, day):
    return [event for event in events if event["ts"][:10] <= day]


def test_daily_report_projects_document_status_to_selected_day():
    docs = {"WR-1": [
        {"kind": "WO", "doc_no": "WO-1", "status": "C", "progress": 100,
         "start_date": "2026-02-01", "end_date": "2026-02-08", "done_date": "2026-02-08",
         "closed": True},
        {"kind": "SR", "doc_no": "SR-1", "status": "C", "progress": 100,
         "start_date": "2026-02-02", "end_date": "2026-02-09", "done_date": "2026-02-09",
         "closed": True},
        {"kind": "TIR", "doc_no": "TIR-1", "status": "C", "progress": 100,
         "start_date": "2026-02-03", "end_date": "2026-02-10", "done_date": "2026-02-10",
         "closed": True},
    ]}

    result = _apply_daily_historical_state(docs, "2026-02-07", [])

    for row in result["WR-1"]:
        assert row["status"] == "P"
        assert row["progress"] == 0
        assert row["end_date"] is None
        assert row["done_date"] is None


def test_daily_report_keeps_completion_on_or_before_selected_day():
    docs = {"WR-1": [
        {"kind": "WO", "doc_no": "WO-1", "status": "C", "progress": 100,
         "start_date": "2026-02-01", "end_date": "2026-02-08", "done_date": "2026-02-08",
         "accepted_date": None, "auto_closed_at": None, "closed": False},
    ]}
    events = [
        {"doc_no": "WO-1", "ts": "2026-02-08 09:00:00", "event": "JOB_STATUS",
         "old_value": "O", "new_value": "C"},
        {"doc_no": "WO-1", "ts": "2026-02-08 09:00:01", "event": "JOB_PROGRESS",
         "old_value": 80, "new_value": "100%"},
    ]

    result = _apply_daily_historical_state(docs, "2026-02-08", events)

    assert result["WR-1"][0]["status"] == "C"
    assert result["WR-1"][0]["end_date"] == "2026-02-08"
    assert result["WR-1"][0]["done_date"] == "2026-02-08"
    assert result["WR-1"][0]["progress"] == 100
    assert result["WR-1"][0]["closed_today"] is True


def test_planning_daily_projection_replays_wo_and_sr_returns():
    docs = {"WR-1": [
        {"kind": "WO", "doc_no": "WO-1", "status": "C", "progress": 100,
         "start_date": "2026-02-01", "end_date": "2026-02-05", "done_date": "2026-02-05",
         "accepted_date": None, "auto_closed_at": None},
        {"kind": "SR", "doc_no": "SR-1", "status": "C", "progress": 100,
         "start_date": "2026-02-01", "end_date": "2026-02-05", "done_date": "2026-02-05",
         "accepted_date": None},
    ]}
    events = [
        {"doc_no": "WO-1", "ts": "2026-02-01 09:00:00", "event": "JOB_STATUS", "new_value": "O"},
        {"doc_no": "WO-1", "ts": "2026-02-02 09:00:00", "event": "JOB_PROGRESS", "new_value": "40%"},
        {"doc_no": "WO-1", "ts": "2026-02-03 09:00:00", "event": "JOB_STATUS", "new_value": "C"},
        {"doc_no": "WO-1", "ts": "2026-02-03 09:00:01", "event": "JOB_PROGRESS", "new_value": "100%"},
        {"doc_no": "WO-1", "ts": "2026-02-04 09:00:00", "event": "JOB_RETURNED"},
        {"doc_no": "WO-1", "ts": "2026-02-05 09:00:00", "event": "JOB_STATUS", "new_value": "C"},
        {"doc_no": "WO-1", "ts": "2026-02-05 09:00:01", "event": "JOB_PROGRESS", "new_value": "100%"},
        {"doc_no": "SR-1", "ts": "2026-02-01 09:00:00", "event": "SR_STATUS", "new_value": "O"},
        {"doc_no": "SR-1", "ts": "2026-02-02 09:00:00", "event": "SR_PROGRESS", "new_value": "40%"},
        {"doc_no": "SR-1", "ts": "2026-02-03 09:00:00", "event": "SR_STATUS", "new_value": "C"},
        {"doc_no": "SR-1", "ts": "2026-02-03 09:00:01", "event": "SR_PROGRESS", "new_value": "100%"},
        {"doc_no": "SR-1", "ts": "2026-02-04 09:00:00", "event": "SR_RETURNED"},
        {"doc_no": "SR-1", "ts": "2026-02-05 09:00:00", "event": "SR_STATUS", "new_value": "C"},
        {"doc_no": "SR-1", "ts": "2026-02-05 09:00:01", "event": "SR_PROGRESS", "new_value": "100%"},
    ]

    returned = _apply_daily_historical_state(
        docs, "2026-02-04", _events_through(events, "2026-02-04")
    )
    assert [(row["status"], row["progress"], row["end_date"])
            for row in returned["WR-1"]] == [("O", 90, None), ("O", 90, None)]

    completed = _apply_daily_historical_state(
        docs, "2026-02-05", _events_through(events, "2026-02-05")
    )
    assert [(row["status"], row["progress"], row["end_date"])
            for row in completed["WR-1"]] == [
                ("C", 100, "2026-02-05"), ("C", 100, "2026-02-05")
            ]


def test_planning_daily_projection_reconstructs_tir_status_and_progress():
    docs = {"WR-1": [
        {"kind": "TIR", "doc_no": "TIR-1", "status": "C", "progress": 100,
         "start_date": "2026-02-01", "end_date": "2026-02-03", "done_date": "2026-02-03"},
    ]}
    events = [
        {"doc_no": "TIR-1", "ts": "2026-02-02 09:00:00", "event": "TIR_FORM_SAVED",
         "field": "Status", "old_value": "P", "new_value": "O"},
        {"doc_no": "TIR-1", "ts": "2026-02-03 09:00:00", "event": "TIR_SUBMITTED",
         "old_value": "DRAFT", "new_value": "SUBMITTED"},
        {"doc_no": "TIR-1", "ts": "2026-02-04 09:00:00", "event": "TIR_SENT",
         "old_value": "SUBMITTED", "new_value": "SENT"},
    ]

    # Each projection must start from the same unmodified current-state fixture.
    # The helper intentionally updates rows in place, so retain independent snapshots.
    before = _apply_daily_historical_state(deepcopy(docs), "2026-02-01", [])
    during = _apply_daily_historical_state(
        deepcopy(docs), "2026-02-02", _events_through(events, "2026-02-02")
    )
    submitted = _apply_daily_historical_state(
        deepcopy(docs), "2026-02-03", _events_through(events, "2026-02-03")
    )
    sent = _apply_daily_historical_state(
        deepcopy(docs), "2026-02-04", _events_through(events, "2026-02-04")
    )

    assert (before["WR-1"][0]["status"], before["WR-1"][0]["progress"]) == ("P", 0)
    assert (during["WR-1"][0]["status"], during["WR-1"][0]["progress"]) == ("O", 50)
    assert (submitted["WR-1"][0]["status"], submitted["WR-1"][0]["progress"]) == ("C", 90)
    assert submitted["WR-1"][0]["end_date"] is None
    assert submitted["WR-1"][0]["closed"] is False
    assert (sent["WR-1"][0]["status"], sent["WR-1"][0]["progress"]) == ("C", 100)
    assert sent["WR-1"][0]["end_date"] == "2026-02-04"
    assert sent["WR-1"][0]["closed"] is True


def test_work_request_history_replays_review_conversion_service_and_rejection():
    requests = [
        {"doc_no": "WR-1", "status": "CONVERTED", "reviewed_at": "2026-02-03",
         "reject_reason": None},
        {"doc_no": "WR-2", "status": "REJECTED", "reviewed_at": "2026-02-03",
         "reject_reason": "Damaged"},
        {"doc_no": "WR-3", "status": "SERVICE", "reviewed_at": "2026-02-03",
         "reject_reason": None},
    ]
    events = [
        {"doc_no": "WR-1", "ts": "2026-02-02 09:00:00", "event": "WR_STUDY"},
        {"doc_no": "WR-1", "ts": "2026-02-03 09:00:00", "event": "WR_CONVERTED"},
        {"doc_no": "WR-2", "ts": "2026-02-03 10:00:00", "event": "WR_REJECTED",
         "note": "Damaged"},
        {"doc_no": "WR-3", "ts": "2026-02-03 11:00:00", "event": "WR_TO_SR"},
    ]

    before = _apply_daily_work_request_history(requests, [])
    assert [(row["status"], row["reviewed_at"], row["reject_reason"])
            for row in before] == [
                ("NEW", None, None), ("NEW", None, None), ("NEW", None, None)
            ]

    through_review = _apply_daily_work_request_history(
        requests, _events_through(events, "2026-02-02")
    )
    assert through_review[0]["status"] == "STUDY"
    assert through_review[0]["reviewed_at"] == "2026-02-02"
    assert through_review[1]["status"] == "NEW"

    through_decisions = _apply_daily_work_request_history(
        requests, _events_through(events, "2026-02-03")
    )
    assert [row["status"] for row in through_decisions] == [
        "CONVERTED", "REJECTED", "SERVICE"
    ]
    assert through_decisions[1]["reject_reason"] == "Damaged"


def test_work_request_history_replays_requester_closure():
    requests = [{
        "doc_no": "WR-CLOSE",
        "status": "CLOSED",
        "reviewed_at": "2026-02-03",
        "reject_reason": None,
        "accepted_date": "2026-02-04",
        "accepted_by": "REF",
    }]
    events = [{
        "doc_no": "WR-CLOSE",
        "ts": "2026-02-04 11:30:00",
        "event": "WR_ACCEPTED",
        "actor": "REF",
    }]

    before_closure = _apply_daily_work_request_history(requests, [])
    assert before_closure[0]["status"] == "NEW"
    assert before_closure[0]["accepted_date"] is None
    assert before_closure[0]["accepted_by"] is None

    after_closure = _apply_daily_work_request_history(
        requests, _events_through(events, "2026-02-04")
    )
    assert after_closure[0]["status"] == "CLOSED"
    assert after_closure[0]["accepted_date"] == "2026-02-04"
    assert after_closure[0]["accepted_by"] == "REF"


def _set_test_clock(monkeypatch, day):
    fixed_now = datetime.combine(day, datetime.min.time()).replace(hour=10)
    monkeypatch.setattr(db, "NOW_FN", lambda value=fixed_now: value)


def _ensure_normal_test_day(day):
    current = db.get_daily_workday_type(day)
    if current is None:
        db.set_daily_workday_type(day, "NORMAL", "M", "M")
    else:
        assert current["day_type"] == "NORMAL"


def test_planning_daily_report_uses_requester_return_status_for_selected_day(today, monkeypatch):
    day_one = today + timedelta(days=8000)
    day_two = day_one + timedelta(days=1)
    day_three = day_one + timedelta(days=2)

    _set_test_clock(monkeypatch, day_one)
    for work_day in (day_one, day_two, day_three):
        _ensure_normal_test_day(work_day)

    wr = db.create_wr(day_one, "REF", "M", "Planning daily historical requester return",
                      tag_no="PLAN-HIST-RETURN-01", actor="REF")
    wo = db.create_job("WO", day_one, "M", "Planning daily historical requester return",
                       wr_no=wr, actor="PLN", requesting_dept="REF",
                       tag_no="PLAN-HIST-RETURN-01")
    db.set_stock_checked(wo, True, actor="M")

    db.set_job_status(wo, "O", 0, on_date=day_one, actor="M")

    _set_test_clock(monkeypatch, day_two)
    db.set_job_status(wo, "C", 100, remarks="First completion", actor="M")
    db.accept_job(wo, actor="REF", accept=False, note="Requester requires more work")

    _set_test_clock(monkeypatch, day_three)
    db.set_job_status(wo, "C", 100, remarks="Rework completed", actor="M")

    day_two_work = next(item for item in db.planning_daily_report(day_two)
                        if item["kind"] == "WR" and item["key"] == wr)
    returned_wo = next(item for item in day_two_work["children"] if item["doc_no"] == wo)
    assert (returned_wo["status"], returned_wo["progress"], returned_wo["end_date"]) == (
        "O", 90, None
    )
    assert returned_wo["closed_today"] is False

    day_three_work = next(item for item in db.planning_daily_report(day_three)
                          if item["kind"] == "WR" and item["key"] == wr)
    completed_wo = next(item for item in day_three_work["children"] if item["doc_no"] == wo)
    assert (completed_wo["status"], completed_wo["progress"], completed_wo["end_date"]) == (
        "C", 100, day_three.isoformat()
    )
    assert completed_wo["closed_today"] is True


def test_completed_work_order_stays_visible_until_requester_acceptance(today, monkeypatch):
    day_one = today + timedelta(days=8200)
    day_two = day_one + timedelta(days=1)
    day_three = day_one + timedelta(days=2)

    for work_day in (day_one, day_two, day_three):
        _ensure_normal_test_day(work_day)

    _set_test_clock(monkeypatch, day_one)
    wr = db.create_wr(
        day_one, "REF", "M", "Completed WO awaiting requester acceptance",
        tag_no="PLAN-AWAIT-ACCEPT-01", actor="REF",
    )
    wo = db.create_job(
        "WO", day_one, "M", "Completed WO awaiting requester acceptance",
        wr_no=wr, actor="PLN", requesting_dept="REF",
        tag_no="PLAN-AWAIT-ACCEPT-01",
    )
    db.set_stock_checked(wo, True, actor="M")
    db.set_job_status(wo, "O", 0, on_date=day_one, actor="M")

    _set_test_clock(monkeypatch, day_two)
    db.set_job_status(wo, "C", 100, remarks="Execution completed", actor="M")

    _set_test_clock(monkeypatch, day_three)
    work = next(
        item for item in db.planning_daily_report(day_three)
        if item["kind"] == "WR" and item["key"] == wr
    )
    completed_wo = next(
        item for item in work["children"] if item["doc_no"] == wo
    )

    assert completed_wo["status"] == "C"
    assert completed_wo["status_label"] == "Awaiting Acceptance"
    assert completed_wo["closed"] is False

    # The shared hierarchy data feeding Work Groups and parent WR rows must
    # use the same state and must not mark the WR/group complete yet.
    shared_children = db._wr_docs().get(wr, [])
    shared_wo = next(item for item in shared_children if item["doc_no"] == wo)
    parent = db.query("SELECT * FROM work_requests WHERE doc_no=?", (wr,))[0]
    hierarchy_parent = db._wr_entry(parent, shared_children)
    assert shared_wo["status_label"] == "Awaiting Acceptance"
    assert shared_wo["closed"] is False
    assert hierarchy_parent["status"] == "O"


def test_planning_daily_report_uses_work_request_state_for_selected_day(today, monkeypatch):
    day_one = today + timedelta(days=8100)
    day_two = day_one + timedelta(days=1)
    day_three = day_one + timedelta(days=2)

    _set_test_clock(monkeypatch, day_one)
    for work_day in (day_one, day_two, day_three):
        _ensure_normal_test_day(work_day)

    wr = db.create_wr(day_one, "REF", "M", "Planning daily request-state history",
                      tag_no="PLAN-HIST-WR-01", actor="REF")

    _set_test_clock(monkeypatch, day_two)
    db.wr_review(wr, "STUDY", actor="PLN")

    _set_test_clock(monkeypatch, day_three)
    wo = db.create_job("WO", day_three, "M", "Planning daily request-state history",
                       wr_no=wr, actor="PLN", requesting_dept="REF",
                       tag_no="PLAN-HIST-WR-01")

    day_one_work = next(item for item in db.planning_daily_report(day_one)
                        if item["kind"] == "WR" and item["key"] == wr)
    day_two_work = next(item for item in db.planning_daily_report(day_two)
                        if item["kind"] == "WR" and item["key"] == wr)
    day_three_work = next(item for item in db.planning_daily_report(day_three)
                          if item["kind"] == "WR" and item["key"] == wr)

    assert day_one_work["wr_status"] == "NEW"
    assert day_two_work["wr_status"] == "STUDY"
    assert day_three_work["wr_status"] == "CONVERTED"
    assert any(item["doc_no"] == wo for item in day_three_work["children"])
