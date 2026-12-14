"""Planning workspace for registering and following up external work requests."""


def _external_work_status(request, jobs, service_requests, inspections):
    """Summarize the full request chain without changing its underlying workflow."""
    request_status = request.get("status")
    if request_status == "REJECTED":
        return "Rejected"
    if request_status == "NEW":
        return "Pending Review"
    if request_status == "STUDY":
        return "Under Review"

    documents = list(jobs or []) + list(service_requests or [])
    inspections = list(inspections or [])
    if not documents and not inspections:
        return "Awaiting Documents"

    active = [item for item in documents if item.get("status") != "C"]
    active_inspections = [
        item for item in inspections
        if item.get("status") != "C" or not item.get("sent_at")
    ]
    if active or active_inspections:
        if any(item.get("status") == "O" for item in active):
            return "In Progress"
        if any(item.get("status") == "O" for item in active_inspections):
            return "Inspection in Progress"
        if any(item.get("status") == "C" and not item.get("sent_at")
               for item in active_inspections):
            return "Awaiting Report Dispatch"
        if any(item.get("status") == "P" for item in active_inspections):
            return "Awaiting Inspection"
        return "Awaiting Execution"

    awaiting_confirmation = any(
        item.get("status") == "C"
        and not item.get("accepted_date")
        and not item.get("auto_closed_at")
        for item in jobs or []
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
    st, db, ROLE, issue_work_request, dlg_wo, dlg_sr, dlg_tir, dlg_reject,
    fmt_status, fmt_prio, record_browser, table_height, show_df,
    show_timeline, rerun_current_page,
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
            "exec_dept_label": " + ".join(executors) if executors else "Not assigned",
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
    open_for_execution = sum(
        row["status_label"] in ("Awaiting Execution", "In Progress") for row in rows
    )
    metrics = [
        ("Total Requests", len(rows)),
        ("Pending Review", sum(s in ("Pending Review", "Under Review") for s in states)),
        ("Open for Execution", sum(
            s in ("Awaiting Execution", "In Progress", "Inspection in Progress",
                  "Awaiting Inspection", "Awaiting Report Dispatch")
            for s in states
        )),
        ("Awaiting Confirmation", states.count("Awaiting Planning Confirmation")),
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
        panel_height=900, table_height=800,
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
    inspections = db.query(
        "SELECT * FROM inspection_reports WHERE wr_no=? ORDER BY doc_no",
        (request["doc_no"],),
    )
    closed = db.is_wr_closed(request["doc_no"])

    with detail:
        st.markdown("### External Request Details")
        header_cols = st.columns(4)
        header_values = (
            ("Work Request", request.get("doc_no")),
            ("Paper Request No.", request.get("legacy_no")),
            ("Paper Request Date", request.get("paper_request_date")),
            ("Registered Date", request.get("doc_date")),
        )
        for col, (label, value) in zip(header_cols, header_values):
            with col:
                st.caption(label)
                st.markdown(f"**{value or '—'}**")

        identity_cols = st.columns(2)
        with identity_cols[0]:
            st.caption("Requesting Department")
            st.write(request.get("requesting_entity") or "—")
            st.caption("Equipment / Location")
            st.write(db.equipment_label(
                request.get("tag_no"), request.get("equipment_name"), request.get("location")
            ) or "—")
        with identity_cols[1]:
            st.caption("Executing Department")
            st.write(selected.get("exec_dept_label") or "Not assigned")
            st.caption("Priority")
            st.write(fmt_prio(request.get("priority")))
        st.caption("Work Description")
        st.write(request.get("description") or "—")
        if request.get("notes"):
            st.caption("Planning Notes")
            st.write(request["notes"])

        st.markdown("**Planning Actions**")
        if request.get("status") == "REJECTED":
            st.warning("This external request has been rejected.")
        elif closed:
            st.success("All related work documents have been accepted or administratively closed.")
        else:
            action_cols = st.columns(5)
            if request.get("status") == "NEW" and action_cols[0].button(
                "Start Review", key=f"external_review_{request['doc_no']}"
            ):
                try:
                    db.wr_review(request["doc_no"], "STUDY", ROLE)
                    rerun_current_page()
                except ValueError as exc:
                    st.error(str(exc))
            if action_cols[1].button(
                "Issue Work Order" if not jobs else "Additional Work Order",
                type="primary", key=f"external_wo_{request['doc_no']}"
            ):
                dlg_wo(request)
            if action_cols[2].button(
                "Issue Service Request" if not service_requests else "Additional Service",
                key=f"external_sr_{request['doc_no']}"
            ):
                dlg_sr(wr=request)
            if action_cols[3].button(
                "Inspection Request" if not inspections else "Additional Inspection",
                key=f"external_tir_{request['doc_no']}"
            ):
                dlg_tir(request)
            if request.get("status") in ("NEW", "STUDY") and action_cols[4].button(
                "Reject Request", key=f"external_reject_{request['doc_no']}"
            ):
                dlg_reject(request["doc_no"])

        st.markdown("**Related Work Orders**")
        if jobs:
            show_df(
                [{
                    "doc_no": job["doc_no"],
                    "exec_dept": db.dept_en(job.get("exec_dept")),
                    "status": fmt_status(job.get("status")),
                    "progress": 100 if job.get("status") == "C" else (job.get("progress") or 0),
                    "acceptance": (
                        "Accepted" if job.get("accepted_date")
                        else "Administratively closed" if job.get("auto_closed_at")
                        else "Awaiting Planning" if job.get("status") == "C"
                        else "—"
                    ),
                } for job in jobs],
                {"doc_no": "Work Order", "exec_dept": "Department", "status": "Status",
                 "progress": "Progress %", "acceptance": "Acceptance"}, 180,
            )
        else:
            st.caption("No Work Orders have been issued.")

        for job in jobs:
            if job.get("status") != "C" or job.get("accepted_date") or job.get("auto_closed_at"):
                continue
            st.warning(f"Work Order {job['doc_no']} is complete and awaiting confirmation from the requesting department.")
            return_reason = st.text_input(
                "Return reason (required only when returning to Maintenance)",
                key=f"external_wo_return_reason_{job['doc_no']}",
            )
            accept_col, return_col = st.columns(2)
            if accept_col.button("Confirm Work Order", type="primary",
                                 key=f"external_wo_accept_{job['doc_no']}"):
                try:
                    db.accept_job(job["doc_no"], ROLE, True)
                    rerun_current_page()
                except ValueError as exc:
                    st.error(str(exc))
            if return_col.button("Return Work Order to Maintenance",
                                 key=f"external_wo_return_{job['doc_no']}"):
                try:
                    db.accept_job(job["doc_no"], ROLE, False, return_reason)
                    rerun_current_page()
                except ValueError as exc:
                    st.error(str(exc))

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

        for service in service_requests:
            if service.get("status") != "C" or service.get("accepted_date"):
                continue
            st.warning(f"Service Request {service['doc_no']} is complete and awaiting confirmation from the requesting department.")
            return_reason = st.text_input(
                "Return reason (required only when returning the service)",
                key=f"external_sr_return_reason_{service['doc_no']}",
            )
            accept_col, return_col = st.columns(2)
            if accept_col.button("Confirm Service", type="primary",
                                 key=f"external_sr_accept_{service['doc_no']}"):
                try:
                    db.accept_sr(service["doc_no"], ROLE, True)
                    rerun_current_page()
                except ValueError as exc:
                    st.error(str(exc))
            if return_col.button("Return Service to Execution",
                                 key=f"external_sr_return_{service['doc_no']}"):
                try:
                    db.accept_sr(service["doc_no"], ROLE, False, return_reason)
                    rerun_current_page()
                except ValueError as exc:
                    st.error(str(exc))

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

        if closed:
            st.success("External work request completed.")
        st.markdown("**Activity Timeline**")
        show_timeline(request["doc_no"])
