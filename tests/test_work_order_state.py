from services.work_order_state import active_pending_since, work_order_state
from services.work_order_suspensions import suspension_periods
from services.planning import _continuous_pending_starts


def test_new_work_order_waits_for_execution_readiness_confirmation():
    assert work_order_state({"status": "P", "stock_checked": 0}) == ("New", "awaiting_readiness")


def test_pre_start_readiness_decision_is_pending_not_new():
    row = {"status": "P", "stock_checked": 0, "start_date": None}
    event = {
        "event": "JOB_PENDING",
        "field": "Execution readiness: Tools / Equipment",
        "note": "Crane is not available",
        "ts": "2026-12-01 08:00",
    }
    assert work_order_state(row, pending_event=event) == ("Pending", "readiness_blocked")
    assert work_order_state(
        row, pending_since="2026-12-01 08:00"
    ) == ("Pending", "readiness_blocked")


def test_pre_start_readiness_hold_is_not_a_suspension():
    row = {"status": "P", "stock_checked": 0, "start_date": None}
    events = [{
        "event": "JOB_PENDING",
        "field": "Execution readiness: Materials / Spare Parts",
        "note": "Required gasket is not available",
        "ts": "2026-12-01 08:00",
    }]
    assert work_order_state(row, active_pending_since(events), events[0]) == ("Pending", "readiness_blocked")


def test_post_start_pending_is_a_suspended_work_order():
    row = {"status": "P", "stock_checked": 1, "start_date": "2026-11-30"}
    events = [{
        "event": "JOB_PENDING",
        "field": "Material availability",
        "note": "Required gasket is not available",
        "ts": "2026-12-01 08:00",
    }]
    assert work_order_state(row, active_pending_since(events))[1] == "suspended"


def test_active_pending_event_tracks_latest_reason_and_clears_after_resume():
    events = [
        {"event": "JOB_PENDING", "note": "Initial obstacle", "ts": "2026-12-01 08:00"},
        {"event": "JOB_PENDING", "note": "Updated obstacle", "ts": "2026-12-02 08:00"},
    ]
    from services.work_order_state import active_pending_event
    assert active_pending_event(events)["note"] == "Updated obstacle"
    assert active_pending_event(events + [
        {"event": "JOB_STARTED", "note": "Execution resumed", "ts": "2026-12-03 08:00"}
    ]) is None
    assert active_pending_event(events + [
        {"event": "JOB_STATUS", "new_value": "O", "ts": "2026-12-03 08:00"}
    ]) is None


def test_pending_period_ends_when_materials_are_confirmed_and_work_starts():
    events = [
        {"event": "JOB_PENDING", "ts": "2026-12-01 08:00"},
        {"event": "JOB_STARTED", "ts": "2026-12-03 08:00"},
    ]
    assert active_pending_since(events) is None
    status_events = [
        {"event": "JOB_PENDING", "ts": "2026-12-01 08:00"},
        {"event": "JOB_STATUS", "new_value": "O", "ts": "2026-12-03 08:00"},
    ]
    assert active_pending_since(status_events) is None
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
    assert work_order_state({"status": "C"}) == ("Awaiting Acceptance", "awaiting_acceptance")
    assert work_order_state(
        {"status": "C", "accepted_date": "2026-12-04"}
    ) == ("Complete", "closed")
    assert work_order_state(
        {"status": "C", "auto_closed_at": "2026-12-04"}
    ) == ("Complete", "closed")
    # A legacy/planning note must not override the requester acceptance workflow.
    assert work_order_state(
        {"status": "C", "close_reason": "review"}
    ) == ("Awaiting Acceptance", "awaiting_acceptance")


def test_active_suspension_becomes_long_suspended_at_configured_threshold():
    from datetime import datetime

    row = {"status": "P", "start_date": "2026-11-01"}
    pending_since = "2026-12-01 08:00:00"
    cutoff = datetime(2026, 12, 15, 8, 0)
    assert work_order_state(
        row, pending_since=pending_since, long_suspended_after_days=14, as_of=cutoff
    ) == ("Long Suspended", "suspended")
    assert work_order_state(
        row, pending_since=pending_since, long_suspended_after_days=15, as_of=cutoff
    ) == ("Suspended", "suspended")



class _SuspensionDb:
    def __init__(self, jobs, events, threshold=14, threshold_audit=None):
        self.jobs = jobs
        self.events = events
        self.threshold = threshold
        self.threshold_audit = threshold_audit or []

    def query(self, sql, params=()):
        if "SELECT * FROM jobs" in sql:
            return self.jobs
        if "FROM events" in sql:
            allowed = set(params)
            return [event for event in self.events if event["doc_no"] in allowed]
        if "FROM admin_audit_log" in sql:
            return self.threshold_audit
        raise AssertionError(f"Unexpected query: {sql}")

    def get_setting(self, key):
        assert key == "suspension_alert_days"
        return str(self.threshold)


