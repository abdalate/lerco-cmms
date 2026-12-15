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
