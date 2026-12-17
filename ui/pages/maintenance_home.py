"""Home page for Mechanical, Electrical, and Instrumentation departments."""

from datetime import date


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


def render_maintenance_home(
    *, st, db, date, dept, render_kpi_cards, job_rows,
    apply_table_controls, record_browser, table_height, job_readonly,
    show_df, render_home_daily_workday_settings=None, planning_home_view_model=None,
):
    """Render read-only operational queues for the signed-in maintenance department."""
    today = date.today()
    today_iso = today.isoformat()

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
        for key in ("new", "ready", "waiting_sr", "in_progress")
        for job in overview[key]
        if job.get("doc_type") == "WO"
    ]
    awaiting_jobs = [
        dict(job) for job in overview["awaiting"]
        if job.get("doc_type") == "WO"
        and not job.get("accepted_date")
        and not job.get("auto_closed_at")
        and not job.get("close_reason")
    ]

    # Work Requests Follow-up shows only requests originally submitted by
    # the signed-in maintenance department, regardless of their execution assignment.
    wr_model = planning_home_view_model() if planning_home_view_model else {}
    work_request_rows = []
    for request in (wr_model.get("work_requests_follow_up") or []):
        if request.get("requesting_dept") != dept:
            continue
        work_request_rows.append({
            "doc_no": request.get("reference"),
            "equip": request.get("equipment") or "—",
            "description": request.get("description") or "",
            "planning_status": request.get("status") or "—",
            "priority": request.get("priority") or "—",
            "age_days": int(request.get("age_days") or 0),
            "notes": request.get("notes") or "",
        })

    # Read the latest relevant workflow events once; they distinguish a genuinely
    # suspended order from a ready order (both use the database's Pending status).
    events_by_doc = {}
    if open_jobs:
        doc_nos = [job["doc_no"] for job in open_jobs]
        marks = ",".join("?" for _ in doc_nos)
        events = db.query(
            "SELECT doc_no, ts, event, note, new_value FROM events "
            f"WHERE doc_no IN ({marks}) AND event IN "
            "('JOB_RETURNED','JOB_PENDING','JOB_STATUS','JOB_STARTED','JOB_REOPENED') "
            "ORDER BY ts, id",
            tuple(doc_nos),
        )
        for event in events:
            events_by_doc.setdefault(event["doc_no"], []).append(event)

    def _is_suspended(job):
        history = events_by_doc.get(job.get("doc_no"), [])
        latest = history[-1] if history else None
        return bool(
            job.get("status") == "P"
            and job.get("stock_checked")
            and latest
            and (
                latest.get("event") == "JOB_PENDING"
                or (latest.get("event") == "JOB_STATUS" and latest.get("new_value") == "P")
            )
        )

    # 1. Open Work Orders — includes stock-check, ready, in-progress and suspended orders.
    open_job_rows = job_rows(open_jobs)
    open_table = []
    for job in open_job_rows:
        if job.get("_home_group") == "waiting_sr":
            current_status = "Awaiting Supporting Service"
        elif job.get("status") == "O":
            current_status = "In Progress"
        elif not job.get("stock_checked"):
            current_status = "Awaiting Stock Check"
        elif _is_suspended(job):
            current_status = "Suspended"
        else:
            current_status = "Ready for Execution"
        open_table.append({
            "doc_no": job.get("doc_no"),
            "equip": job.get("equip"),
            "description": job.get("description"),
            "current_status": current_status,
            "progress": int(job.get("progress") or 0),
            "age": int(job.get("age") or 0),
            "priority": job.get("priority") or "—",
            "notes": job.get("remarks") or job.get("notes") or "",
        })
    open_rows = _sort_operational_rows(open_table, "age")

    # 2. Job Cards — only cards issued today, with hours recorded for today.
    jc_source = db.query(
        "SELECT j.*, COALESCE(SUM(l.spv_hours+l.tech_hours+l.ot_hours+l.cont_hours),0) "
        "AS recorded_hours FROM jobs j LEFT JOIN labor_log l "
        "ON l.job_no=j.doc_no AND l.work_date=? "
        "WHERE j.exec_dept=? AND j.doc_type='JC' AND j.doc_date=? "
        "GROUP BY j.doc_no ORDER BY j.doc_no",
        (today_iso, dept, today_iso),
    )
    jc_rows = job_rows(jc_source)
    cards_today = [{
        "doc_no": job.get("doc_no"),
        "equip": job.get("equip"),
        "description": job.get("description"),
        "category": job.get("category"),
        "work_date": job.get("doc_date"),
        "recorded_hours": round(float(job.get("recorded_hours") or 0), 1),
        "priority": job.get("priority") or "—",
    } for job in jc_rows]
    cards_today.sort(key=lambda row: (
        _PRIORITY_ORDER.get(str(row.get("priority") or "").strip(), 5),
        str(row.get("doc_no") or ""),
    ))

    # 3. Completed Work Orders waiting for requester acceptance.
    accepted_rows = job_rows(awaiting_jobs)
    awaiting_acceptance = []
    for job in accepted_rows:
        completion_date = job.get("end_date") or (
            str(job.get("completed_at") or "")[:10] or None
        )
        awaiting_acceptance.append({
            "doc_no": job.get("doc_no"),
            "equip": job.get("equip"),
            "description": job.get("description"),
            "completion_date": completion_date or "—",
            "progress": 100,
            "waiting_days": _days_between(completion_date, today),
            "notes": job.get("remarks") or job.get("notes") or "",
            "priority": job.get("priority") or "—",
        })
    awaiting_acceptance = _sort_operational_rows(awaiting_acceptance, "waiting_days")

    # 4. Needs Attention — requester returns, or continuous suspension for 14+ days.
    attention_rows = []
    for job in open_job_rows:
        history = events_by_doc.get(job["doc_no"], [])
        latest = history[-1] if history else None
        reason = None
        since = None
        notes = job.get("notes") or ""

        if latest and latest.get("event") == "JOB_RETURNED" and job.get("status") == "O":
            reason = "Returned by Requester"
            since = str(latest.get("ts") or "")[:10]
            notes = latest.get("note") or job.get("remarks") or notes
        elif _is_suspended(job):
            pending_events = [
                event for event in history
                if event.get("event") == "JOB_PENDING"
                or (event.get("event") == "JOB_STATUS" and event.get("new_value") == "P")
            ]
            pending_event = pending_events[-1] if pending_events else None
            since = str(pending_event.get("ts") or "")[:10] if pending_event else None
            duration = _days_between(since, today)
            if duration >= 14:
                reason = "Suspended for 14+ days"
                notes = job.get("remarks") or job.get("notes") or ""
        if reason:
            duration = _days_between(since, today)
            attention_rows.append({
                "doc_no": job.get("doc_no"),
                "equip": job.get("equip"),
                "reason": reason,
                "duration": duration,
                "priority": job.get("priority") or "—",
                "notes": notes,
            })
    attention_rows = _sort_operational_rows(attention_rows, "duration")

    # Render only non-empty tables; Home is a read-only operational view, not a transaction page.
    sections = [
        ("Work Requests Follow-up", work_request_rows, {
            "doc_no": "WR No.", "equip": "Equipment", "description": "Description",
            "planning_status": "Planning Status", "priority": "Priority",
            "age_days": "Age (Days)", "notes": "Notes",
        }),
        ("Open Work Orders", open_rows, {
            "doc_no": "WO No.", "equip": "Equipment", "description": "Description",
            "current_status": "Current Status", "progress": "Progress %",
            "age": "Age (Days)", "priority": "Priority", "notes": "Notes",
        }),
        ("Job Cards — Today", cards_today, {
            "doc_no": "JC No.", "equip": "Equipment", "description": "Description",
            "category": "Work Category", "work_date": "Work Date",
            "recorded_hours": "Recorded Hours", "priority": "Priority",
        }),
        ("Awaiting Requester Acceptance", awaiting_acceptance, {
            "doc_no": "WO No.", "equip": "Equipment", "description": "Description",
            "completion_date": "Completion Date", "progress": "Progress %",
            "waiting_days": "Waiting Days", "priority": "Priority", "notes": "Notes",
        }),
        ("Needs Attention", attention_rows, {
            "doc_no": "WO No.", "equip": "Equipment", "reason": "Reason",
            "duration": "Duration (Days)", "priority": "Priority", "notes": "Notes",
        }),
    ]

    def _render_home_table(section, container=None):
        title, rows, columns = section
        if not rows:
            return False

        def _draw():
            st.subheader(title)
            # Home tables show at most 10 rows; larger queues scroll internally.
            visible_rows = min(len(rows), 10)
            show_df(rows, columns, height=table_height(visible_rows, 400))

        if container is None:
            _draw()
        else:
            with container:
                _draw()
        return True

    # Two side-by-side tables per row; keep Needs Attention full-width at the bottom.
    rendered = 0
    top_columns = st.columns(2, gap="large")
    for section, container in zip(sections[:2], top_columns):
        rendered += int(_render_home_table(section, container))

    second_columns = st.columns(2, gap="large")
    for section, container in zip(sections[2:4], second_columns):
        rendered += int(_render_home_table(section, container))

    rendered += int(_render_home_table(sections[4]))

    if not rendered:
        st.info("No current work requests, work orders, job cards, or follow-up items for this department.")
