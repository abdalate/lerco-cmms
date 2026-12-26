"""Planning dashboard data preparation.

The home page focuses on daily Planning actions and a high-level WO status summary.
This module does not import Streamlit and does not change database records.
"""
from datetime import datetime

from services.work_order_state import work_order_state


def _work_order_followup_state(row, pending_since=None, pending_event=None):
    """Compatibility wrapper for the shared Work Order follow-up state rules."""
    return work_order_state(row, pending_since, pending_event)


def _latest_unresolved_return(events, return_event, execution_events):
    """Return the latest requester return only while no later execution activity exists."""
    last_return = max(
        (event for event in events if event.get("event") == return_event),
        key=lambda event: (event.get("ts") or "", event.get("id") or 0),
        default=None,
    )
    if not last_return:
        return None
    return_key = (last_return.get("ts") or "", last_return.get("id") or 0)
    resumed = any(
        event.get("event") in execution_events
        and (event.get("ts") or "", event.get("id") or 0) > return_key
        for event in events
    )
    return None if resumed else last_return


def _parse_event_time(value):
    if not value:
        return None
    raw = str(value).strip()
    for pattern in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(raw, pattern)
        except (TypeError, ValueError):
            pass
    try:
        return datetime.fromisoformat(raw)
    except (TypeError, ValueError):
        return None