def test_long_suspension_report_keeps_awaiting_acceptance_at_historical_cutoff():
    from datetime import date, timedelta

    end = date.today() - timedelta(days=1)
    started = end - timedelta(days=20)
    completed = started + timedelta(days=9)
    accepted_later = end + timedelta(days=2)
    events = [
        {"doc_no": "WO-5", "ts": f"{started} 08:00:00", "event": "JOB_STARTED",
         "note": "Execution started", "id": 1},
        {"doc_no": "WO-5", "ts": f"{started + timedelta(days=2)} 08:00:00",
         "event": "JOB_PENDING", "note": "Waiting for external support", "id": 2},
        {"doc_no": "WO-5", "ts": f"{completed} 08:00:00", "event": "JOB_STATUS",
         "new_value": "C", "id": 3},
        {"doc_no": "WO-5", "ts": f"{accepted_later} 08:00:00", "event": "JOB_ACCEPTED",
         "id": 4},
    ]
    fake = _SuspensionDb([{
        "doc_no": "WO-5", "doc_type": "WO", "doc_date": started.isoformat(),
        "exec_dept": "M", "wr_no": "WR-5", "description": "Historical acceptance",
        "status": "C", "accepted_date": accepted_later.isoformat(),
    }], events, threshold=5)

    rows = suspension_periods(fake, started, end)
    assert len(rows) == 1
    assert rows[0]["status_label"] == "Awaiting Acceptance"


def test_planning_suspension_clock_starts_only_after_execution_and_resets_on_resume():
    from datetime import date, timedelta

    today = date.today()
    day1 = today - timedelta(days=12)
    day2 = today - timedelta(days=8)
    day3 = today - timedelta(days=4)
    events = [
        {"doc_no": "WO-3", "ts": f"{day1} 08:00:00", "event": "JOB_PENDING"},
        {"doc_no": "WO-3", "ts": f"{day1} 09:00:00", "event": "JOB_STARTED"},
        {"doc_no": "WO-3", "ts": f"{day2} 08:00:00", "event": "JOB_PENDING"},
        {"doc_no": "WO-3", "ts": f"{day2} 10:00:00", "event": "JOB_STARTED"},
        {"doc_no": "WO-3", "ts": f"{day3} 08:00:00", "event": "JOB_PENDING"},
    ]
    fake = _SuspensionDb([], events)
    job = {
        "doc_no": "WO-3", "doc_type": "WO", "status": "P",
        "start_date": day1.isoformat(),
    }
    assert _continuous_pending_starts(fake, [job]) == {
        "WO-3": f"{day3} 08:00:00"
    }


def test_legacy_pre_start_pending_event_is_not_a_suspension_after_start_date():
    from datetime import datetime

    row = {"status": "P", "start_date": "2026-12-05"}
    old_event = {"event": "JOB_PENDING", "ts": "2026-12-01 08:00:00"}

    assert work_order_state(
        row, pending_since=old_event["ts"], pending_event=old_event,
        long_suspended_after_days=1,
        as_of=datetime(2026, 12, 10, 8, 0),
    ) == ("In Progress", "in_progress")

    later_event = {
        "event": "JOB_PENDING", "ts": "2026-12-06 08:00:00",
        "note": "Work stopped after execution began",
    }
    assert work_order_state(
        row, pending_since=old_event["ts"], pending_event=later_event,
        long_suspended_after_days=14,
        as_of=datetime(2026, 12, 10, 8, 0),
    ) == ("Suspended", "suspended")


def test_planning_does_not_count_pre_start_pending_even_if_old_reason_event_exists():
    from datetime import date, timedelta

    day = date.today() - timedelta(days=30)
    fake = _SuspensionDb([], [{
        "doc_no": "WO-4", "ts": f"{day} 08:00:00", "event": "JOB_PENDING",
    }])
    job = {"doc_no": "WO-4", "doc_type": "WO", "status": "P", "start_date": None}
    assert _continuous_pending_starts(fake, [job]) == {}


def test_legacy_pre_start_pending_does_not_start_suspension_clock():
    from datetime import date

    start = date(2026, 12, 5)
    events = [
        {"doc_no": "WO-LEGACY", "ts": "2026-12-01 08:00:00", "event": "JOB_PENDING"},
        {"doc_no": "WO-LEGACY", "ts": "2026-12-06 08:00:00", "event": "JOB_PENDING"},
    ]
    fake = _SuspensionDb([], events)
    job = {
        "doc_no": "WO-LEGACY", "doc_type": "WO", "status": "P",
        "start_date": start.isoformat(),
    }

    assert _continuous_pending_starts(fake, [job]) == {
        "WO-LEGACY": "2026-12-06 08:00:00"
    }


