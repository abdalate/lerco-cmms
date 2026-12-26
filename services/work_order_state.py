"""Shared work-order state classification used by operational and reporting views."""

import re
from datetime import datetime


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


def _event_datetime(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).strip())
    except (TypeError, ValueError):
        return None


def work_order_state(
    row, pending_since=None, pending_event=None,
    long_suspended_after_days=None, as_of=None,
):
    """Return the canonical short label and workflow key for a Work Order.

    Long Suspended is a display classification of an active post-start
    suspension. The configured threshold and report cutoff are optional so
    historical reports can classify the state as it stood at period end.
    """
    status = str(row.get("status") or "").upper()
    if status == "C":
        if row.get("close_reason"):
            return "Needs Planning Review", "needs_planning_review"
        if row.get("accepted_date") or row.get("auto_closed_at"):
            return "Complete", "closed"
        return "Awaiting Acceptance", "awaiting_acceptance"
    if status == "O":
        return "In Progress", "in_progress"

    # Before execution starts, an explicit readiness obstacle is Pending;
    # otherwise the issued Work Order remains New.
    if not row.get("start_date"):
        if pending_event or pending_since:
            return "Pending", "readiness_blocked"
        return "New", "awaiting_readiness"

    # A started Work Order is suspended only while its event history contains
    # a current, unresolved suspension period. A start_date alone is not enough.
    if pending_since or pending_event:
        try:
            threshold = float(long_suspended_after_days)
        except (TypeError, ValueError):
            threshold = None
        since_value = pending_since or (pending_event or {}).get("ts")
        since = _event_datetime(since_value)

        # Legacy rows can contain a readiness Pending event from before a
        # recorded start_date, without a matching JOB_STARTED event. Do not
        # treat that old pre-start hold as an execution suspension. If a later
        # Pending event exists after start_date, use that later event instead.
        start_day = str(row.get("start_date") or "")[:10]
        if start_day and since and since.date().isoformat() < start_day:
            later_pending = _event_datetime((pending_event or {}).get("ts"))
            since = (
                later_pending
                if later_pending and later_pending.date().isoformat() >= start_day
                else None
            )
        if not since:
            return "In Progress", "in_progress"

        label = "Suspended"
        cutoff = as_of or datetime.now()
        if isinstance(cutoff, str):
            cutoff = _event_datetime(cutoff) or datetime.now()
        if threshold is not None and threshold > 0 and since and cutoff:
            elapsed_days = (cutoff - since).total_seconds() / 86400
            if elapsed_days >= threshold:
                label = "Long Suspended"
        return label, "suspended"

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
