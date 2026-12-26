"""Focused tests for Planning home status-filter behavior."""

from ui.planning import _filter_status_rows, _next_metric_filter
from ui.pages.work_request_review import (
    _request_review_bucket,
    _request_review_status,
)


def test_inspection_based_request_leaves_pending_review_when_inspection_is_issued():
    assert _request_review_bucket("NEW", 3) == "Converted — Follow-up"


def test_completed_inspection_waiting_for_requester_is_shown_as_follow_up():
    assert _request_review_bucket("NEW", 5) == "Converted — Follow-up"


def test_requester_closed_work_request_uses_closed_filter():
    assert _request_review_bucket("CLOSED", 6) == "Closed"


def test_completed_and_accepted_child_documents_use_closed_filter():
    assert _request_review_bucket("CONVERTED", 6) == "Closed"


def test_unprocessed_request_remains_in_pending_review():
    assert _request_review_bucket("NEW", 1) == "Pending Review"


def test_inspection_report_sent_displays_completed_awaiting_requester_closure():
    assert _request_review_status(
        "NEW", 5, "Completed — Awaiting Requester Closure"
    ) == "Completed — Awaiting Requester Closure"


def test_inspection_report_completed_but_not_dispatched_remains_in_progress():
    assert _request_review_status(
        "NEW", 4, "Inspection report completed — awaiting Planning dispatch"
    ) == "In Progress"


def test_requester_closed_work_request_displays_closed():
    assert _request_review_status("CLOSED", 6) == "Closed"


def test_clicking_another_metric_selects_that_filter():
    assert _next_metric_filter("open_total", "in_progress", "open_total") == "in_progress"


def test_clicking_the_selected_metric_restores_default_filter():
    assert _next_metric_filter("in_progress", "in_progress", "open_total") == "open_total"


def test_obsolete_filter_can_be_replaced_by_default():
    assert _next_metric_filter("obsolete", "new", "open_total") == "new"


def test_status_filter_returns_only_matching_rows():
    rows = [
        {"reference": "WR-001", "status_key": "new"},
        {"reference": "WR-002", "status_key": "in_progress"},
        {"reference": "WR-003", "status_key": "in_progress"},
        {"reference": "WR-004", "status_key": "accepted"},
    ]
    predicates = {
        "new": lambda row: row["status_key"] == "new",
        "in_progress": lambda row: row["status_key"] == "in_progress",
        "open_total": lambda row: row["status_key"] not in ("accepted", "rejected"),
    }

    active_rows = _filter_status_rows(rows, "in_progress", predicates)
    open_rows = _filter_status_rows(rows, "open_total", predicates)

    assert [row["reference"] for row in active_rows] == ["WR-002", "WR-003"]
    assert len(active_rows) == 2
    assert len(open_rows) == 3



def test_completed_work_order_waiting_for_requester_acceptance_remains_follow_up():
    from services.planning import _work_order_followup_state

    label, key = _work_order_followup_state({
        "status": "C",
        "accepted_date": None,
        "auto_closed_at": None,
    })
    assert label == "Awaiting Acceptance"
    assert key == "awaiting_acceptance"


def test_accepted_or_administratively_closed_work_order_leaves_follow_up():
    from services.planning import _work_order_followup_state

    assert _work_order_followup_state({
        "status": "C", "accepted_date": "2026-12-15",
    }) == ("Complete", "closed")
    assert _work_order_followup_state({
        "status": "C", "auto_closed_at": "2026-12-15 10:00",
    }) == ("Complete", "closed")


def test_open_work_order_statuses_follow_material_availability_and_pending_state():
    from services.planning import _work_order_followup_state

    assert _work_order_followup_state({
        "status": "P", "stock_checked": False,
    }) == ("New", "awaiting_readiness")
    assert _work_order_followup_state({
        "status": "P", "stock_checked": False,
    }, pending_event={"event": "JOB_PENDING"}) == ("Pending", "readiness_blocked")
    assert _work_order_followup_state({
        "status": "P", "stock_checked": True, "start_date": "2026-11-30",
    }) == ("In Progress", "in_progress")
    assert _work_order_followup_state({
        "status": "P", "stock_checked": True, "start_date": "2026-11-30",
    }, pending_since="2026-12-01 08:00") == ("Suspended", "suspended")
    assert _work_order_followup_state({
        "status": "O",
    }) == ("In Progress", "in_progress")


