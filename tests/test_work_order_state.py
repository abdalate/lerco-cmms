from services.work_order_state import active_pending_since, work_order_state


def test_work_order_state_classifies_initial_stock_check_and_review():
    assert work_order_state({"status": "P", "stock_checked": 0})[1] == "awaiting_stock_check"
    assert work_order_state({"status": "P", "stock_checked": 1})[1] == "needs_status_review"


def test_work_order_pending_reason_takes_precedence_over_stock_check():
    row = {"status": "P", "stock_checked": 0}
    events = [{"event": "JOB_PENDING", "ts": "2026-12-01 08:00"}]
    assert work_order_state(row, active_pending_since(events))[1] == "suspended"


def test_work_order_pending_period_ends_when_execution_restarts():
    events = [
        {"event": "JOB_PENDING", "ts": "2026-12-01 08:00"},
        {"event": "JOB_STARTED", "ts": "2026-12-03 08:00"},
    ]
    assert active_pending_since(events) is None
    assert work_order_state({"status": "P", "stock_checked": 1}, active_pending_since(events))[1] == "needs_status_review"


def test_work_order_completed_acceptance_and_closed_states():
    assert work_order_state({"status": "C"})[1] == "awaiting_acceptance"
    assert work_order_state({"status": "C", "accepted_date": "2026-12-04"}) == (None, None)
    assert work_order_state({"status": "C", "close_reason": "review"})[1] == "needs_planning_review"
