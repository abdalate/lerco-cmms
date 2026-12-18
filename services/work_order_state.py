"""Shared work-order state classification used by department and Planning Home views."""


def work_order_state(row, pending_since=None):
    """Return (display label, state key) for the current work-order state."""
    if row.get("status") == "C":
        if row.get("close_reason"):
            return "Closed — Needs Planning Review", "needs_planning_review"
        if not row.get("accepted_date") and not row.get("auto_closed_at"):
            return "Completed — Awaiting Requester Acceptance", "awaiting_acceptance"
        return None, None
    if row.get("status") == "O":
        return "In Progress", "in_progress"
    if pending_since:
        return "Suspended", "suspended"
    if not row.get("stock_checked"):
        return "Awaiting Initial Stock Check", "awaiting_stock_check"
    return "Needs Status Review", "needs_status_review"


def active_pending_since(events):
    """Return the start of the current pending period from ordered document events."""
    pending_since = None
    for event in events or []:
        name = event.get("event")
        if name == "JOB_PENDING":
            if pending_since is None:
                pending_since = event.get("ts")
        elif name in ("JOB_STARTED", "JOB_REOPENED"):
            pending_since = None
    return pending_since