def test_parse_event_time_accepts_sqlite_second_precision_timestamps():
    from services.planning import _parse_event_time

    parsed = _parse_event_time("2026-12-18 09:30:45")
    assert parsed is not None
    assert parsed.strftime("%Y-%m-%d %H:%M:%S") == "2026-12-18 09:30:45"


def test_age_days_uses_calendar_dates_and_never_returns_negative_values():
    from datetime import date
    from services.planning import _age_days

    assert _age_days("2026-12-10", date(2026, 12, 15)) == 5
    assert _age_days("2026-12-16", date(2026, 12, 15)) == 0
    assert _age_days(None, date(2026, 12, 15)) is None


def test_work_order_closed_with_legacy_planning_reason_awaits_requester_acceptance():
    from services.planning import _work_order_followup_state

    # Legacy planning close reasons do not create a separate WO state.
    assert _work_order_followup_state({
        "status": "C",
        "close_reason": "PLANNING",
    }) == ("Awaiting Acceptance", "awaiting_acceptance")

def test_requester_return_follow_up_clears_after_labor_is_recorded():
    from services.planning import _latest_unresolved_return

    events = [
        {"event": "JOB_RETURNED", "ts": "2026-12-18 08:00", "id": 10},
        {"event": "LABOR_RECORDED", "ts": "2026-12-19 09:00", "id": 11},
    ]
    assert _latest_unresolved_return(
        events,
        "JOB_RETURNED",
        {"JOB_COMPLETED", "JOB_STATUS", "JOB_PROGRESS", "JOB_STARTED",
         "JOB_REOPENED", "LABOR_RECORDED", "LABOR_UPDATED"},
    ) is None


def test_requester_return_follow_up_remains_until_execution_resumes():
    from services.planning import _latest_unresolved_return

    returned = {"event": "JOB_RETURNED", "ts": "2026-12-18 08:00", "id": 10}
    events = [returned]
    assert _latest_unresolved_return(
        events,
        "JOB_RETURNED",
        {"JOB_COMPLETED", "JOB_STATUS", "JOB_PROGRESS", "JOB_STARTED",
         "JOB_REOPENED", "LABOR_RECORDED", "LABOR_UPDATED"},
    ) == returned



def test_production_home_does_not_show_prestart_readiness_pending_as_suspended():
    from datetime import date, datetime
    from ui.pages.production_home import _display_doc_status

    row = {"status": "P", "start_date": None, "stock_checked": 0}
    history = [{
        "event": "JOB_PENDING",
        "field": "Execution readiness: Permits / Safety",
        "note": "Permit not available",
        "ts": "2026-12-20 08:00:00",
    }]

    assert _display_doc_status(
        "WO", row, history, date(2026, 12, 20),
        threshold_days=14, as_of=datetime(2026, 12, 20, 12, 0),
    ) == ("Not Started", None)


def test_production_home_distinguishes_suspended_and_long_suspended_work_orders():
    from datetime import date, datetime
    from ui.pages.production_home import _display_doc_status

    row = {"status": "P", "start_date": "2026-11-30"}
    history = [{
        "event": "JOB_PENDING", "note": "Waiting for external support",
        "ts": "2026-12-01 08:00:00",
    }]

    assert _display_doc_status(
        "WO", row, history, date(2026, 12, 10),
        threshold_days=14, as_of=datetime(2026, 12, 10, 8, 0),
    ) == ("Suspended", "2026-12-01 08:00:00")
    assert _display_doc_status(
        "WO", row, history, date(2026, 12, 15),
        threshold_days=14, as_of=datetime(2026, 12, 15, 8, 0),
    ) == ("Long Suspended", "2026-12-01 08:00:00")


def test_production_dashboard_hides_internal_readiness_categories_from_requester():
    from ui.pages.production_dashboard import _production_work_order_label

    assert _production_work_order_label("awaiting_readiness", "New") == "Not Started"
    assert _production_work_order_label("readiness_blocked", "Pending") == "Not Started"
    assert _production_work_order_label("suspended", "Long Suspended") == "Long Suspended"


