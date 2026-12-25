from services.work_order_state import active_pending_since, work_order_state


def test_new_work_order_waits_for_material_availability_confirmation():
    assert work_order_state({"status": "P", "stock_checked": 0})[1] == "awaiting_readiness"


def test_pre_start_readiness_hold_is_not_a_suspension():
    row = {"status": "P", "stock_checked": 0, "start_date": None}
    events = [{
        "event": "JOB_PENDING",
        "field": "Material availability",
        "note": "Required gasket is not available",
        "ts": "2026-12-01 08:00",
    }]
    assert work_order_state(row, active_pending_since(events))[1] == "awaiting_readiness"


def test_post_start_pending_is_a_suspended_work_order():
    row = {"status": "P", "stock_checked": 1, "start_date": "2026-11-30"}
    events = [{
        "event": "JOB_PENDING",
        "field": "Material availability",
        "note": "Required gasket is not available",
        "ts": "2026-12-01 08:00",
    }]
    assert work_order_state(row, active_pending_since(events))[1] == "suspended"


def test_pending_period_ends_when_materials_are_confirmed_and_work_starts():
    events = [
        {"event": "JOB_PENDING", "ts": "2026-12-01 08:00"},
        {"event": "JOB_STARTED", "ts": "2026-12-03 08:00"},
    ]
    assert active_pending_since(events) is None
    assert work_order_state({"status": "O", "stock_checked": 1})[1] == "in_progress"


def test_automatic_pending_and_material_pending_share_pending_state():
    automatic_events = [
        {"event": "JOB_PENDING", "field": "Status", "ts": "2026-12-01 08:00"}
    ]
    material_events = [
        {"event": "JOB_PENDING", "field": "Material availability", "ts": "2026-12-01 08:00"}
    ]
    row = {"status": "P", "stock_checked": 1, "start_date": "2026-11-30"}
    assert work_order_state(row, active_pending_since(automatic_events))[1] == "suspended"
    assert work_order_state(row, active_pending_since(material_events))[1] == "suspended"


def test_work_order_completed_acceptance_and_closed_states():
    assert work_order_state({"status": "C"})[1] == "awaiting_acceptance"
    assert work_order_state({"status": "C", "accepted_date": "2026-12-04"}) == (None, None)
    assert work_order_state({"status": "C", "close_reason": "review"})[1] == "needs_planning_review"
