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
    show_df, render_home_daily_workday_settings=None,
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
        dict(job)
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

    # 1. Open Work Orders — includes stock-check, ready, in-progress and suspended orders.
    open_rows = job_rows(open_jobs)
    open_table = []
    for job in open_rows:
        if job.get("status") == "O":
            current_status = "In Progress"
        elif not job.get("stock_checked"):
            current_status = "Awaiting Stock Check"
        else:
            current_status = "Suspended"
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
    cards_today = _sort_operational_rows(cards_today, "recorded_hours")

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
    attention_source = open_jobs
    if attention_source:
        doc_nos = [job["doc_no"] for job in attention_source]
        marks = ",".join("?" for _ in doc_nos)
        events = db.query(
            "SELECT doc_no, ts, event, note, new_value FROM events "
            f"WHERE doc_no IN ({marks}) AND event IN "
            "('JOB_RETURNED','JOB_PENDING','JOB_STATUS','JOB_STARTED','JOB_REOPENED') "
            "ORDER BY ts, id",
            tuple(doc_nos),
        )
        events_by_doc = {}
        for event in events:
            events_by_doc.setdefault(event["doc_no"], []).append(event)

        for job in open_rows:
            history = events_by_doc.get(job["doc_no"], [])
            latest = history[-1] if history else None
            reason = None
            since = None
            notes = job.get("notes") or ""

            if latest and latest.get("event") == "JOB_RETURNED" and job.get("status") == "O":
                reason = "Returned by Requester"
                since = str(latest.get("ts") or "")[:10]
                notes = latest.get("note") or job.get("remarks") or notes
            elif job.get("status") == "P" and job.get("stock_checked"):
                pending_events = [
                    event for event in history
                    if event.get("event") == "JOB_PENDING"
                    or (event.get("event") == "JOB_STATUS" and event.get("new_value") == "P")
                ]
                pending_event = pending_events[-1] if pending_events else None
                since = (
                    str(pending_event.get("ts") or "")[:10] if pending_event
                    else str(job.get("updated_at") or job.get("doc_date") or "")[:10]
                )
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

    rendered = 0
    for title, rows, columns in sections:
        if not rows:
            continue
        st.subheader(title)
        show_df(rows, columns, height=table_height(len(rows), 360))
        rendered += 1

    if not rendered:
        st.info("No current work orders, job cards, or follow-up items for this department.")