def test_returned_work_request_is_visible_as_correction_required_for_requester():
    from datetime import date
    from ui.pages.production_home import _work_request_home_status

    assert _work_request_home_status(
        "RETURNED", False, None, date(2026, 12, 22)
    ) == "Returned for Correction"


def test_returned_work_request_has_a_distinct_planning_follow_up_state():
    from services.planning import _work_request_return_state

    assert _work_request_return_state({
        "status": "RETURNED", "reject_reason": "Missing equipment details"
    }) == (
        "returned", "Returned for Correction",
        "Await requester correction and resubmission",
        "Missing equipment details",
    )


def test_cancelled_work_request_attention_is_visible_on_cancellation_day():
    from datetime import date
    from ui.pages.production_home import _work_request_cancel_attention

    result = _work_request_cancel_attention(
        {
            "ts": "2026-12-22 11:35:00",
            "note": "Requester no longer requires the work",
        },
        date(2026, 12, 22),
    )

    assert result == {
        "status": "Cancelled by Requester",
        "cancelled_at": "2026-12-22 11:35:00",
        "reason": "Requester no longer requires the work",
        "age_days": 0,
    }


def test_cancelled_work_request_attention_expires_after_cancellation_day():
    from datetime import date
    from ui.pages.production_home import _work_request_cancel_attention

    assert _work_request_cancel_attention(
        {"ts": "2026-12-22 11:35:00", "note": "No longer required"},
        date(2026, 12, 23),
    ) is None


def test_cancelled_work_request_without_cancellation_event_is_not_added_to_attention():
    from datetime import date
    from ui.pages.production_home import _work_request_cancel_attention

    assert _work_request_cancel_attention(None, date(2026, 12, 22)) is None


def test_cancelled_work_request_is_not_left_in_requester_follow_up():
    from datetime import date
    from ui.pages.production_home import _work_request_home_status

    assert _work_request_home_status(
        "CANCELLED", False, None, date(2026, 12, 22)
    ) is None

def test_planning_cancelled_work_request_attention_is_visible_on_cancellation_day():
    from datetime import date
    from services.planning import _work_request_cancel_attention

    result = _work_request_cancel_attention(
        {
            "doc_no": "WR-REF-26-901",
            "ts": "2026-12-22 11:35:00",
            "note": "No longer required",
        },
        date(2026, 12, 22),
    )

    assert result == {
        "reference": "WR-REF-26-901",
        "type": "Work Request",
        "reason": "Cancelled by Requester",
        "duration_days": 0,
        "priority": "—",
        "notes": "No longer required",
        "date": "2026-12-22 11:35:00",
        "kind": "WR",
    }


def test_planning_cancelled_work_request_attention_expires_next_day():
    from datetime import date
    from services.planning import _work_request_cancel_attention

    assert _work_request_cancel_attention(
        {
            "doc_no": "WR-REF-26-902",
            "ts": "2026-12-22 11:35:00",
            "note": "No longer required",
        },
        date(2026, 12, 23),
    ) is None


def test_planning_cancelled_work_request_without_event_is_not_added_to_attention():
    from datetime import date
    from services.planning import _work_request_cancel_attention

    assert _work_request_cancel_attention(None, date(2026, 12, 22)) is None



def test_external_work_summary_distinguishes_awaiting_acceptance_from_completed():
    from ui.pages.other_work_request import _external_work_status

    request = {"status": "CONVERTED"}
    jobs = [{
        "doc_type": "WO", "status": "C", "status_label": "Awaiting Acceptance",
        "accepted_date": None, "auto_closed_at": None,
    }]

    assert _external_work_status(request, jobs, [], []) == "Awaiting Acceptance"


def test_external_work_summary_preserves_long_suspended_state():
    from ui.pages.other_work_request import _external_work_status

    request = {"status": "CONVERTED"}
    jobs = [{
        "doc_type": "WO", "status": "P", "status_label": "Long Suspended",
    }]

    assert _external_work_status(request, jobs, [], []) == "Long Suspended"


