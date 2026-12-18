"""Home page for Mechanical, Electrical, and Instrumentation departments."""

from datetime import date, datetime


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
            "SELECT doc_no, ts, event, note, new_value FROM events "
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

    def _is_suspended(job):
        history = events_by_doc.get(job.get("doc_no"), [])
        status_history = [
            event for event in history
            if event.get("event") not in ("WO_INSPECTED", "WO_STOCK_CHECK_REVOKED")
        ]
        latest = status_history[-1] if status_history else None
        return bool(
            job.get("status") == "P"
            and job.get("stock_checked")
            and latest
            and (
                latest.get("event") == "JOB_PENDING"
                or (latest.get("event") == "JOB_STATUS" and latest.get("new_value") == "P")
            )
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
        doc_type = job.get("doc_type")
        if job.get("_home_group") == "waiting_sr":
            current_status = "Awaiting Supporting Service"
        elif job.get("status") == "C":
            current_status = "Awaiting Requester Acceptance"
        elif job.get("status") == "O":
            current_status = "In Progress"
        elif doc_type == "WO" and not job.get("stock_checked"):
            current_status = "Awaiting Stock Check"
        elif doc_type == "WO" and _is_suspended(job):
            current_status = "Pending"
        else:
            current_status = "Ready for Execution" if doc_type == "WO" else "Issued — Awaiting Execution"

        equip = job.get("equip") or db.equipment_label(
            job.get("tag_no"), job.get("equipment_name"), job.get("location")
        ) or "—"
        description = job.get("description") or ""
        priority = job.get("priority") or "—"
        notes = job.get("remarks") or job.get("notes") or ""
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

        if job.get("status") == "C" and not job.get("accepted_date") and not job.get("auto_closed_at"):
            attention_status = "Awaiting Requester Acceptance"
            state_start = _event_date(history, "JOB_COMPLETED") or job.get("completed_at") or job.get("end_date")
        elif latest and latest.get("event") == "JOB_RETURNED":
            attention_status = "Returned by Requester"
            state_start = latest.get("ts")
            attention_notes = latest.get("note") or notes
        elif job.get("status") == "P" and not job.get("stock_checked"):
            attention_status = "Awaiting Stock Check"
            state_start = _event_date(history, "WO_ISSUED") or job.get("doc_date")
        elif job.get("status") == "P" and job.get("stock_checked") and not _is_suspended(job):
            attention_status = "Ready — Not Started"
            state_start = _event_date(history, "WO_INSPECTED") or job.get("doc_date")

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
