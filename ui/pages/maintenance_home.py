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
            "('JOB_RETURNED','JOB_PENDING','JOB_STATUS','JOB_STARTED','JOB_REOPENED','WO_INSPECTED') "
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

    # Build Needs Attention as a shared action/dependency queue:
    # actions owed by this department, and items currently waiting on others.
    def _setting_number(key, default):
        try:
            return max(0.0, float(db.get_setting(key)))
        except (TypeError, ValueError):
            return float(default)

    backlog_target_days = _setting_number("backlog_age_days", 14)
    suspension_target_days = _setting_number("suspension_alert_days", 14)
    acceptance_target_days = _setting_number("accept_target_days", 3)
    planning_response_target_hours = _setting_number("response_target_h", 24)
    now = datetime.now()

    def _elapsed_hours(value):
        if not value:
            return None
        try:
            moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            if moment.tzinfo:
                moment = moment.astimezone().replace(tzinfo=None)
            return max(0.0, (now - moment).total_seconds() / 3600)
        except (TypeError, ValueError):
            return None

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

    # 1. Open Work Orders assigned to this department.
    # Stock-check and ready-to-start items are raised only after the existing
    # backlog target; active suspensions are visible immediately and escalated
    # at the configured suspension threshold.
    supporting_jobs = [
        job for job in open_job_rows
        if job.get("_home_group") == "waiting_sr"
    ]
    supporting_by_job = {}
    if supporting_jobs:
        support_numbers = [job["doc_no"] for job in supporting_jobs]
        support_marks = ",".join("?" for _ in support_numbers)
        for support in db.query(
            "SELECT doc_no, job_no, executor, service_type, doc_date, remarks, notes "
            "FROM service_requests WHERE status!='C' "
            f"AND job_no IN ({support_marks}) ORDER BY doc_date, doc_no",
            tuple(support_numbers),
        ):
            supporting_by_job.setdefault(support.get("job_no"), []).append(support)

    for job in open_jobs:
        doc_no = job.get("doc_no")
        history = events_by_doc.get(doc_no, [])
        workflow_history = [
            event for event in history if event.get("event") != "WO_INSPECTED"
        ]
        latest = workflow_history[-1] if workflow_history else None
        age_days = int(job.get("age") or 0)
        notes = job.get("remarks") or job.get("notes") or ""

        if job.get("status") == "P" and not job.get("stock_checked"):
            if age_days >= backlog_target_days:
                _attention_item(
                    doc_no, "Work Order", job.get("equip"),
                    "Initial Stock Check Overdue",
                    f"{department_name} (Executing Department)",
                    age_days, job.get("priority"), notes,
                )
        elif (
            job.get("status") == "P"
            and job.get("stock_checked")
            and not _is_suspended(job)
        ):
            stock_checks = [event for event in history if event.get("event") == "WO_INSPECTED"]
            stock_checked_at = (
                stock_checks[-1].get("ts") if stock_checks else job.get("doc_date")
            )
            days_since_check = _days_between(stock_checked_at, today)
            if days_since_check is not None and days_since_check >= backlog_target_days:
                _attention_item(
                    doc_no, "Work Order", job.get("equip"),
                    "Ready for Execution — Not Started",
                    f"{department_name} (Executing Department)",
                    days_since_check, job.get("priority"), notes,
                )

        if _is_suspended(job):
            pending_events = [
                event for event in history
                if event.get("event") == "JOB_PENDING"
                or (event.get("event") == "JOB_STATUS" and event.get("new_value") == "P")
            ]
            pending_event = pending_events[-1] if pending_events else None
            pending_since = pending_event.get("ts") if pending_event else None
            suspended_days = _days_between(pending_since, today)
            reason = (
                "Long Suspended — Escalation"
                if suspended_days >= suspension_target_days
                else "Suspended — Follow-up Required"
            )
            _attention_item(
                doc_no, "Work Order", job.get("equip"), reason,
                "Not specified — see suspension notes",
                suspended_days, job.get("priority"),
                (pending_event.get("note") if pending_event else None) or notes,
            )

        if latest and latest.get("event") == "JOB_RETURNED" and job.get("status") == "O":
            _attention_item(
                doc_no, "Work Order", job.get("equip"),
                "Returned by Requester — Action Required",
                f"{department_name} (Executing Department)",
                _days_between(latest.get("ts"), today), job.get("priority"),
                latest.get("note") or notes,
            )
        elif latest and latest.get("event") == "JOB_REOPENED":
            _attention_item(
                doc_no, "Work Order", job.get("equip"),
                "Reopened — Review Required",
                f"{department_name} (Executing Department)",
                _days_between(latest.get("ts"), today), job.get("priority"), notes,
            )

        # A linked open Service Request means the Work Order is dependent on
        # another executor; name that executor rather than attributing the wait
        # to the maintenance department.
        linked_support = supporting_by_job.get(doc_no, [])
        if job.get("_home_group") == "waiting_sr" and linked_support:
            executors = sorted({
                str(item.get("executor") or "Supporting Service Executor").strip()
                for item in linked_support
            })
            support_notes = " | ".join(
                f"{item.get('doc_no')}: {item.get('remarks') or item.get('notes') or item.get('service_type') or 'Open'}"
                for item in linked_support
            )
            support_age = max(
                (_days_between(item.get("doc_date"), today) for item in linked_support),
                default=age_days,
            )
            _attention_item(
                doc_no, "Work Order", job.get("equip"),
                "Awaiting Supporting Service",
                " / ".join(executors), support_age, job.get("priority"),
                support_notes or notes,
            )

    # 2. Completed Work Orders that await requester acceptance. Include both
    # jobs executed by this department and jobs requested by this department.
    acceptance_candidates = db.query(
        "SELECT j.*, w.requesting_entity FROM jobs j "
        "LEFT JOIN work_requests w ON w.doc_no=j.wr_no "
        "WHERE j.doc_type='WO' AND j.status='C' "
        "AND j.accepted_date IS NULL AND j.auto_closed_at IS NULL "
        "AND (j.close_reason IS NULL OR j.close_reason='') "
        "AND (j.exec_dept=? OR j.requesting_dept=?) "
        "ORDER BY j.completed_at, j.doc_date, j.doc_no",
        (dept, dept),
    )
    for job in acceptance_candidates:
        completion_date = job.get("completed_at") or job.get("end_date")
        waiting_days = _days_between(completion_date, today)
        requester_code = job.get("requesting_dept")
        if requester_code == dept:
            waiting_on = f"{department_name} (Requester)"
        elif requester_code == "OTH":
            waiting_on = "Maintenance Planning (External Request)"
        else:
            waiting_on = db.dept_en(requester_code) or job.get("requesting_entity") or "Requesting Department"
        reason = "Awaiting Requester Acceptance"
        if waiting_days >= acceptance_target_days:
            reason += " — Overdue"
        equip = db.equipment_label(
            job.get("tag_no"), job.get("equipment_name"), job.get("location")
        ) or "—"
        _attention_item(
            job.get("doc_no"), "Work Order", equip, reason, waiting_on,
            waiting_days, job.get("priority"),
            job.get("remarks") or job.get("notes") or "",
        )

    # 3. Completed Work Orders with a close reason that requires Planning review.
    planning_review_rows = db.query(
        "SELECT * FROM jobs WHERE doc_type='WO' AND exec_dept=? AND status='C' "
        "AND close_reason IS NOT NULL AND close_reason!='' "
        "AND accepted_date IS NULL AND auto_closed_at IS NULL "
        "ORDER BY doc_date, doc_no",
        (dept,),
    )
    for job in planning_review_rows:
        equip = db.equipment_label(
            job.get("tag_no"), job.get("equipment_name"), job.get("location")
        ) or "—"
        _attention_item(
            job.get("doc_no"), "Work Order", equip,
            "Closed — Planning Review Required", "Maintenance Planning",
            _days_between(job.get("completed_at") or job.get("end_date"), today),
            job.get("priority"), job.get("close_reason") or job.get("remarks") or "",
        )

    # 4. A Work Request still in NEW status is escalated after the configured
    # Planning response target. The normal follow-up table continues to show it.
    new_wr_rows = db.query(
        "SELECT doc_no, submitted_at FROM work_requests "
        "WHERE requesting_dept=? AND status='NEW'",
        (dept,),
    )
    follow_up_by_wr = {
        row.get("doc_no"): row for row in work_request_rows
    }
    for request in new_wr_rows:
        elapsed = _elapsed_hours(request.get("submitted_at"))
        if elapsed is None or elapsed < planning_response_target_hours:
            continue
        wr = follow_up_by_wr.get(request.get("doc_no"), {})
        waited_days = max(1, int(elapsed // 24))
        _attention_item(
            request.get("doc_no"), "Work Request",
            wr.get("equip") or "—",
            "Awaiting Planning Response — Overdue",
            "Maintenance Planning", waited_days,
            wr.get("priority") or "—", wr.get("notes") or "",
        )

    # 5. Service Requests raised for this department: returned requests
    # wait on Planning, while completed requests wait on requester acceptance.
    service_follow_up = db.query(
        "SELECT sr.*, "
        "(SELECT e.ts FROM events e WHERE e.doc_no=sr.doc_no "
        "AND e.event='SR_COMPLETED' ORDER BY e.id DESC LIMIT 1) AS completed_at, "
        "(SELECT e.ts FROM events e WHERE e.doc_no=sr.doc_no "
        "AND e.event='SR_RETURNED' ORDER BY e.id DESC LIMIT 1) AS returned_at, "
        "(SELECT e.note FROM events e WHERE e.doc_no=sr.doc_no "
        "AND e.event='SR_RETURNED' ORDER BY e.id DESC LIMIT 1) AS return_note, "
        "(SELECT e.ts FROM events e WHERE e.doc_no=sr.doc_no "
        "AND e.event='SR_PENDING' ORDER BY e.id DESC LIMIT 1) AS pending_at, "
        "(SELECT e.note FROM events e WHERE e.doc_no=sr.doc_no "
        "AND e.event='SR_PENDING' ORDER BY e.id DESC LIMIT 1) AS pending_note "
        "FROM service_requests sr WHERE sr.requesting_dept=? "
        "AND (sr.status IN ('P','O') OR (sr.status='C' AND sr.accepted_date IS NULL)) "
        "ORDER BY sr.doc_date, sr.doc_no",
        (dept,),
    )
    for service in service_follow_up:
        equip = db.equipment_label(
            service.get("tag_no"), service.get("equipment_name"), service.get("location")
        ) or "—"
        if service.get("status") == "C" and not service.get("accepted_date"):
            waiting_days = _days_between(
                service.get("completed_at") or service.get("doc_date"), today
            )
            reason = "Service Completed — Awaiting Requester Acceptance"
            if waiting_days >= acceptance_target_days:
                reason += " — Overdue"
            _attention_item(
                service.get("doc_no"), "Service Request", equip,
                reason, f"{department_name} (Requester)", waiting_days,
                service.get("priority"), service.get("remarks") or service.get("notes") or "",
            )
        elif service.get("status") == "O" and service.get("returned_at"):
            _attention_item(
                service.get("doc_no"), "Service Request", equip,
                "Service Request Returned — Planning Action Required",
                "Maintenance Planning",
                _days_between(service.get("returned_at"), today),
                service.get("priority"),
                service.get("return_note") or service.get("remarks") or service.get("notes") or "",
            )
        elif service.get("status") == "P":
            pending_since = service.get("pending_at") or service.get("doc_date")
            _attention_item(
                service.get("doc_no"), "Service Request", equip,
                "Service Request Pending — Awaiting Executor",
                service.get("executor") or "Assigned Service Executor",
                _days_between(pending_since, today),
                service.get("priority"),
                service.get("pending_note") or service.get("remarks") or service.get("notes") or "",
            )

    # 6. Inspection stages and outstanding preparation documents.
    # Resolve the original WR so only its requester or an actual executor sees
    # the dependency. Preparation ownership comes from the linked document.
    wrs_by_reference = {
        request.get("reference"): request
        for request in (wr_model.get("work_requests_follow_up") or [])
    }
    inspection_target_days = _setting_number("insp_target_days", 10)
    dispatch_target_days = _setting_number("dispatch_target_days", 2)

    pending_preparation_docs = {
        req.get("doc_no")
        for inspection in (wr_model.get("open_inspections") or [])
        if inspection.get("stage") == "PREP"
        for req in (inspection.get("reqs") or [])
        if not req.get("done") and req.get("doc_no")
    }
    preparation_jobs = {}
    preparation_services = {}
    if pending_preparation_docs:
        prep_numbers = sorted(pending_preparation_docs)
        prep_marks = ",".join("?" for _ in prep_numbers)
        for row in db.query(
            f"SELECT doc_no, exec_dept FROM jobs WHERE doc_no IN ({prep_marks})",
            tuple(prep_numbers),
        ):
            preparation_jobs[row.get("doc_no")] = row
        for row in db.query(
            f"SELECT doc_no, executor FROM service_requests WHERE doc_no IN ({prep_marks})",
            tuple(prep_numbers),
        ):
            preparation_services[row.get("doc_no")] = row

    for inspection in (wr_model.get("open_inspections") or []):
        parent_wr = wrs_by_reference.get(inspection.get("work_request"))
        is_requester = bool(parent_wr and parent_wr.get("requesting_dept") == dept)
        stage = inspection.get("stage")
        elapsed_days = _days_between(
            inspection.get("studied_at") or inspection.get("date"), today
        )

        if stage == "ISSUE" and is_requester:
            reason = "Inspection Preparation Waiting on Planning"
            waiting_on = "Maintenance Planning"
            notes = inspection.get("notes") or inspection.get("description") or ""
        elif stage == "SEND" and is_requester:
            elapsed_days = _days_between(
                inspection.get("submitted_at") or inspection.get("date"), today
            )
            reason = "Inspection Report Awaiting Planning Dispatch"
            if elapsed_days >= dispatch_target_days:
                reason += " — Overdue"
            waiting_on = "Maintenance Planning"
            notes = inspection.get("notes") or inspection.get("description") or ""
        elif stage == "PREP":
            pending_reqs = [
                req for req in (inspection.get("reqs") or [])
                if not req.get("done") and req.get("doc_no")
            ]
            owners = set()
            relevant_to_department = is_requester
            req_notes = []
            for req in pending_reqs:
                doc_no = req.get("doc_no")
                job = preparation_jobs.get(doc_no)
                service = preparation_services.get(doc_no)
                if job:
                    owner_code = job.get("exec_dept")
                    owner = db.dept_en(owner_code) or owner_code or "Assigned Executor"
                    if owner_code == dept:
                        relevant_to_department = True
                elif service:
                    owner = service.get("executor") or "Assigned Service Executor"
                else:
                    owner = "Assigned Executor"
                owners.add(str(owner))
                req_notes.append(
                    f"{doc_no}: {req.get('state_ar') or req.get('detail') or req.get('kind_ar') or req.get('kind') or 'Preparation pending'}"
                )
            if not relevant_to_department:
                continue
            reason = "Inspection Preparation — Supporting Work Pending"
            waiting_on = " / ".join(sorted(owners)) or "Supporting Executor"
            notes = " | ".join(req_notes)
        elif stage in ("READY", "INSP") and is_requester:
            elapsed_days = _days_between(inspection.get("date"), today)
            if elapsed_days < inspection_target_days:
                continue
            reason = "Inspection Awaiting Inspection Department — Overdue"
            waiting_on = "Inspection Department"
            notes = inspection.get("notes") or inspection.get("description") or ""
        else:
            continue

        _attention_item(
            inspection.get("reference"), "Inspection",
            inspection.get("equipment") or (parent_wr or {}).get("equipment") or "—",
            reason, waiting_on, elapsed_days,
            inspection.get("priority") or (parent_wr or {}).get("priority") or "—",
            notes,
        )

    # 7. Inspection-based Work Requests that are complete and await explicit
    # closure by their original requesting department.
    for request in (wr_model.get("work_requests_follow_up") or []):
        if request.get("requesting_dept") != dept:
            continue
        action = str(request.get("action_required") or "")
        if request.get("status_key") == "awaiting_acceptance" and "close the Work Request" in action:
            _attention_item(
                request.get("reference"), "Work Request",
                request.get("equipment") or "—",
                "Inspection Report Awaiting Requester Closure",
                f"{department_name} (Requester)",
                request.get("age_days"), request.get("priority"),
                request.get("notes") or action,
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

    # Needs Attention occupies the full first row.
    _render_home_table(sections[0])

    # The two regular queues share the lower row. A lone non-empty table uses
    # the full page width instead of leaving an empty half-page.
    lower_sections = [section for section in sections[1:] if section[1]]
    if len(lower_sections) == 2:
        lower_columns = st.columns(2, gap="large")
        for section, container in zip(lower_sections, lower_columns):
            _render_home_table(section, container)
    elif len(lower_sections) == 1:
        _render_home_table(lower_sections[0])

    if not attention_rows and not open_rows and not work_request_rows:
        st.info("No current work orders or follow-up items for this department.")
