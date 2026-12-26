"""Home page for Mechanical, Electrical, and Instrumentation departments."""

from datetime import date, datetime

from services.work_order_state import (
    active_pending_event as get_active_pending_event, active_pending_since,
    display_work_order_event_note, display_work_order_note, work_order_state,
)


_PRIORITY_ORDER = {"Emergency": 0, "Urgent": 1, "Shutdown": 2, "Normal": 3, "—": 4, "": 5}


def _sort_operational_rows(rows, duration_key):
    return sorted(
        rows,
        key=lambda row: (
            _PRIORITY_ORDER.get(str(row.get("priority") or "").strip(), 5),
            -int(row.get(duration_key) or 0),
            str(row.get("doc_no") or ""),
        ),
    )


def _days_between(start, today):
    if not start:
        return 0
    try:
        return max(0, (today - date.fromisoformat(str(start)[:10])).days)
    except (TypeError, ValueError):
        return 0


def _event_date(history, event_name):
    matches = [event for event in history if event.get("event") == event_name]
    return matches[-1].get("ts") if matches else None


def render_maintenance_home(
    *, st, db, date, dept, render_kpi_cards, job_rows,
    apply_table_controls, record_browser, table_height, job_readonly,
    show_df, render_home_daily_workday_settings=None, planning_home_view_model=None,
):
    """Render read-only operational queues for the signed-in maintenance department."""
    today = date.today()

    st.header(f"{db.dept_en(dept)} — Home")
    st.caption(f"Current operational status · {today.strftime('%d %b %Y')}")
    if render_home_daily_workday_settings:
        render_home_daily_workday_settings()

    manpower = db.get_daily_labor_capacity(today, dept)
    if not manpower["has_manpower"]:
        st.warning(
            "Daily manpower has not been entered. Save technician and supervisor "
            "attendance before recording regular work hours."
        )

    overview = db.maint_overview(dept, today=today)
    open_jobs = [
        dict(job, _home_group=key)
        for key in ("new", "ready", "waiting_sr", "in_progress", "awaiting")
        for job in overview[key]
    ]

    # Only Work Requests submitted by this maintenance department belong in its
    # follow-up queue. Delays while Planning processes them are not maintenance alerts.
    wr_model = planning_home_view_model() if planning_home_view_model else {}
    try:
        suspension_threshold_days = float(
            wr_model.get("suspension_threshold_days")
            or db.get_setting("suspension_alert_days") or 14
        )
    except (TypeError, ValueError):
        suspension_threshold_days = 14.0
    work_request_rows = []
    wr_numbers = []
    for request in (wr_model.get("work_requests_follow_up") or []):
        if request.get("requesting_dept") != dept:
            continue
        doc_no = request.get("reference")
        if not doc_no:
            continue
        wr_numbers.append(doc_no)
        work_request_rows.append({
            "doc_no": doc_no,
            "date": request.get("doc_date") or request.get("date") or request.get("submitted_at") or "—",
            "description": request.get("description") or "",
            "status": request.get("status") or "—",
            "priority": request.get("priority") or "—",
            "notes": request.get("notes") or "",
        })

    # Read event history once. Event timestamps define the start of each attention state.
    events_by_doc = {}
    tracked_docs = [job["doc_no"] for job in open_jobs if job.get("doc_no")]
    if tracked_docs:
        marks = ",".join("?" for _ in tracked_docs)
        events = db.query(
            "SELECT doc_no, ts, event, field, note, new_value FROM events "
            f"WHERE doc_no IN ({marks}) ORDER BY ts, id",
            tuple(tracked_docs),
        )
        for event in events:
            events_by_doc.setdefault(event["doc_no"], []).append(event)

    # Add the WR issue date from the source table where available.
    wr_details = {}
    if wr_numbers:
        marks = ",".join("?" for _ in wr_numbers)
        for row in db.query(
            "SELECT doc_no, doc_date, description, notes, priority "
            f"FROM work_requests WHERE doc_no IN ({marks})",
            tuple(wr_numbers),
        ):
            wr_details[row["doc_no"]] = row
    for row in work_request_rows:
        source = wr_details.get(row["doc_no"], {})
        row["date"] = source.get("doc_date") or row["date"]
        row["description"] = row["description"] or source.get("description") or ""
        row["priority"] = row["priority"] or source.get("priority") or "—"
        row["notes"] = row["notes"] or source.get("notes") or ""

    def _work_order_state(job):
        history = events_by_doc.get(job.get("doc_no"), [])
        return work_order_state(
            job, active_pending_since(history), get_active_pending_event(history),
            long_suspended_after_days=suspension_threshold_days,
            as_of=datetime.now(),
        )

    # Department Follow-up: every open WO/JC assigned to this department,
    # plus the department's own Work Requests.
    follow_up_rows = []
    attention_rows = []
    for job in open_jobs:
        doc_no = job.get("doc_no")
        history = events_by_doc.get(doc_no, [])
        workflow_history = [
            event for event in history
            if event.get("event") not in ("WO_INSPECTED", "WO_STOCK_CHECK_REVOKED")
        ]
        latest = workflow_history[-1] if workflow_history else None
        active_pending_event = get_active_pending_event(workflow_history)
        doc_type = job.get("doc_type")
        if job.get("_home_group") == "waiting_sr":
            current_status = "Awaiting Supporting Service"
        elif doc_type == "WO":
            _, state_key = _work_order_state(job)
            current_status = {
                "awaiting_acceptance": "Awaiting Acceptance",
                "in_progress": "In Progress",
                "suspended": _work_order_state(job)[0],
                "awaiting_readiness": "New",
                "readiness_blocked": "Pending",
                "needs_planning_review": "Needs Planning Review",
                "closed": "Complete",
            }.get(state_key, "Ready for Execution")
        elif doc_type == "JC":
            current_status = "Closed" if job.get("status") == "C" else "Open"
        elif job.get("status") == "C":
            current_status = "Awaiting Requester Acceptance"
        elif job.get("status") == "O":
            current_status = "In Progress"
        else:
            current_status = "Issued — Awaiting Execution"

        equip = job.get("equip") or db.equipment_label(
            job.get("tag_no"), job.get("equipment_name"), job.get("location")
        ) or "—"
        description = job.get("description") or ""
        priority = job.get("priority") or "—"
        notes = display_work_order_note(
            job.get("remarks") or job.get("notes") or "", job.get("status")
        )
        follow_up_rows.append({
            "doc_no": doc_no,
            "date": job.get("doc_date") or "—",
            "description": description or equip,
            "status": current_status,
            "priority": priority,
            "notes": notes,
        })

        if doc_type != "WO":
            continue

        # Attention is state-based, not SLA-based. The alert starts on the
        # timestamp of the event that entered the current state.
        attention_status = None
        state_start = None
        attention_notes = notes

        if _work_order_state(job)[1] == "awaiting_acceptance":
            attention_status = "Awaiting Acceptance"
            state_start = _event_date(history, "JOB_COMPLETED") or job.get("completed_at") or job.get("end_date")
        elif latest and latest.get("event") == "JOB_RETURNED":
            attention_status = "Returned by Requester"
            state_start = latest.get("ts")
            attention_notes = display_work_order_event_note(latest.get("note") or notes)
        elif _work_order_state(job)[1] == "awaiting_readiness":
            attention_status = "New"
            state_start = _event_date(history, "WO_ISSUED") or job.get("doc_date")
        elif _work_order_state(job)[1] == "readiness_blocked" and active_pending_event:
            attention_status = "Pending"
            state_start = active_pending_event.get("ts")
            attention_notes = display_work_order_event_note(active_pending_event.get("note") or notes)
        elif _work_order_state(job)[1] == "suspended" and active_pending_event:
            # A WO that has already started can be suspended for any reason,
            # not only an initial execution-readiness blocker.
            attention_status = _work_order_state(job)[0]
            state_start = active_pending_event.get("ts")
            attention_notes = display_work_order_event_note(active_pending_event.get("note") or notes)

        if attention_status:
            attention_rows.append({
                "doc_no": doc_no,
                "date": job.get("doc_date") or "—",
                "description": description or equip,
                "priority": priority,
                "attention_status": attention_status,
                "age_days": _days_between(state_start, today),
                "notes": attention_notes,
            })

    follow_up_rows.extend(work_request_rows)
    follow_up_rows.sort(key=lambda row: (
        str(row.get("date") or ""),
        _PRIORITY_ORDER.get(str(row.get("priority") or "").strip(), 5),
        str(row.get("doc_no") or ""),
    ))
    attention_rows = _sort_operational_rows(attention_rows, "age_days")

    sections = [
        ("Needs Attention", attention_rows, {
            "doc_no": "Document No.", "date": "Date",
            "description": "Description", "priority": "Priority",
            "attention_status": "Attention Status", "age_days": "Age (Days)",
            "notes": "Notes",
        }),
        ("Department Follow-up", follow_up_rows, {
            "doc_no": "Document No.", "date": "Date",
            "description": "Description", "status": "Status",
            "priority": "Priority", "notes": "Notes",
        }),
    ]

    def _render_home_table(section):
        title, rows, columns = section
        st.subheader(title)
        if not rows:
            empty_messages = {
                "Needs Attention": "No documents currently require attention.",
                "Department Follow-up": "No open documents are assigned to or awaiting follow-up by this department.",
            }
            st.info(empty_messages.get(title, "No records to display."))
            return
        visible_rows = min(len(rows), 10)
        show_df(
            rows, columns, height=table_height(visible_rows, 400),
            filter_rows=False,
            auto_fit=("Document No.", "Date", "Priority", "Age (Days)", "Status", "Attention Status"),
        )

    # Needs Attention is a subset of Department Follow-up and remains at the top.
    _render_home_table(sections[0])
    _render_home_table(sections[1])
