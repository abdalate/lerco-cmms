"""Shared work-order state classification used by all operational and reporting views."""

import re


def display_work_order_note(note, status=None):
    """Format current WO notes and hide stale automatic holds after resumption."""
    value = str(note or "").strip()
    if str(status or "").upper() == "O" and (
        value == "No work hours recorded"
        or re.match(
            r"^Automatically moved to Pending:\s*no work hours were recorded "
            r"on normal workday \d{4}-\d{2}-\d{2}\.?$", value, re.IGNORECASE
        )
    ):
        return ""
    match = re.match(
        r"^Automatically moved to Pending:\s*no work hours were recorded "
        r"on normal workday (\d{4}-\d{2}-\d{2})\.?$", value, re.IGNORECASE
    )
    if match:
        return "No work hours recorded"
    return value


def display_work_order_event_note(note):
    """Keep the workday date in Timeline while using a concise event description."""
    value = str(note or "").strip()
    match = re.match(
        r"^Automatically moved to Pending:\s*no work hours were recorded "
        r"on normal workday (\d{4}-\d{2}-\d{2})\.?$", value, re.IGNORECASE
    )
    if match:
        return f"Automatically moved to Pending — no work hours recorded on {match.group(1)}."
    return value


def work_order_state(row, pending_since=None, pending_event=None):
    """Return the canonical short label and workflow key for a Work Order."""
    if row.get("status") == "C":
        if row.get("close_reason"):
            return "Needs Planning Review", "needs_planning_review"
        if not row.get("accepted_date") and not row.get("auto_closed_at"):
            return "Awaiting Acceptance", "awaiting_acceptance"
        return "Closed", "closed"
    if row.get("status") == "O":
        return "In Progress", "in_progress"
    # Before execution starts, an explicit readiness obstacle is Pending;
    # otherwise the issued Work Order remains New.
    if not row.get("start_date"):
        if pending_event or pending_since:
            return "Pending", "readiness_blocked"
        return "New", "awaiting_readiness"
    # A started Work Order is Suspended only while its event history contains
    # a current, unresolved suspension period. A start_date alone is not enough.
    if pending_since or pending_event:
        return "Suspended", "suspended"
    # Legacy rows may have status=P and start_date without a matching active
    # suspension event. Do not invent a suspension: show the execution as active.
    return "In Progress", "in_progress"


def active_pending_event(events):
    """Return the latest reason for the current Pending state, or None after resume."""
    active = None
    for event in events or []:
        name = event.get("event")
        if name in ("JOB_PENDING", "WO_MATERIALS_UNAVAILABLE"):
            active = event
        elif name in ("JOB_STARTED", "JOB_REOPENED") or (
            name == "JOB_STATUS" and event.get("new_value") == "O"
        ):
            active = None
    return active


def active_pending_since(events):
    """Return the start of the current pending period from ordered document events."""
    pending_since = None
    for event in events or []:
        name = event.get("event")
        if name in ("JOB_PENDING", "WO_MATERIALS_UNAVAILABLE"):
            if pending_since is None:
                pending_since = event.get("ts")
        elif name in ("JOB_STARTED", "JOB_REOPENED") or (
            name == "JOB_STATUS" and event.get("new_value") == "O"
        ):
            pending_since = None
    return pending_since