def test_pre_start_readiness_pending_is_not_a_suspension():
    from datetime import date, timedelta

    today = date.today()
    start = today - timedelta(days=30)
    events = [
        {"doc_no": "WO-1", "ts": f"{start} 08:00:00", "event": "JOB_PENDING",
         "note": "No permit", "actor": "M", "field": "Execution readiness: Permits / Safety", "id": 1},
    ]
    fake = _SuspensionDb([{
        "doc_no": "WO-1", "doc_type": "WO", "doc_date": start.isoformat(),
        "exec_dept": "M", "wr_no": "WR-1", "description": "Test", "status": "P",
    }], events, threshold=1)
    assert suspension_periods(fake, start, today) == []


def test_suspension_periods_replay_history_as_of_month_end_and_keep_repeats():
    from datetime import date, timedelta

    end = date.today() - timedelta(days=1)
    start = end - timedelta(days=30)
    events = [
        {"doc_no": "WO-2", "ts": f"{start} 08:00:00", "event": "JOB_STARTED",
         "note": "Execution started", "actor": "M", "id": 1},
        {"doc_no": "WO-2", "ts": f"{start + timedelta(days=2)} 08:00:00", "event": "JOB_PENDING",
         "note": "First interruption", "actor": "M", "id": 2},
        {"doc_no": "WO-2", "ts": f"{start + timedelta(days=4)} 08:00:00", "event": "JOB_STARTED",
         "note": "Resumed", "actor": "M", "id": 3},
        {"doc_no": "WO-2", "ts": f"{start + timedelta(days=10)} 08:00:00", "event": "JOB_PENDING",
         "note": "Second interruption", "actor": "M", "id": 4},
        {"doc_no": "WO-2", "ts": f"{end + timedelta(days=2)} 08:00:00", "event": "JOB_STARTED",
         "note": "Resumed after report period", "actor": "M", "id": 5},
    ]
    fake = _SuspensionDb([{
        "doc_no": "WO-2", "doc_type": "WO", "doc_date": start.isoformat(),
        "exec_dept": "M", "wr_no": "WR-2", "description": "Historical test", "status": "O",
    }], events, threshold=5)
    rows = suspension_periods(fake, start, end)
    assert len(rows) == 1
    assert rows[0]["suspension_start"] == f"{start + timedelta(days=10)} 08:00"
    assert rows[0]["duration_days"] >= 19
    assert rows[0]["suspension_count"] == 2
    # The later resume is outside the report range; historical state remains Pending.
    assert rows[0]["status"] == "P"
    assert rows[0]["status_label"] == "Long Suspended"
    assert rows[0]["reason"] == "Second interruption"
    assert rows[0]["suspension_end"] is None


def test_historical_suspension_uses_threshold_effective_at_report_cutoff():
    from datetime import date, timedelta

    end = date.today() - timedelta(days=2)
    start = end - timedelta(days=10)
    events = [
        {"doc_no": "WO-HIST", "ts": f"{start} 08:00:00", "event": "JOB_STARTED", "id": 1},
        {"doc_no": "WO-HIST", "ts": f"{start + timedelta(days=1)} 08:00:00",
         "event": "JOB_PENDING", "note": "Awaiting permit", "id": 2},
    ]
    audit = [{
        "created_at": f"{end + timedelta(days=1)} 09:00:00",
        "old_value": "14", "new_value": "5",
    }]
    fake = _SuspensionDb([{
        "doc_no": "WO-HIST", "doc_type": "WO", "doc_date": start.isoformat(),
        "exec_dept": "M", "wr_no": "WR-HIST", "description": "Historical threshold",
        "status": "P",
    }], events, threshold=5, threshold_audit=audit)

    assert suspension_periods(fake, start, end) == []


def test_historical_suspension_uses_new_threshold_after_admin_change():
    from datetime import date, timedelta

    end = date.today() - timedelta(days=2)
    start = end - timedelta(days=10)
    events = [
        {"doc_no": "WO-HIST-2", "ts": f"{start} 08:00:00", "event": "JOB_STARTED", "id": 1},
        {"doc_no": "WO-HIST-2", "ts": f"{start + timedelta(days=1)} 08:00:00",
         "event": "JOB_PENDING", "note": "Awaiting permit", "id": 2},
    ]
    audit = [{
        "created_at": f"{start + timedelta(days=2)} 09:00:00",
        "old_value": "14", "new_value": "5",
    }]
    fake = _SuspensionDb([{
        "doc_no": "WO-HIST-2", "doc_type": "WO", "doc_date": start.isoformat(),
        "exec_dept": "M", "wr_no": "WR-HIST-2", "description": "Historical threshold",
        "status": "P",
    }], events, threshold=14, threshold_audit=audit)

    rows = suspension_periods(fake, start, end)
    assert len(rows) == 1
    assert rows[0]["long_suspended"] is True