def _age_days(value, today):
    """Return the non-negative age in whole days for a date or timestamp."""
    if not value:
        return None
    try:
        item_day = datetime.strptime(str(value)[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None
    return max(0, (today - item_day).days)


def _work_request_return_state(row):
    """Return the Planning display state for a WR sent back to its requester."""
    if (row or {}).get("status") != "RETURNED":
        return None
    return (
        "returned",
        "Returned for Correction",
        "Await requester correction and resubmission",
        (row or {}).get("reject_reason") or "No return reason recorded",
    )


def _work_request_cancel_attention(event, today):
    """Return a Planning attention row only on the Work Request cancellation date."""
    if not event:
        return None
    cancelled_at = event.get("ts")
    if not cancelled_at or str(cancelled_at)[:10] != today.isoformat():
        return None
    return {
        "reference": event.get("doc_no") or "",
        "type": "Work Request",
        "reason": "Cancelled by Requester",
        "duration_days": 0,
        "priority": "—",
        "notes": event.get("note") or "No cancellation reason recorded",
        "date": cancelled_at,
        "kind": "WR",
    }



def _continuous_pending_starts(db, jobs):
    """Return the active suspension start for each currently pending WO.

    Timeline events establish whether execution had actually started. A
    pre-start readiness hold is ignored; legacy rows with a start_date but no
    start event are supported as already-started work.
    """
    candidates = {
        row["doc_no"]: row for row in jobs
        if row.get("doc_type") == "WO" and row.get("status") == "P"
        and row.get("doc_no")
    }
    if not candidates:
        return {}
    events_by_doc = {}
    numbers = list(candidates)
    for offset in range(0, len(numbers), 400):
        chunk = numbers[offset:offset + 400]
        placeholders = ",".join("?" for _ in chunk)
        events = db.query(
            f"SELECT doc_no, ts, event, new_value FROM events "
            f"WHERE doc_no IN ({placeholders}) "
            "AND event IN ('JOB_PENDING','WO_MATERIALS_UNAVAILABLE','JOB_STARTED','JOB_REOPENED','JOB_STATUS') "
            "ORDER BY ts, id",
            tuple(chunk),
        )
        for event in events:
            events_by_doc.setdefault(event["doc_no"], []).append(event)

    active = {}
    for doc_no, row in candidates.items():
        history = events_by_doc.get(doc_no, [])
        has_start_event = any(
            event.get("event") in ("JOB_STARTED", "JOB_REOPENED")
            or (event.get("event") == "JOB_STATUS" and event.get("new_value") == "O")
            for event in history
        )
        started = bool(row.get("start_date")) and not has_start_event
        legacy_start_day = (
            str(row.get("start_date") or "")[:10] if started else None
        )
        for event in history:
            name = event.get("event")
            if (
                name in ("JOB_STARTED", "JOB_REOPENED")
                or (name == "JOB_STATUS" and event.get("new_value") == "O")
            ):
                started = True
                legacy_start_day = None
                active.pop(doc_no, None)
            elif name in ("JOB_PENDING", "WO_MATERIALS_UNAVAILABLE") and started:
                event_day = str(event.get("ts") or "")[:10]
                if legacy_start_day and event_day and event_day < legacy_start_day:
                    continue
                if doc_no not in active:
                    active[doc_no] = event.get("ts")
    return active


def _work_request_children_complete(jobs, service_requests, inspections):
    """Check that all issued child documents are complete and accepted/dispatched."""
    if not (jobs or service_requests or inspections):
        return False
    all_jobs_done = all(
        job["status"] == "C" and (job.get("accepted_date") or job.get("auto_closed_at"))
        for job in jobs
    )
    all_service_requests_done = all(
        request["status"] == "C" and bool(request.get("accepted_date"))
        for request in service_requests
    )
    all_inspections_sent = all(
        report["status"] == "C" and bool(report.get("sent_at"))
        for report in inspections
    )
    return all_jobs_done and all_service_requests_done and all_inspections_sent


def _work_request_ready_for_requester_close(work_request, jobs, service_requests, inspections):
    """An inspection-based WR awaits explicit closure by its original requester."""
    return (
        bool(inspections)
        and not work_request.get("accepted_date")
        and _work_request_children_complete(jobs, service_requests, inspections)
    )


def _work_request_is_closed(work_request, jobs, service_requests, inspections):
    """Inspection-based WRs close only after requester confirmation; other WRs retain child acceptance."""
    if not _work_request_children_complete(jobs, service_requests, inspections):
        return False
    return not inspections or bool(work_request.get("accepted_date"))


def build_planning_view_model(*, cdb, db, job_rows, fmt_prio, fmt_status):
    """Build daily Planning actions and high-level Work Order counts."""
    overview = cdb("planning_overview")
    all_jobs = db.query(
        "SELECT j.*, w.requesting_entity FROM jobs j "
        "LEFT JOIN work_requests w ON w.doc_no=j.wr_no "
        "WHERE j.doc_type='WO' ORDER BY j.doc_date, j.doc_no"
    )
    maintenance_departments = db.dept_codes("MAINTENANCE")
    # A single WR may generate multiple work orders assigned to different
    # maintenance departments. Keep every linked executor for department Home views.
    related_exec_depts_by_wr = {}
    for job in all_jobs:
        wr_no = job.get("wr_no")
        exec_dept = job.get("exec_dept")
        if wr_no and exec_dept:
            related_exec_depts_by_wr.setdefault(wr_no, set()).add(exec_dept)
    pending_starts = _continuous_pending_starts(db, all_jobs)
    suspended_now = set(pending_starts)
    pending_event_details = {}
    pending_documents = [
        row["doc_no"] for row in all_jobs
        if row.get("status") == "P" and row.get("doc_no")
    ]
    if pending_documents:
        active_pending = {}
        for offset in range(0, len(pending_documents), 400):
            chunk = pending_documents[offset:offset + 400]
            placeholders = ",".join("?" for _ in chunk)
            pending_events = db.query(
                f"SELECT doc_no,ts,event,field,note,actor,new_value FROM events "
                f"WHERE doc_no IN ({placeholders}) "
                "AND event IN ('JOB_PENDING','WO_MATERIALS_UNAVAILABLE','JOB_STARTED','JOB_REOPENED','JOB_STATUS') ORDER BY ts,id",
                tuple(chunk),
            )
            for event in pending_events:
                doc_no = event.get("doc_no")
                if event.get("event") in ("JOB_PENDING", "WO_MATERIALS_UNAVAILABLE"):
                    active_pending[doc_no] = event
                elif event.get("event") in ("JOB_STARTED", "JOB_REOPENED") or (
                    event.get("event") == "JOB_STATUS" and event.get("new_value") == "O"
                ):
                    active_pending.pop(doc_no, None)
        pending_event_details = active_pending

    department_work_orders = {}
    for dept in maintenance_departments:
        dept_jobs = [row for row in all_jobs if row.get("exec_dept") == dept]
        readiness_blocked = sum(
            1 for row in dept_jobs
            if row.get("status") == "P" and not row.get("stock_checked")
            and not row.get("start_date")
            and row.get("doc_no") in pending_event_details
        )
        awaiting_material_confirmation = sum(
            1 for row in dept_jobs
            if row.get("status") == "P" and not row.get("stock_checked")
            and row.get("doc_no") not in suspended_now
            and row.get("doc_no") not in pending_event_details
        )
        in_progress = sum(1 for row in dept_jobs if row.get("status") == "O")
        suspended = sum(
            1 for row in dept_jobs
            if row.get("status") == "P" and row.get("doc_no") in suspended_now
        )
        completed = sum(1 for row in dept_jobs if row.get("status") == "C")
        department_work_orders[dept] = {
            "awaiting_execution_readiness": awaiting_material_confirmation,
            "awaiting_material_confirmation": awaiting_material_confirmation,
            "readiness_blocked": readiness_blocked,
            "in_progress": in_progress,
            "suspended": suspended,
            "completed": completed,
            "open_total": awaiting_material_confirmation + readiness_blocked + in_progress + suspended,
        }

    threshold = db.get_setting("suspension_alert_days")
    try:
        threshold_days = max(1, float(threshold))
    except (TypeError, ValueError):
        threshold_days = 14.0
    now = datetime.now()

    # Work Requests are shown once each, with their current state derived from
    # linked execution documents and requester-acceptance event history.
    # Load child documents in batches instead of issuing 3 queries per Work Request.
    all_work_requests = db.query(
        "SELECT * FROM work_requests ORDER BY doc_date DESC, doc_no DESC"
    )
    children_by_wr = {
        wr["doc_no"]: {"jobs": [], "srs": [], "tirs": []}
        for wr in all_work_requests
    }
    if children_by_wr:
        for document in db.query(
            "SELECT * FROM jobs WHERE wr_no IS NOT NULL ORDER BY doc_no"
        ):
            children = children_by_wr.get(document.get("wr_no"))
            if children is not None:
                children["jobs"].append(document)
        for document in db.query(
            "SELECT * FROM service_requests WHERE wr_no IS NOT NULL ORDER BY doc_no"
        ):
            children = children_by_wr.get(document.get("wr_no"))
            if children is not None:
                children["srs"].append(document)
        for document in db.query(
            "SELECT ir.doc_no, ir.status, ir.sent_at, ir.wr_no, j.wr_no AS job_wr_no "
            "FROM inspection_reports ir LEFT JOIN jobs j ON j.doc_no=ir.job_no "
            "WHERE ir.wr_no IS NOT NULL OR j.wr_no IS NOT NULL ORDER BY ir.doc_no"
        ):
            parent_wr = document.get("wr_no") or document.get("job_wr_no")
            children = children_by_wr.get(parent_wr)
            if children is not None:
                children["tirs"].append(document)

    linked_documents = []
    for wr_no, children in list(children_by_wr.items()):
        jobs = children["jobs"]
        srs = children["srs"]
        tirs = children["tirs"]
        children_by_wr[wr_no] = (jobs, srs, tirs)
        linked_documents.extend(
            job for job in jobs if job.get("doc_type") == "WO"
        )
        linked_documents.extend(srs)

    child_numbers = list(dict.fromkeys(
        doc["doc_no"] for doc in linked_documents
    ))
    document_events = {}
    # Keep each query below SQLite's bound-parameter limit on large databases.
    for offset in range(0, len(child_numbers), 400):
        chunk = child_numbers[offset:offset + 400]
        marks = ",".join("?" for _ in chunk)
        for event in db.query(
            f"SELECT doc_no, event, ts, id, note FROM events "
            f"WHERE doc_no IN ({marks}) "
            "AND event IN ('JOB_RETURNED','JOB_COMPLETED','JOB_STATUS','JOB_PROGRESS',"
            "'JOB_STARTED','JOB_REOPENED','LABOR_RECORDED','LABOR_UPDATED',"
            "'SR_RETURNED','SR_COMPLETED','SR_STATUS','SR_PROGRESS') "
            "ORDER BY ts, id",
            tuple(chunk),
        ):
            document_events.setdefault(event["doc_no"], []).append(event)

    queue = []
    returned_attention = []
    cancelled_attention = []
    # Read today's cancellation events directly. Do not gate this lookup on the
    # current Work Request status: the event log is the authoritative record,
    # and this also covers databases where the parent status was not refreshed.
    for event in db.query(
        "SELECT doc_no,ts,event,note FROM events "
        "WHERE event='WR_CANCELLED' AND substr(ts,1,10)=? ORDER BY ts,id",
        (now.date().isoformat(),),
    ):
        attention_row = _work_request_cancel_attention(event, now.date())
        if attention_row:
            cancelled_attention.append(attention_row)
    wr_counts = {
        "new": 0, "under_review": 0, "in_progress": 0,
        "awaiting_acceptance": 0, "needs_planning_review": 0, "returned": 0,
        "rejected": 0, "cancelled": 0, "accepted": 0, "administratively_closed": 0,
    }
    for row in all_work_requests:
        wr_no = row.get("doc_no")
        jobs, srs, tirs = children_by_wr.get(wr_no, ([], [], []))
        state_key = "in_progress"
        state_label = "In Progress"
        action = "Follow up execution"
        return_note = ""

        returned_state = _work_request_return_state(row)
        if returned_state:
            state_key, state_label, action, return_note = returned_state
        elif row.get("status") == "CANCELLED":
            state_key, state_label = "cancelled", "Cancelled by Requester"
            action = "Cancelled by requesting department"
        elif row.get("status") == "REJECTED":
            state_key, state_label = "rejected", "Rejected"
            action = "Closed — rejected"
        elif row.get("status") == "CLOSED":
            state_key, state_label = "accepted", "Accepted"
            action = "Closed by requesting department"
        else:
            returned_documents = []
            for document in [j for j in jobs if j.get("doc_type") == "WO"] + srs:
                events = document_events.get(document["doc_no"], [])
                return_event = "JOB_RETURNED" if document in jobs else "SR_RETURNED"
                completion_event = "JOB_COMPLETED" if document in jobs else "SR_COMPLETED"
                execution_events = (
                    {"JOB_COMPLETED", "JOB_STATUS", "JOB_PROGRESS", "JOB_STARTED",
                     "JOB_REOPENED", "LABOR_RECORDED", "LABOR_UPDATED"}
                    if document in jobs else
                    {"SR_COMPLETED", "SR_STATUS", "SR_PROGRESS"}
                )
                last_return = _latest_unresolved_return(
                    events, return_event, execution_events
                )
                if last_return:
                    returned_documents.append((document, last_return))
            if returned_documents:
                state_key, state_label = "returned", "Returned"
                action = "Address requester comments"
                return_note = " | ".join(
                    f"{document['doc_no']}: {event.get('note') or 'No return reason recorded'}"
                    for document, event in returned_documents
                )
                for document, event in returned_documents:
                    is_work_order = document.get("doc_type") == "WO"
                    responsible = (
                        db.dept_en(document.get("exec_dept")) or "—"
                        if is_work_order else document.get("executor") or "External Executor"
                    )
                    returned_attention.append({
                        "reference": document.get("doc_no", ""),
                        "type": "Work Order" if is_work_order else "Service Request",
                        "work_request": wr_no,
                        "responsible_party": responsible,
                        "reason": "Returned by requesting department",
                        "duration_days": _age_days(event.get("ts"), now.date()),
                        "priority": fmt_prio(document.get("priority")) or "—",
                        "notes": event.get("note") or "No return reason recorded",
                        "date": document.get("doc_date") or document.get("from_date") or "",
                    })
            elif any(
                j.get("doc_type") == "WO" and j.get("status") == "C"
                and j.get("close_reason") for j in jobs
            ):
                state_key, state_label = "needs_planning_review", "Needs Planning Review"
                action = "Review the Work Order closure reason"
            elif any(
                j.get("status") == "C" and not j.get("accepted_date")
                and not j.get("auto_closed_at") and not j.get("close_reason")
                for j in jobs
            ) or any(
                s.get("status") == "C" and not s.get("accepted_date") for s in srs
            ):
                state_key, state_label = "awaiting_acceptance", "Completed — Awaiting Requester Acceptance"
                action = "Await requester acceptance"
            elif _work_request_ready_for_requester_close(row, jobs, srs, tirs):
                state_key, state_label = "awaiting_acceptance", "Completed — Awaiting Requester Closure"
                action = "Review the inspection report and close the Work Request"
            elif _work_request_is_closed(row, jobs, srs, tirs):
                if any(j.get("auto_closed_at") for j in jobs):
                    state_key, state_label = "administratively_closed", "Administratively Closed"
                    action = "Closed by system — not requester acceptance"
                else:
                    state_key, state_label = "accepted", "Accepted"
                    action = "Closed"
            elif jobs or srs or tirs:
                # Issuing an inspection report is an execution action too.
                # Keep the WR in progress until Planning dispatches the report.
                state_key, state_label = "in_progress", "In Progress"
                action = "Follow up execution"
            elif row.get("status") == "NEW":
                state_key, state_label = "new", "New"
                action = "Review request"
            elif row.get("status") == "STUDY":
                state_key, state_label = "under_review", "Under Review"
                action = "Complete planning assessment"
            else:
                # Converted requests without a linked execution document remain
                # visible as an open planning follow-up instead of disappearing.
                state_key, state_label = "in_progress", "In Progress"
                action = "Issue / verify execution document"

        wr_counts[state_key] += 1
        requester = row.get("requesting_entity") or db.dept_en(row.get("requesting_dept")) or "—"
        queue.append({
            "type": "Work Request",
            "reference": wr_no or "",
            "date": row.get("doc_date", ""),
            "requester": requester,
            "executing_department": db.dept_en(row.get("exec_dept")) or "Not assigned",
            "description": row.get("description") or "",
            "priority": fmt_prio(row.get("priority")) or "—",
            "status": state_label,
            "status_key": state_key,
            "action_required": action,
            "notes": return_note or row.get("notes") or row.get("need") or row.get("planning_note") or row.get("remarks") or "",
            "equipment": db.equipment_label(
                row.get("tag_no"), row.get("equipment_name"), row.get("location")
            ) or "—",
            "requesting_dept": row.get("requesting_dept"),
            "executing_dept": row.get("exec_dept"),
            "executing_depts": sorted(
                related_exec_depts_by_wr.get(wr_no, set())
                | ({row.get("exec_dept")} if row.get("exec_dept") else set())
            ),
            "doc_status": row.get("status"),
        })

    new_work_requests = wr_counts["new"]
    under_study = wr_counts["under_review"]

    long_suspended = 0
    long_suspended_attention = []
    for row in all_jobs:
        if row.get("status") != "P":
            continue
        pending_since = pending_starts.get(row["doc_no"])
        pending_dt = _parse_event_time(pending_since)
        if not pending_dt:
            continue
        elapsed_days = (now - pending_dt).total_seconds() / 86400
        if elapsed_days < threshold_days:
            continue
        long_suspended += 1
        requester = row.get("requesting_entity") or db.dept_en(row.get("requesting_dept")) or "—"
        pending_days = int(elapsed_days)
        long_suspended_attention.append({
            "reference": row.get("doc_no", ""),
            "type": "Work Order",
            "responsible_party": db.dept_en(row.get("exec_dept")) or "—",
            "reason": f"Suspended for {pending_days} days",
            "status": "Long Suspended",
            "status_key": "suspended",
            "duration_days": pending_days,
            "priority": fmt_prio(row.get("priority")) or "—",
            "notes": row.get("remarks") or row.get("notes") or "No suspension reason recorded",
            "date": row.get("doc_date") or "",
        })
        queue.append({
            "type": "Work Order",
            "reference": row.get("doc_no", ""),
            "date": row.get("doc_date", ""),
            "requester": requester,
            "executing_department": db.dept_en(row.get("exec_dept")) or "—",
            "description": row.get("description") or "",
            "priority": fmt_prio(row.get("priority")) or "—",
            "status": "Long Suspended",
            "status_key": "suspended",
            "action_required": f"Follow up — {pending_days} days suspended",
            "notes": row.get("remarks") or row.get("notes") or "",
            "equipment": db.equipment_label(
                row.get("tag_no"), row.get("equipment_name"), row.get("location")
            ) or "—",
            "requesting_dept": row.get("requesting_dept"),
            "executing_dept": row.get("exec_dept"),
            "doc_status": row.get("status"),
            "stock_checked": bool(row.get("stock_checked")),
            "pending_since": pending_since,
            "pending_days": pending_days,
            "pending_reason": row.get("remarks") or row.get("notes") or "",
        })

    open_work_orders = []
    for row in all_jobs:
        pending_since = pending_starts.get(row["doc_no"])
        pending_detail = pending_event_details.get(row.get("doc_no"))
        current_status, status_key = work_order_state(
            row, pending_since, pending_detail,
            long_suspended_after_days=threshold_days, as_of=now,
        )
        if status_key == "closed":
            continue
        pending_dt = _parse_event_time(
            pending_since or (pending_detail.get("ts") if pending_detail else None)
        )
        pending_days = (
            int((now - pending_dt).total_seconds() / 86400)
            if pending_dt else None
        )
        equipment = db.equipment_label(
            row.get("tag_no"), row.get("equipment_name"), row.get("location")
        ) or "—"
        pending_detail = pending_event_details.get(row.get("doc_no"), {})
        pending_field = str(pending_detail.get("field") or "")
        pending_reason_type = (
            "readiness_blocked" if status_key == "readiness_blocked" else "other"
        ) if pending_detail else None
        pending_reason = (
            pending_detail.get("note") if pending_reason_type == "readiness_blocked"
            else row.get("remarks") or row.get("notes") or "—"
        )
        pending_category = (
            pending_field.split(":", 1)[1].strip()
            if pending_field.startswith("Execution readiness:") else None
        )
        open_work_orders.append({
            "type": "Work Order",
            "reference": row.get("doc_no", ""),
            "date": row.get("doc_date", ""),
            "work_request": row.get("wr_no") or "—",
            "exec_dept": row.get("exec_dept"),
            "executing_department": db.dept_en(row.get("exec_dept")) or "—",
            "requester": row.get("requesting_entity")
                or db.dept_en(row.get("requesting_dept")) or "—",
            "equipment": equipment,
            "description": row.get("description") or "",
            "priority": fmt_prio(row.get("priority")) or "—",
            "status": current_status,
            "status_key": status_key,
            "age_days": _age_days(row.get("doc_date"), now.date()),
            "pending_days": pending_days,
            "pending_days_label": pending_days if pending_days is not None else "—",
            "pending_since": pending_since,
            "pending_reason": pending_reason or "—",
            "pending_reason_type": pending_reason_type,
            "pending_category": pending_category,
            "completed_date": row.get("end_date") or row.get("completed_at"),
        })

    wr_by_job = {
        row.get("doc_no"): row.get("wr_no")
        for row in all_jobs if row.get("doc_no") and row.get("wr_no")
    }

    # Service Requests: remain open until requester acceptance, even when work is marked complete.
    open_service_requests = []
    for row in overview.get("open_sr", []):
        status = row.get("status")
        if status == "C" and not row.get("accepted_date"):
            stage = "Awaiting Requester Acceptance"
        elif status == "O":
            stage = "In Progress"
        else:
            stage = "Pending"
        open_service_requests.append({
            "reference": row.get("doc_no", ""),
            "date": row.get("doc_date", ""),
            "work_request": row.get("wr_no") or wr_by_job.get(row.get("job_no")) or "—",
            "requester": db.dept_en(row.get("requesting_dept")) or "—",
            "executor": row.get("executor") or "—",
            "service_type": row.get("service_type") or "—",
            "priority": fmt_prio(row.get("priority")) or "—",
            "status": stage,
            "status_key": (
                "awaiting_acceptance" if stage == "Awaiting Requester Acceptance"
                else "in_progress" if stage == "In Progress" else "pending"
            ),
            "status_code": status,
            "description": row.get("description") or "",
            "equipment": db.equipment_label(row.get("tag_no"), row.get("equipment_name"), row.get("location")) or "—",
            "notes": row.get("remarks") or row.get("notes") or "",
            "age_days": _age_days(row.get("doc_date"), now.date()),
        })

    # Inspection reports remain open until Planning sends the completed report.
    open_inspections = []
    for row in db.list_tirs():
        if row.get("stage") == "SENT":
            continue
        stage = row.get("stage")
        open_inspections.append({
            "reference": row.get("doc_no", ""),
            "date": row.get("doc_date", ""),
            "requester": db.dept_en(row.get("requesting_dept")) if row.get("requesting_dept") else "—",
            "work_request": row.get("wr_no") or wr_by_job.get(row.get("job_no")) or "—",
            "work_order": row.get("job_no") or "—",
            "equipment": row.get("equip") or "—",
            "inspection_type": row.get("types_ar") or row.get("scope_ar") or "—",
            "priority": fmt_prio(row.get("priority")) or "—",
            "status": row.get("stage_ar") or stage or "—",
            "stage": stage,
            "description": row.get("reason") or row.get("requesting_note") or "",
            "notes": row.get("notes") or row.get("findings") or "",
            "age_days": _age_days(row.get("doc_date"), now.date()),
            "studied_at": row.get("studied_at"),
            "submitted_at": row.get("submitted_at"),
            "reqs": row.get("reqs") or [],
        })

    # Flatten inspection requirements for Planning's dedicated follow-up table.
    # Inspection owns requirement acceptance; Planning only issues/links documents and follows execution.
    inspection_requirements_follow_up = []
    for inspection in open_inspections:
        for requirement in inspection.get("reqs", []):
            doc_no = requirement.get("doc_no")
            if not doc_no:
                status = "Awaiting Planning Document"
            elif requirement.get("doc_status") == "C" and not requirement.get("accepted_date"):
                status = "Awaiting Inspection Acceptance"
            elif requirement.get("doc_status") == "C" and requirement.get("accepted_date"):
                continue
            else:
                status = requirement.get("state_ar") or "Execution Follow-up"
            inspection_requirements_follow_up.append({
                "inspection": inspection.get("reference") or "—",
                "work_request": inspection.get("work_request") or "—",
                "requirement": requirement.get("detail") or requirement.get("kind_ar") or "—",
                "planning_document": doc_no or "—",
                "status": status,
                "priority": inspection.get("priority") or "—",
                "age_days": inspection.get("age_days"),
                "kind": "TIR",
                "reference": inspection.get("reference") or "",
            })

    open_execution_documents = []
    for row in open_work_orders:
        # A closed WO requiring Planning review belongs only in Needs Attention.
        if row.get("status_key") == "needs_planning_review":
            continue
        open_execution_documents.append({
            "reference": row["reference"], "type": "Work Order",
            "work_request": row.get("work_request") or "—",
            "executing_party": row.get("executing_department") or "—",
            "work_equipment": f'{row.get("equipment") or "—"} — {row.get("description") or ""}'.strip(" —"),
            "status": row.get("status") or "—",
            "priority": row.get("priority") or "—",
            "age_days": row.get("age_days"),
        })
    for row in open_service_requests:
        open_execution_documents.append({
            "reference": row["reference"], "type": "Service Request",
            "work_request": row.get("work_request") or "—",
            "executing_party": row.get("executor") or "—",
            "work_equipment": f'{row.get("equipment") or "—"} — {row.get("description") or ""}'.strip(" —"),
            "status": row.get("status") or "—",
            "priority": row.get("priority") or "—",
            "age_days": row.get("age_days"),
        })
    for row in open_inspections:
        open_execution_documents.append({
            "reference": row["reference"], "type": "Inspection",
            "work_request": row.get("work_request") or "—",
            "executing_party": "Inspection Department",
            "work_equipment": f'{row.get("equipment") or "—"} — {row.get("inspection_type") or ""}'.strip(" —"),
            "status": row.get("status") or "—",
            "priority": row.get("priority") or "—",
            "age_days": row.get("age_days"),
        })

    priority_rank = {"Emergency": 0, "Urgent": 1, "Shutdown": 2, "Normal": 3}
    open_execution_documents.sort(
        key=lambda item: (
            priority_rank.get(item.get("priority"), 4),
            -(item.get("age_days") or 0),
            item.get("reference") or "",
        )
    )

    needs_attention = (
        list(returned_attention) + list(long_suspended_attention)
        + list(cancelled_attention)
    )
    for row in open_work_orders:
        if row.get("status_key") == "awaiting_readiness":
            needs_attention.append({
                "reference": row.get("reference", ""),
                "type": "Work Order",
                "responsible_party": row.get("executing_department") or "—",
                "reason": "New Work Order",
                "duration_days": row.get("age_days"),
                "priority": row.get("priority") or "—",
                "notes": "Newly issued Work Order — no maintenance readiness decision has been recorded yet.",
                "date": row.get("date") or "",
            })
        elif row.get("pending_reason_type") == "readiness_blocked":
            needs_attention.append({
                "reference": row.get("reference", ""),
                "type": "Work Order",
                "responsible_party": row.get("executing_department") or "—",
                "reason": "Execution not ready — Work Order is Pending",
                "duration_days": row.get("pending_days"),
                "priority": row.get("priority") or "—",
                "notes": " — ".join(
                    value for value in (
                        row.get("pending_category"), row.get("pending_reason")
                    ) if value
                ) or "—",
                "date": row.get("date") or "",
            })
        elif row.get("status_key") == "needs_planning_review":
            needs_attention.append({
                "reference": row.get("reference", ""),
                "type": "Work Order",
                "responsible_party": "Maintenance Planning",
                "reason": "Work Order closed with a reason requiring Planning review",
                "status": "Needs Planning Review",
                "duration_days": row.get("age_days"),
                "priority": row.get("priority") or "—",
                "notes": row.get("pending_reason") or "—",
                "date": row.get("date") or "",
            })
    for row in open_inspections:
        if row.get("stage") == "ISSUE":
            waiting = sum(1 for req in row.get("reqs", []) if not req.get("doc_no"))
            needs_attention.append({
                "reference": row.get("reference", ""),
                "type": "Inspection",
                "responsible_party": "Maintenance Planning",
                "reason": "Planning Action Required",
                "duration_days": _age_days(row.get("studied_at") or row.get("date"), now.date()),
                "priority": row.get("priority") or "—",
                "notes": row.get("notes") or row.get("description") or "—",
                "date": row.get("date") or "",
            })
        elif row.get("stage") == "SEND":
            needs_attention.append({
                "reference": row.get("reference", ""),
                "type": "Inspection",
                "responsible_party": "Maintenance Planning",
                "reason": "Completed inspection report awaiting dispatch to requester",
                "duration_days": _age_days(row.get("submitted_at") or row.get("date"), now.date()),
                "priority": row.get("priority") or "—",
                "notes": row.get("notes") or "—",
                "date": row.get("date") or "",
            })

    # A single document can meet more than one attention condition.
    # Keep one row per document and combine the reasons rather than duplicating it.
    attention_by_document = {}
    for item in needs_attention:
        key = (item.get("type"), item.get("reference"))
        existing = attention_by_document.get(key)
        if existing is None:
            attention_by_document[key] = dict(item)
            continue
        if item.get("reason") and item["reason"] not in existing.get("reason", ""):
            existing["reason"] = " · ".join(
                value for value in (existing.get("reason"), item["reason"]) if value
            )
        if item.get("notes") and item["notes"] not in existing.get("notes", ""):
            existing["notes"] = " · ".join(
                value for value in (existing.get("notes"), item["notes"]) if value
            )
        existing["duration_days"] = max(
            existing.get("duration_days") or 0,
            item.get("duration_days") or 0,
        )
    needs_attention = list(attention_by_document.values())
    needs_attention.sort(
        key=lambda item: (
            priority_rank.get(item.get("priority"), 4),
            -(item.get("duration_days") or 0),
            item.get("reference") or "",
        )
    )
    work_requests_follow_up = [
        row for row in queue
        if row.get("type") == "Work Request"
        and row.get("status_key") not in (
            "rejected", "cancelled", "accepted", "administratively_closed"
        )
    ]
    for row in work_requests_follow_up:
        row["age_days"] = _age_days(row.get("date"), now.date())
        row["equipment_description"] = " — ".join(
            value for value in (row.get("equipment"), row.get("description")) if value
        ) or "—"
    work_requests_follow_up.sort(
        key=lambda item: (
            priority_rank.get(item.get("priority"), 4),
            -(item.get("age_days") or 0),
            item.get("reference") or "",
        )
    )

    return {
        "new_work_requests": new_work_requests,
        "under_study": under_study,
        "awaiting_execution_readiness": sum(
            counts["awaiting_execution_readiness"] for counts in department_work_orders.values()
        ),
        "awaiting_material_confirmation": sum(
            counts["awaiting_material_confirmation"] for counts in department_work_orders.values()
        ),
        "readiness_blocked": sum(
            counts["readiness_blocked"] for counts in department_work_orders.values()
        ),
        "in_progress": sum(
            counts["in_progress"] for counts in department_work_orders.values()
        ),
        "long_suspended": long_suspended,
        "queue": queue,
        "work_requests": [row for row in queue if row.get("type") == "Work Request"],
        "work_requests_follow_up": work_requests_follow_up,
        "open_execution_documents": open_execution_documents,
        "needs_attention": needs_attention,
        "open_work_orders": open_work_orders,
        "open_service_requests": open_service_requests,
        "open_inspections": open_inspections,
        "inspection_requirements_follow_up": inspection_requirements_follow_up,
        "work_request_counts": {
            **wr_counts,
            "open_total": (
                wr_counts["new"] + wr_counts["under_review"]
                + wr_counts["in_progress"] + wr_counts["awaiting_acceptance"]
                + wr_counts["returned"]
            ),
        },
        "work_order_counts": {
            "awaiting_execution_readiness": sum(x["awaiting_execution_readiness"] for x in department_work_orders.values()),
            "awaiting_material_confirmation": sum(x["awaiting_material_confirmation"] for x in department_work_orders.values()),
            "readiness_blocked": sum(x["readiness_blocked"] for x in department_work_orders.values()),
            "in_progress": sum(x["in_progress"] for x in department_work_orders.values()),
            "suspended": sum(x["suspended"] for x in department_work_orders.values()),
            "long_suspended": long_suspended,
            "open_total": len(open_work_orders),
        },
        "service_request_counts": {
            "pending": sum(1 for x in open_service_requests if x["status"] == "Pending"),
            "in_progress": sum(1 for x in open_service_requests if x["status"] == "In Progress"),
            "awaiting_acceptance": sum(1 for x in open_service_requests if x["status"] == "Awaiting Requester Acceptance"),
            "open_total": len(open_service_requests),
        },
        "inspection_counts": {
            "awaiting_study": sum(1 for x in open_inspections if x["stage"] == "STUDY"),
            "planning_preparation": sum(1 for x in open_inspections if x["stage"] in ("ISSUE", "PREP")),
            "ready_in_progress": sum(1 for x in open_inspections if x["stage"] in ("READY", "INSP")),
            "awaiting_dispatch": sum(1 for x in open_inspections if x["stage"] == "SEND"),
            "open_total": len(open_inspections),
        },
        "maintenance_departments": maintenance_departments,
        "department_labels": {dept: db.dept_en(dept) for dept in maintenance_departments},
        "department_work_orders": department_work_orders,
        "suspension_threshold_days": threshold_days,
    }
