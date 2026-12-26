"""Planning workspace for registering and following up external work requests."""

from services.work_order_state import (
    active_pending_event, active_pending_since, work_order_state,
)


def _attach_work_order_states(db, jobs):
    """Attach the shared WO state label to external-request execution records."""
    work_orders = [
        job for job in (jobs or [])
        if job.get("doc_type") == "WO" and job.get("doc_no")
    ]
    pending_numbers = [
        job["doc_no"] for job in work_orders if job.get("status") == "P"
    ]
    events_by_doc = {}
    for offset in range(0, len(pending_numbers), 400):
        chunk = pending_numbers[offset:offset + 400]
        marks = ",".join("?" for _ in chunk)
        for event in db.query(
            f"SELECT doc_no,ts,event,new_value FROM events WHERE doc_no IN ({marks}) "
            "AND event IN ('JOB_PENDING','WO_MATERIALS_UNAVAILABLE','JOB_STARTED',"
            "'JOB_REOPENED','JOB_STATUS') ORDER BY ts,id",
            tuple(chunk),
        ):
            events_by_doc.setdefault(event.get("doc_no"), []).append(event)
    try:
        threshold_days = float(db.get_setting("suspension_alert_days") or 14)
    except (TypeError, ValueError):
        threshold_days = 14.0
    for job in work_orders:
        history = events_by_doc.get(job.get("doc_no"), [])
        label, key = work_order_state(
            job, active_pending_since(history), active_pending_event(history),
            long_suspended_after_days=threshold_days,
        )
        job["status_label"] = label
        job["status_key"] = key
    return jobs


def _external_work_status(request, jobs, service_requests, inspections):
    """Summarize the full request chain without changing its underlying workflow."""
    request_status = request.get("status")
    if request_status == "REJECTED":
        return "Rejected"

    documents = list(jobs or []) + list(service_requests or [])
    inspections = list(inspections or [])
    if not documents and not inspections:
        return {
            "NEW": "Pending Review",
            "STUDY": "Under Review",
        }.get(request_status, "Awaiting Documents")

    active = [item for item in documents if item.get("status") != "C"]
    active_inspections = [
        item for item in inspections
        if item.get("status") != "C" or not item.get("sent_at")
    ]
    if active or active_inspections:
        active_wo_labels = {
            item.get("status_label") for item in active
            if item.get("doc_type") == "WO"
        }
        if any(item.get("status") == "O" for item in active):
            return "In Progress"
        if "Long Suspended" in active_wo_labels:
            return "Long Suspended"
        if "Suspended" in active_wo_labels:
            return "Suspended"
        if any(item.get("status") == "O" for item in active_inspections):
            return "Inspection in Progress"
        if any(item.get("status") == "C" and not item.get("sent_at")
               for item in active_inspections):
            return "Awaiting Report Dispatch"
        if any(item.get("status") == "P" for item in active_inspections):
            return "Awaiting Inspection"
        if active_wo_labels and active_wo_labels.issubset({"New", "Pending"}):
            return "Awaiting Execution"
        return "Awaiting Execution"

    if any(
        item.get("status_label") == "Needs Planning Review"
        for item in jobs or []
    ):
        return "Needs Planning Review"
    if any(
        item.get("status_label") == "Awaiting Acceptance"
        for item in jobs or []
    ):
        return "Awaiting Acceptance"

    awaiting_confirmation = any(
        item.get("status") == "C"
        and not item.get("accepted_date")
        and not item.get("auto_closed_at")
        for item in jobs or []
        if item.get("doc_type") != "WO"
    ) or any(
        item.get("status") == "C" and not item.get("accepted_date")
        for item in service_requests or []
    )
    if awaiting_confirmation:
        return "Awaiting Planning Confirmation"
    return "Completed"


def _external_work_progress(jobs, service_requests):
    """Return the mean completion percentage of all issued work documents."""
    documents = list(jobs or []) + list(service_requests or [])
    if not documents:
        return 0
    values = [
        100 if item.get("status") == "C"
        else max(0, min(100, int(item.get("progress") or 0)))
        for item in documents
    ]
    return round(sum(values) / len(values))


