"""Historical Work Order execution-suspension periods reconstructed from timeline events."""
from datetime import date, datetime, time


def _as_datetime(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).strip())
    except (TypeError, ValueError):
        return None


def suspension_periods(db, start_date, end_date, dept=None):
    """Return suspension periods overlapping the report range, evaluated at its end.

    A period is counted only after a JOB_STARTED/JOB_REOPENED event. This keeps
    pre-start execution-readiness holds out of Long Suspended reporting.
    """
    start = start_date if isinstance(start_date, date) else date.fromisoformat(str(start_date)[:10])
    end = end_date if isinstance(end_date, date) else date.fromisoformat(str(end_date)[:10])
    range_start = datetime.combine(start, time.min)
    range_end = datetime.combine(end, time.max)
    cutoff = min(range_end, datetime.now())

    params = [end.isoformat()]
    sql = "SELECT * FROM jobs WHERE doc_type='WO' AND doc_date<=? "
    if dept:
        sql += "AND exec_dept=? "
        params.append(dept)
    jobs = db.query(sql + "ORDER BY doc_no", tuple(params))
    if not jobs:
        return []

    numbers = [job["doc_no"] for job in jobs]
    events_by_doc = {}
    # Keep each event query below SQLite's bound-parameter limit.
    for offset in range(0, len(numbers), 400):
        chunk = numbers[offset:offset + 400]
        placeholders = ",".join("?" for _ in chunk)
        events = db.query(
            "SELECT doc_no, ts, event, note, actor, field, old_value, new_value, id "
            "FROM events WHERE doc_no IN (" + placeholders + ") "
            "AND event IN ('JOB_STATUS','JOB_STARTED','JOB_REOPENED','JOB_PENDING',"
            "'WO_MATERIALS_UNAVAILABLE','JOB_COMPLETED','JOB_RETURNED','JOB_ACCEPTED') ORDER BY ts, id",
            tuple(chunk),
        )
        for event in events:
            events_by_doc.setdefault(event["doc_no"], []).append(event)

    # Reconstruct the threshold that was effective at the report cutoff.
    # Audit rows store both old_value and new_value, so a later change must not
    # retroactively alter the classification of an earlier reporting period.
    audit_rows = db.query(
        "SELECT created_at, old_value, new_value FROM admin_audit_log "
        "WHERE action='LONG_SUSPENSION_THRESHOLD_CHANGED' "
        "ORDER BY created_at, id"
    )
    effective_threshold = None
    first_change_after_cutoff = None
    for audit in audit_rows:
        changed_at = _as_datetime(audit.get("created_at"))
        if not changed_at:
            continue
        if changed_at <= cutoff:
            effective_threshold = audit.get("new_value")
        elif first_change_after_cutoff is None:
            first_change_after_cutoff = audit.get("old_value")
    if effective_threshold is None and first_change_after_cutoff is not None:
        effective_threshold = first_change_after_cutoff
    if effective_threshold is None:
        effective_threshold = db.get_setting("suspension_alert_days") or 14
    try:
        threshold = max(1.0, float(effective_threshold))
    except (TypeError, ValueError):
        threshold = 14.0

    results = []
    for job in jobs:
        history = events_by_doc.get(job["doc_no"], [])
        started_at = None
        active_start = None
        active_reason = None
        periods = []
        status_at_cutoff = "P"

        for event in history:
            when = _as_datetime(event.get("ts"))
            if not when or when > cutoff:
                continue
            name = event.get("event")
            if (
                name in ("JOB_STARTED", "JOB_REOPENED")
                or (name == "JOB_STATUS" and event.get("new_value") == "O")
            ):
                if started_at is None:
                    started_at = when
                status_at_cutoff = "O"
                if active_start is not None:
                    periods.append((active_start, when, active_reason))
                    active_start = None
                    active_reason = None
            elif name in ("JOB_PENDING", "WO_MATERIALS_UNAVAILABLE"):
                status_at_cutoff = "P"
                if started_at is not None:
                    if active_start is None:
                        active_start = when
                    # A reason edit while pending updates the explanation but
                    # does not reset the original suspension start timestamp.
                    active_reason = event
            elif name == "JOB_COMPLETED":
                status_at_cutoff = "C"
                if active_start is not None:
                    periods.append((active_start, when, active_reason))
                    active_start = None
                    active_reason = None
            elif name == "JOB_RETURNED":
                status_at_cutoff = "O"
            elif name == "JOB_ACCEPTED":
                status_at_cutoff = "C"
            elif name == "JOB_STATUS":
                new_status = event.get("new_value")
                if new_status in ("P", "C"):
                    status_at_cutoff = new_status
                if new_status == "C" and active_start is not None:
                    # Close the suspension on the status transition itself.
                    # JOB_COMPLETED may follow, but legacy histories may omit it.
                    periods.append((active_start, when, active_reason))
                    active_start = None
                    active_reason = None

        if active_start is not None:
            periods.append((active_start, cutoff, active_reason))

        accepted_event_found = False
        accepted_at = None
        for event in history:
            when = _as_datetime(event.get("ts"))
            if not when or when > cutoff:
                continue
            name = event.get("event")
            if name == "JOB_ACCEPTED":
                accepted_event_found = True
                accepted_at = when
            elif accepted_event_found and (
                name in ("JOB_RETURNED", "JOB_REOPENED")
                or (name == "JOB_STATUS" and event.get("new_value") != "C")
            ):
                accepted_at = None

        if accepted_event_found:
            accepted_by_cutoff = accepted_at is not None
        else:
            accepted_field = job.get("accepted_date") or job.get("auto_closed_at")
            accepted_by_cutoff = bool(
                accepted_field and str(accepted_field)[:10] <= end.isoformat()
            )
        if job.get("close_reason") and status_at_cutoff == "C":
            current_state_label = "Needs Planning Review"
        elif status_at_cutoff == "C":
            current_state_label = (
                "Complete" if accepted_by_cutoff
                else "Awaiting Acceptance"
            )
        elif status_at_cutoff == "O":
            current_state_label = "In Progress"
        elif active_start is not None:
            active_days = (cutoff - active_start).total_seconds() / 86400
            current_state_label = (
                "Long Suspended" if active_days >= threshold else "Suspended"
            )
        elif started_at is not None:
            current_state_label = "Suspended"
        else:
            current_state_label = "New"

        # Do not infer execution from a present-day start_date: event history
        # determines whether execution had actually started by the report cutoff.
        if started_at is None:
            continue

        relevant = []
        for began, ended, reason_event in periods:
            if began > cutoff or ended < range_start:
                continue
            duration_exact = max(0.0, (ended - began).total_seconds() / 86400)
            if duration_exact < threshold:
                continue
            duration = round(duration_exact, 1)
            relevant.append({
                "doc_no": job["doc_no"],
                "exec_dept": job.get("exec_dept"),
                "wr_no": job.get("wr_no"),
                "description": job.get("description") or "",
                "start_date": started_at.strftime("%Y-%m-%d"),
                "suspension_start": began.strftime("%Y-%m-%d %H:%M"),
                "suspension_end": ended.strftime("%Y-%m-%d %H:%M") if ended < cutoff else None,
                "duration_days": duration,
                "long_suspended": True,
                "reason": (reason_event or {}).get("note") or job.get("remarks") or "No suspension reason recorded",
                "actor": (reason_event or {}).get("actor") or "",
                "status": status_at_cutoff,
                "status_label": current_state_label,
            })
        count = len(periods)
        for row in relevant:
            row["suspension_count"] = count
            results.append(row)

    return results
