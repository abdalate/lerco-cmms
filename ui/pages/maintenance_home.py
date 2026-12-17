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
            "('JOB_RETURNED','JOB_PENDING','JOB_STATUS','JOB_STARTED','WO_INSPECTED') "
            "ORDER BY ts, id",
            tuple(doc_nos),
        )
        for event in events:
            events_by_doc.setdefault(event["doc_no"], []).append(event)

    def _is_suspended(job):
        history = events_by_doc.get(job.get("doc_no"), [])
        status_history = [
            event for event in history if event.get("event") != "WO_INSPECTED"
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

    # Needs Attention is limited to (1) WOs executed by this department and
    # (2) this department's own WRs that have exceeded the priority-based SLA.
    def _setting_number(key, default):
        try:
            return max(0.0, float(db.get_setting(key)))
        except (TypeError, ValueError):
            return float(default)

    acceptance_target_days = _setting_number("accept_target_days", 3)
    sla_settings = db.get_attention_sla_settings()
    now = datetime.now()

    def _parse_sla_timestamp(value):
        if not value:
            return None
        try:
            moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            if moment.tzinfo:
                moment = moment.astimezone().replace(tzinfo=None)
            return moment
        except (TypeError, ValueError):
            return None

    def _working_hours_between(start_value):
        start = _parse_sla_timestamp(start_value)
        if not start or start > now:
            return None
        day_types = db.query(
            "SELECT work_date, day_type FROM daily_workday_types "
            "WHERE work_date>=? AND work_date<=?",
            (start.date().isoformat(), today_iso),
        )
        by_day = {row["work_date"]: row["day_type"] for row in day_types}
        total_hours = 0.0
        current = start.date()
        while current <= today:
            if by_day.get(current.isoformat()) == "NORMAL":
                interval_start = max(start, datetime.combine(current, datetime.min.time()))
                next_day = date.fromordinal(current.toordinal() + 1)
                interval_end = min(now, datetime.combine(next_day, datetime.min.time()))
                if interval_end > interval_start:
                    total_hours += (interval_end - interval_start).total_seconds() / 3600
            current = date.fromordinal(current.toordinal() + 1)
        return total_hours

    def _working_days_between(start_value, end_day=today):
        start = _parse_sla_timestamp(start_value)
        if not start or start.date() > end_day:
            return 0
        classified = db.query(
            "SELECT work_date, day_type FROM daily_workday_types "
            "WHERE work_date>=? AND work_date<=?",
            (start.date().isoformat(), end_day.isoformat()),
        )
        by_day = {row["work_date"]: row["day_type"] for row in classified}
        count = 0
        current = start.date()
        while current <= end_day:
            if by_day.get(current.isoformat()) == "NORMAL":
                count += 1
            current = date.fromordinal(current.toordinal() + 1)
        return count

    attention_by_document = {}

    def _add_attention(item):
        key = (item.get("doc_type") or "Document", item.get("doc_no"))
        existing = attention_by_document.get(key)
        if existing is None:
            attention_by_document[key] = dict(item)
            return
        for field in ("reason", "waiting_on", "notes"):
            new_value = str(item.get(field) or "").strip()
            old_value = str(existing.get(field) or "").strip()
            if new_value and new_value not in old_value:
                existing[field] = " · ".join(value for value in (old_value, new_value) if value)
        existing["duration_days"] = max(
            int(existing.get("duration_days") or 0),
            int(item.get("duration_days") or 0),
        )

    def _attention_item(
        doc_no, doc_type, equip, reason, waiting_on, duration_days,
        priority="—", notes="",
    ):
        _add_attention({
            "doc_no": doc_no,
            "doc_type": doc_type,
            "equip": equip or "—",
            "reason": reason,
            "waiting_on": waiting_on or "Not specified",
            "duration_days": max(0, int(duration_days or 0)),
            "priority": priority or "—",
            "notes": notes or "",
        })

    department_name = db.dept_en(dept) or dept

    # Work Orders: only orders assigned to this department for execution.
    # A pending/suspended state by itself is not an attention condition.
    for job in open_jobs:
        if job.get("exec_dept") != dept:
            continue
        doc_no = job.get("doc_no")
        history = events_by_doc.get(doc_no, [])
        workflow_history = [
            event for event in history if event.get("event") != "WO_INSPECTED"
        ]
        latest = workflow_history[-1] if workflow_history else None
        age_days = int(job.get("age") or 0)
        notes = job.get("remarks") or job.get("notes") or ""

        # Initial stock check should be completed within one working day.
        if job.get("status") == "P" and not job.get("stock_checked"):
            elapsed_days = _working_days_between(job.get("doc_date"))
            if elapsed_days > 1:
                _attention_item(
                    doc_no, "Work Order", job.get("equip"),
                    "Initial Stock Check Overdue",
                    f"{department_name} (Executing Department)",
                    elapsed_days, job.get("priority"), notes,
                )

        # Once stock check passes, start execution within two working days.
        elif job.get("status") == "P" and job.get("stock_checked") and not _is_suspended(job):
            stock_checks = [event for event in history if event.get("event") == "WO_INSPECTED"]
            stock_checked_at = stock_checks[-1].get("ts") if stock_checks else job.get("doc_date")
            elapsed_days = _working_days_between(stock_checked_at)
            if elapsed_days > 2:
                _attention_item(
                    doc_no, "Work Order", job.get("equip"),
                    "Ready for Execution — Not Started",
                    f"{department_name} (Executing Department)",
                    elapsed_days, job.get("priority"), notes,
                )

        # Returned by requester requires action from the executing department.
        if latest and latest.get("event") == "JOB_RETURNED":
            _attention_item(
                doc_no, "Work Order", job.get("equip"),
                "Returned by Requester — Action Required",
                f"{department_name} (Executing Department)",
                _days_between(latest.get("ts"), today), job.get("priority"),
                latest.get("note") or notes,
            )

    # Completed WOs executed by this department and awaiting requester acceptance.
    acceptance_candidates = db.query(
        "SELECT j.*, w.requesting_entity FROM jobs j "
        "LEFT JOIN work_requests w ON w.doc_no=j.wr_no "
        "WHERE j.doc_type='WO' AND j.status='C' "
        "AND j.accepted_date IS NULL AND j.auto_closed_at IS NULL "
        "AND (j.close_reason IS NULL OR j.close_reason='') "
        "AND j.exec_dept=? "
        "ORDER BY j.completed_at, j.doc_date, j.doc_no",
        (dept,),
    )
    for job in acceptance_candidates:
        completion_date = job.get("completed_at") or job.get("end_date")
        waiting_days = _days_between(completion_date, today)
        if waiting_days < acceptance_target_days:
            continue
        requester_code = job.get("requesting_dept")
        waiting_on = (
            db.dept_en(requester_code) or job.get("requesting_entity")
            or "Requesting Department"
        )
        equip = db.equipment_label(
            job.get("tag_no"), job.get("equipment_name"), job.get("location")
        ) or "—"
        _attention_item(
            job.get("doc_no"), "Work Order", equip,
            "Awaiting Requester Acceptance — Overdue", waiting_on,
            waiting_days, job.get("priority"),
            job.get("remarks") or job.get("notes") or "",
        )

    # Own Work Requests: show only SLA breaches for the current Planning stage.
    # New = response clock; Under Review = processing clock. Converted requests
    # leave this WR SLA queue because their execution documents are tracked above.
    own_wr_details = db.query(
        "SELECT doc_no, submitted_at, reviewed_at, doc_date, created_at, priority, notes, "
        "description, tag_no, equipment_name, location "
        "FROM work_requests WHERE requesting_dept=? AND status IN ('NEW','STUDY')",
        (dept,),
    )
    wr_detail_by_no = {row.get("doc_no"): row for row in own_wr_details}
    for request in work_request_rows:
        wr_no = request.get("doc_no")
        source = wr_detail_by_no.get(wr_no)
        if not source:
            continue
        priority = str(source.get("priority") or "Normal").strip()
        priority_key = "Shutdown" if priority.lower() in ("shut down", "shutdown") else priority
        limits = sla_settings.get(priority_key) or sla_settings["Normal"]
        status = request.get("planning_status")
        if status == "New":
            start_time = source.get("submitted_at") or source.get("created_at") or source.get("doc_date")
            elapsed = _working_hours_between(start_time)
            limit = float(limits["response_hours"])
            if elapsed is None or elapsed <= limit:
                continue
            reason = "Planning Response Overdue"
            duration_days = int(elapsed // 24)
            waiting_on = "Maintenance Planning"
        elif status == "Under Review":
            start_time = source.get("reviewed_at") or source.get("submitted_at") or source.get("doc_date")
            elapsed = _working_hours_between(start_time)
            limit = float(limits["processing_hours"])
            if elapsed is None or elapsed <= limit:
                continue
            reason = "Planning Processing Overdue"
            duration_days = int(elapsed // 24)
            waiting_on = "Maintenance Planning"
        else:
            continue
        equip = db.equipment_label(
            source.get("tag_no"), source.get("equipment_name"), source.get("location")
        ) or request.get("equip") or "—"
        _attention_item(
            wr_no, "Work Request", equip, reason, waiting_on,
            duration_days, request.get("priority") or "—",
            request.get("notes") or source.get("notes") or source.get("description") or "",
        )

    attention_rows = list(attention_by_document.values())
    attention_rows.sort(key=lambda row: (
        _PRIORITY_ORDER.get(str(row.get("priority") or "").strip(), 5),
        -int(row.get("duration_days") or 0),
        str(row.get("doc_no") or ""),
    ))

    # The agreed Home layout has three tables: Needs Attention at full width,
    # then Open Work Orders and Work Requests Follow-up side by side.
    sections = [
        ("Needs Attention", attention_rows, {
            "doc_no": "Document No.", "equip": "Equipment",
            "reason": "Attention Reason", "waiting_on": "Waiting On",
            "duration_days": "Waiting Days", "priority": "Priority", "notes": "Notes",
        }),
        ("Open Work Orders", open_rows, {
            "doc_no": "WO No.", "equip": "Equipment", "description": "Description",
            "current_status": "Current Status", "progress": "Progress %",
            "age": "Age (Days)", "priority": "Priority", "notes": "Notes",
        }),
        ("Work Requests Follow-up", work_request_rows, {
            "doc_no": "WR No.", "equip": "Equipment", "description": "Description",
            "planning_status": "Planning Status", "priority": "Priority",
            "age_days": "Age (Days)", "notes": "Notes",
        }),
    ]

    def _render_home_table(section, container=None):
        title, rows, columns = section

        def _draw():
            st.subheader(title)
            if not rows:
                empty_messages = {
                    "Needs Attention": "No documents require attention today.",
                    "Open Work Orders": "No open work orders are assigned to this department.",
                    "Work Requests Follow-up": "No work requests are awaiting follow-up.",
                }
                st.info(empty_messages.get(title, "No records to display."))
                return
            # Home tables show at most 10 rows; larger queues scroll internally.
            visible_rows = min(len(rows), 10)
            show_df(rows, columns, height=table_height(visible_rows, 400), filter_rows=False)

        if container is None:
            _draw()
        else:
            with container:
                _draw()

    # Keep all three operational queues visible, including their empty states.
    # Needs Attention occupies the full first row.
    _render_home_table(sections[0])

    # The two regular queues always share the lower row.
    lower_columns = st.columns(2, gap="large")
    for section, container in zip(sections[1:], lower_columns):
        _render_home_table(section, container)