def render_other_work_request(
    *,
    st, db, ROLE, issue_work_request,
    fmt_status, fmt_prio, record_browser, table_height, show_df,
    show_timeline, rerun_current_page, _render_my_request_record, stepper,
):
    """Register external paper requests and follow them through Planning's workflow."""
    st.subheader("External Work")
    st.caption(
        "Register paper requests received from departments outside the system. "
        "Planning manages the request and follows the existing Work Order, Service Request, and Inspection workflows."
    )

    if st.button("➕ Register External Work Request", type="primary", key="issue_external_wr"):
        issue_work_request(external=True)

    requests = db.query(
        "SELECT * FROM work_requests WHERE requesting_dept='OTH' "
        "ORDER BY doc_date DESC, doc_no DESC"
    )
    rows = []
    for request in requests:
        jobs, service_requests = db.wr_children(request["doc_no"])
        _attach_work_order_states(db, jobs)
        inspections = db.query(
            "SELECT * FROM inspection_reports WHERE wr_no=? ORDER BY doc_no",
            (request["doc_no"],),
        )
        executors = sorted({
            db.dept_en(item.get("exec_dept"))
            for item in jobs if item.get("exec_dept")
        })
        rows.append({
            "doc_no": request["doc_no"],
            "legacy_no": request.get("legacy_no") or "—",
            "paper_request_date": request.get("paper_request_date") or "—",
            "requesting_entity": request.get("requesting_entity") or "—",
            "doc_date": request.get("doc_date") or "—",
            "exec_dept_label": (
                " + ".join(executors) if executors
                else db.dept_en(request.get("exec_dept")) or "Not assigned"
            ),
            "status_label": _external_work_status(request, jobs, service_requests, inspections),
            "progress": _external_work_progress(jobs, service_requests),
            "priority_label": fmt_prio(request.get("priority")),
            "inspection_count": len(inspections),
            "description": request.get("description") or "",
            "equipment": db.equipment_label(
                request.get("tag_no"), request.get("equipment_name"), request.get("location")
            ) or "—",
        })

    states = [row["status_label"] for row in rows]
    metrics = [
        ("Total Requests", len(rows)),
        ("Pending Review", sum(s in ("Pending Review", "Under Review") for s in states)),
        ("Open for Execution", sum(
            s in ("Awaiting Execution", "In Progress", "Suspended", "Long Suspended",
                  "Inspection in Progress", "Awaiting Inspection", "Awaiting Report Dispatch")
            for s in states
        )),
        ("Awaiting Acceptance", sum(
            s in ("Awaiting Acceptance", "Awaiting Planning Confirmation")
            for s in states
        )),
        ("Needs Planning Review", states.count("Needs Planning Review")),
        ("Completed", states.count("Completed")),
    ]
    metric_cols = st.columns(len(metrics))
    for col, (label, value) in zip(metric_cols, metrics):
        col.metric(label, value)

    if not rows:
        st.info("No external work requests have been registered.")
        return

    filter_cols = st.columns([1, 2, 2])
    status_choices = ["All"] + sorted(set(states))
    status_filter = filter_cols[0].selectbox(
        "Workflow Status", status_choices, key="external_wr_status_filter"
    )
    search_text = filter_cols[1].text_input(
        "Search", placeholder="Request number, paper number, department, description...",
        key="external_wr_search",
    ).strip().casefold()
    sort_choice = filter_cols[2].selectbox(
        "Sort", ["Newest first", "Oldest first", "Requester A–Z"],
        key="external_wr_sort",
    )

    filtered = [
        row for row in rows
        if (status_filter == "All" or row["status_label"] == status_filter)
        and (
            not search_text
            or any(search_text in str(row.get(field) or "").casefold() for field in (
                "doc_no", "legacy_no", "requesting_entity", "description", "equipment",
                "exec_dept_label",
            ))
        )
    ]
    if sort_choice == "Oldest first":
        filtered.sort(key=lambda row: (row["doc_date"], row["doc_no"]))
    elif sort_choice == "Requester A–Z":
        filtered.sort(key=lambda row: (row["requesting_entity"].casefold(), row["doc_no"]))
    else:
        filtered.sort(key=lambda row: (row["doc_date"], row["doc_no"]), reverse=True)

    if not filtered:
        st.info("No external requests match the selected filters.")
        return

    columns = {
        "doc_no": "Work Request",
        "legacy_no": "Paper Request No.",
        "paper_request_date": "Paper Date",
        "requesting_entity": "Requesting Department",
        "doc_date": "Registered Date",
        "exec_dept_label": "Executing Department",
        "status_label": "Status",
        "progress": "Progress %",
        "priority_label": "Priority",
    }
    selected, detail = record_browser(
        filtered, columns, "external_work_requests",
        title="External Work Request List",
        height=table_height(len(filtered), 500),
        progress="Progress %", filter_rows=False,
        panel_height=1100, table_height=1000,
    )
    if not selected:
        return

    request_rows = db.query(
        "SELECT * FROM work_requests WHERE doc_no=? AND requesting_dept='OTH'",
        (selected["doc_no"],),
    )
    if not request_rows:
        with detail:
            st.warning("The selected external request could not be loaded.")
        return

    request = request_rows[0]
    jobs, service_requests = db.wr_children(request["doc_no"])
    _attach_work_order_states(db, jobs)
    inspections = db.query(
        "SELECT * FROM inspection_reports WHERE wr_no=? ORDER BY doc_no",
        (request["doc_no"],),
    )
    closed = db.is_wr_closed(request["doc_no"])

    with detail:
        with st.container(border=True):
            # Keep the same detail-panel structure used by My Requests.

            # Document Header.
            st.markdown("**Document Header**")
            header_cols = st.columns(3)
            header_values = (
                ("Document Number", request.get("doc_no") or "—"),
                ("Issue Date", request.get("doc_date") or "—"),
                ("Document Type", "Work Request"),
            )
            for col, (label, value) in zip(header_cols, header_values):
                with col:
                    st.caption(label)
                    st.markdown(f"**{value}**")

            # Basic Information — same field order as My Requests, with paper references.
            st.markdown("**Basic Information**")
            basic_left, basic_right = st.columns(2)
            with basic_left:
                st.caption("Equipment")
                st.write(db.equipment_label(
                    request.get("tag_no"), request.get("equipment_name"), request.get("location")
                ) or "—")
                st.caption("Requesting Department / Entity")
                st.write(request.get("requesting_entity") or "—")
            with basic_right:
                st.caption("Executing Department")
                st.write(selected.get("exec_dept_label") or "Not assigned")
                st.caption("Paper Request Number")
                st.write(request.get("legacy_no") or "—")
            st.caption("Description")
            st.write(request.get("description") or "—")

            with st.expander("Full Details", expanded=False):
                _render_my_request_record("Work Request Details", request)
                st.markdown("**External Paper Request Details**")
                paper_cols = st.columns(2)
                with paper_cols[0]:
                    st.caption("Paper Request Number")
                    st.write(request.get("legacy_no") or "—")
                with paper_cols[1]:
                    st.caption("Paper Request Date")
                    st.write(request.get("paper_request_date") or "—")
                st.caption("Requesting Department / Entity")
                st.write(request.get("requesting_entity") or "—")
                st.caption("Planning Notes")
                st.write(request.get("notes") or "—")
                st.caption("Equipment Tag")
                st.write(request.get("tag_no") or "—")
                st.caption("Equipment Name")
                st.write(request.get("equipment_name") or "—")
                st.caption("Location")
                st.write(request.get("location") or "—")

            status_tab, documents_tab, timeline_tab = st.tabs(
                ["Status", "Related Documents", "Activity Timeline"]
            )

            with status_tab:
                st.markdown("**Current Status**")
                stage_info = db.my_items(request.get("requesting_dept") or "OTH", only=request["doc_no"])
                stage_no, stage_label = (
                    (stage_info[0]["step"], stage_info[0]["stage"])
                    if stage_info else db.wr_stage(request)
                )
                stepper(stage_no)
                status_col, progress_col = st.columns(2)
                with status_col:
                    st.caption("Workflow Stage")
                    st.markdown(f"**{stage_label or _external_work_status(request, jobs, service_requests, inspections)}**")
                with progress_col:
                    st.caption("Progress")
                    progress = _external_work_progress(jobs, service_requests)
                    st.markdown(f"**{progress}%**")
                st.progress(progress / 100)

                if closed:
                    st.success("External work request completed.")
                else:
                    st.caption("Planning confirms completion or returns the document after contacting the requesting department outside the system.")

                for job in jobs:
                    if job.get("status") != "C" or job.get("accepted_date") or job.get("auto_closed_at"):
                        continue
                    st.warning(
                        f"Work Order {job['doc_no']} is complete and awaiting Planning confirmation."
                    )
                    decision_note = st.text_area(
                        "Planning communication result / return reason *",
                        key=f"external_wo_decision_note_{job['doc_no']}",
                        height=80,
                    )
                    accept_col, return_col = st.columns(2)
                    if accept_col.button(
                        "Confirm Work Order", type="primary",
                        key=f"external_wo_accept_{job['doc_no']}",
                    ):
                        if not decision_note.strip():
                            st.error("Record the result of contacting the requesting department.")
                        else:
                            try:
                                db.accept_job(job["doc_no"], ROLE, True, decision_note.strip())
                                rerun_current_page()
                            except ValueError as exc:
                                st.error(str(exc))
                    if return_col.button(
                        "Return Work Order to Maintenance",
                        key=f"external_wo_return_{job['doc_no']}",
                    ):
                        try:
                            db.accept_job(job["doc_no"], ROLE, False, decision_note)
                            rerun_current_page()
                        except ValueError as exc:
                            st.error(str(exc))

                for service in service_requests:
                    if service.get("status") != "C" or service.get("accepted_date"):
                        continue
                    st.warning(
                        f"Service Request {service['doc_no']} is complete and awaiting Planning confirmation."
                    )
                    decision_note = st.text_area(
                        "Planning communication result / return reason *",
                        key=f"external_sr_decision_note_{service['doc_no']}",
                        height=80,
                    )
                    accept_col, return_col = st.columns(2)
                    if accept_col.button(
                        "Confirm Service", type="primary",
                        key=f"external_sr_accept_{service['doc_no']}",
                    ):
                        if not decision_note.strip():
                            st.error("Record the result of contacting the requesting department.")
                        else:
                            try:
                                db.accept_sr(service["doc_no"], ROLE, True, decision_note.strip())
                                rerun_current_page()
                            except ValueError as exc:
                                st.error(str(exc))
                    if return_col.button(
                        "Return Service to Execution",
                        key=f"external_sr_return_{service['doc_no']}",
                    ):
                        try:
                            db.accept_sr(service["doc_no"], ROLE, False, decision_note)
                            rerun_current_page()
                        except ValueError as exc:
                            st.error(str(exc))

            with documents_tab:
                st.markdown("**Related Work Orders**")
                if jobs:
                    show_df(
                        [{
                            "doc_no": job["doc_no"],
                            "exec_dept": db.dept_en(job.get("exec_dept")),
                            "status": job.get("status_label") or fmt_status(job.get("status")),
                            "progress": 100 if job.get("status") == "C" else (job.get("progress") or 0),
                            "acceptance": (
                                "Planning Review Required" if job.get("status_key") == "needs_planning_review"
                                else "Accepted" if job.get("accepted_date")
                                else "Administratively closed" if job.get("auto_closed_at")
                                else "Awaiting Acceptance" if job.get("status_key") == "awaiting_acceptance"
                                else "—"
                            ),
                        } for job in jobs],
                        {"doc_no": "Work Order", "exec_dept": "Department", "status": "Status",
                         "progress": "Progress %", "acceptance": "Acceptance"}, 180,
                    )
                else:
                    st.caption("No Work Orders have been issued.")

                st.markdown("**Related Service Requests**")
                if service_requests:
                    show_df(
                        [{
                            "doc_no": sr["doc_no"],
                            "service": db.SERVICE_TYPES.get(sr.get("service_type"), sr.get("service_type") or "—"),
                            "executor": sr.get("executor") or "—",
                            "status": fmt_status(sr.get("status")),
                            "progress": 100 if sr.get("status") == "C" else (sr.get("progress") or 0),
                            "acceptance": "Accepted" if sr.get("accepted_date")
                            else "Awaiting Planning" if sr.get("status") == "C" else "—",
                        } for sr in service_requests],
                        {"doc_no": "Service Request", "service": "Service Type",
                         "executor": "Executing Party", "status": "Status",
                         "progress": "Progress %", "acceptance": "Acceptance"}, 180,
                    )
                else:
                    st.caption("No Service Requests have been issued.")

                st.markdown("**Related Inspection Requests**")
                if inspections:
                    show_df(
                        [{
                            "doc_no": item["doc_no"],
                            "scope": item.get("scope") or "—",
                            "status": db.TIR_STATUS.get(item.get("status"), item.get("status") or "—"),
                            "due_date": item.get("due_date") or "—",
                            "sent_at": item.get("sent_at") or "Awaiting dispatch",
                        } for item in inspections],
                        {"doc_no": "Inspection Request", "scope": "Scope", "status": "Status",
                         "due_date": "Required By", "sent_at": "Sent to Requester"}, 180,
                    )
                else:
                    st.caption("No Inspection Requests have been issued.")

            with timeline_tab:
                show_timeline(request["doc_no"])