def test_planning_home_loads_same_day_cancellation_events_directly():
    from datetime import date
    from ui.planning import _today_cancelled_work_requests

    class FakeDB:
        def __init__(self):
            self.calls = []

        def query(self, sql, params=()):
            self.calls.append((sql, params))
            return [{
                "doc_no": "WR-REF-26-003",
                "ts": "2026-12-22 14:28",
                "event": "WR_CANCELLED",
                "note": "الغاء الطلب لعدم توفر زيت بديل",
            }]

    db = FakeDB()
    rows = _today_cancelled_work_requests(db, date(2026, 12, 22))

    assert len(rows) == 1
    assert rows[0]["reference"] == "WR-REF-26-003"
    assert rows[0]["status_display"] == "Cancelled by Requester"
    assert rows[0]["notes"] == "الغاء الطلب لعدم توفر زيت بديل"
    assert db.calls[0][1] == ("2026-12-22",)


def test_planning_home_does_not_load_cancellations_from_previous_days():
    from datetime import date
    from ui.planning import _today_cancelled_work_requests

    class FakeDB:
        def query(self, sql, params=()):
            return []

    assert _today_cancelled_work_requests(
        FakeDB(), date(2026, 12, 23)
    ) == []



def test_new_work_order_readiness_attention_has_a_compact_status_label():
    from ui.planning import _planning_document_status_display

    assert _planning_document_status_display({
        "type": "Work Order",
        "reason": "New Work Order",
    }) == "New"
    assert _planning_document_status_display({
        "type": "Work Order",
        "status": "New",
    }) == "New"


def test_planning_home_prioritizes_execution_readiness_follow_up():
    from ui.planning import (
        _planning_home_attention_sort_key,
        _planning_home_document_sort_key,
    )

    attention_rows = [
        {"status_display": "Suspended", "duration_days": 12, "priority": "Normal",
         "reference": "WO-M-26-002"},
        {"status_display": "New", "duration_days": 0,
         "priority": "Normal", "reference": "WO-M-26-010"},
        {"status_display": "Awaiting Acceptance", "duration_days": 1,
         "priority": "Normal", "reference": "WO-M-26-004"},
    ]
    assert sorted(attention_rows, key=_planning_home_attention_sort_key)[0]["status_display"] == "Awaiting Acceptance"
    assert sorted(attention_rows, key=_planning_home_attention_sort_key)[1]["status_display"] == "New"

    document_rows = [
        {"status_display": "Suspended", "age_days": 12, "priority": "Normal",
         "reference": "WO-M-26-002"},
        {"status_display": "New", "age_days": 0,
         "priority": "Normal", "reference": "WO-M-26-010"},
        {"status_display": "In Progress", "age_days": 3, "priority": "Normal",
         "reference": "WO-M-26-005"},
    ]
    assert sorted(document_rows, key=_planning_home_document_sort_key)[0]["status_display"] == "New"


def test_pre_start_readiness_block_is_pending_and_not_suspended_on_planning_home():
    from ui.planning import _planning_document_status_display

    assert _planning_document_status_display({
        "type": "Work Order", "status": "Pending",
    }) == "Pending"
    assert _planning_document_status_display({
        "type": "Work Order", "status": "Suspended",
    }) == "Suspended"


def test_long_suspended_is_not_shortened_to_suspended_on_planning_home():
    from ui.planning import _planning_document_status_display

    assert _planning_document_status_display({
        "type": "Work Order", "status": "Long Suspended",
    }) == "Long Suspended"


def test_inspection_awaiting_planning_documents_is_not_mapped_to_requester_acceptance():
    from ui.planning import _planning_document_status_display

    assert _planning_document_status_display({
        "type": "Inspection",
        "status": "Awaiting Planning documents",
    }) == "Planning Action Required"


def test_planning_attention_shortens_legacy_inspection_assistance_reason():
    from ui.planning import _planning_document_status_display

    assert _planning_document_status_display({
        "type": "Inspection",
        "reason": "Assistance Requested — Planning Action Required",
    }) == "Planning Action Required"


def test_completed_work_document_waiting_for_requester_keeps_acceptance_status():
    from ui.planning import _planning_document_status_display

    assert _planning_document_status_display({
        "type": "Work Order",
        "status": "Completed — Awaiting Requester Acceptance",
    }) == "Awaiting Acceptance"
