"""Planning page for external maintenance request registration and follow-up."""


def render_other_work_request(*, st, db, role, issue_work_request):
    """Planning registers paper requests and records external completion decisions."""
    st.subheader("External Work")
    st.caption(
        "Register paper requests received from departments outside the system. "
        "Planning communicates with the requester outside CMMS and records the outcome here."
    )
    requests = db.query(
        "SELECT * FROM work_requests WHERE requesting_dept='OTH' "
        "ORDER BY doc_date DESC, doc_no DESC"
    )
    total = len(requests)
    pending = sum(row.get("status") in ("NEW", "STUDY") for row in requests)
    active = sum(row.get("status") in ("CONVERTED", "SERVICE") for row in requests)
    awaiting = db.query(
        "SELECT COUNT(*) AS n FROM jobs j JOIN work_requests w ON w.doc_no=j.wr_no "
        "WHERE w.requesting_dept='OTH' AND j.doc_type='WO' AND j.status='C' "
        "AND j.accepted_date IS NULL AND j.auto_closed_at IS NULL"
    )[0]["n"]
    accepted = db.query(
        "SELECT COUNT(*) AS n FROM jobs j JOIN work_requests w ON w.doc_no=j.wr_no "
        "WHERE w.requesting_dept='OTH' AND j.accepted_date IS NOT NULL"
    )[0]["n"]
    cards = st.columns(5)
    for col, label, value in zip(
        cards,
        ("Total Requests", "New / Under Review", "Converted / In Progress",
         "Completed — Awaiting Planning", "Accepted"),
        (total, pending, active, awaiting, accepted),
    ):
        with col:
            col.metric(label, value)

    if st.button("Register External Request", type="primary", key="issue_external_wr"):
        issue_work_request(external=True)

    if not requests:
        st.info("No external requests have been registered.")
        return

    rows = []
    for request in requests:
        jobs, services = db.wr_children(request["doc_no"])
        rows.append({
            "Request No.": request["doc_no"],
            "Paper Request No.": request.get("paper_request_no") or "—",
            "Paper Date": request.get("paper_request_date") or "—",
            "Requesting Entity": request.get("requesting_entity") or "—",
            "Description": request.get("description") or "—",
            "Work Orders": ", ".join(job["doc_no"] for job in jobs) or "—",
            "Status": db.WR_STATUS.get(request.get("status"), request.get("status")),
            "_doc_no": request["doc_no"],
        })
    st.markdown("### External Request Register")
    st.dataframe(
        [{key: value for key, value in row.items() if not key.startswith("_")}
         for row in rows],
        hide_index=True, use_container_width=True,
    )

    options = [row["doc_no"] for row in requests]
    selected_no = st.selectbox("Select External Request", options,
                               format_func=lambda no: next(
                                   (f"{no} — {r.get('requesting_entity') or ''}" for r in requests
                                    if r["doc_no"] == no), no))
    selected = next(row for row in requests if row["doc_no"] == selected_no)
    st.markdown("### Request Details")
    details = st.columns(3)
    details[0].caption("Paper Request Number")
    details[0].write(selected.get("paper_request_no") or "—")
    details[1].caption("Paper Request Date")
    details[1].write(selected.get("paper_request_date") or "—")
    details[2].caption("Requesting Entity")
    details[2].write(selected.get("requesting_entity") or "—")
    st.write(selected.get("description") or "—")

    jobs, services = db.wr_children(selected_no)
    if jobs:
        st.markdown("### Related Work Orders")
        st.dataframe([{
            "Work Order": job["doc_no"],
            "Executing Department": db.dept_en(job.get("exec_dept")),
            "Status": db.JOB_STATUS.get(job.get("status"), job.get("status")),
            "Progress %": 100 if job.get("status") == "C" else job.get("progress") or 0,
            "Acceptance": (
                "Accepted" if job.get("accepted_date") else
                "Awaiting Planning" if job.get("status") == "C" else
                "In progress"
            ),
        } for job in jobs], hide_index=True, use_container_width=True)
        pending_jobs = [
            job for job in jobs
            if job.get("status") == "C"
            and not job.get("accepted_date")
            and not job.get("auto_closed_at")
        ]
        if pending_jobs:
            st.markdown("### Planning Decision")
            target = st.selectbox(
                "Completed Work Order",
                [job["doc_no"] for job in pending_jobs],
                key=f"external_accept_job_{selected_no}",
            )
            st.caption(
                "Record the result of Planning's communication with the requesting entity. "
                "This communication takes place outside the system."
            )
            note = st.text_area(
                "Communication result / return reason *",
                key=f"external_accept_note_{target}",
                height=90,
            )
            accept_col, return_col = st.columns(2)
            if accept_col.button("Record Acceptance", type="primary",
                                 key=f"external_accept_{target}"):
                try:
                    db.accept_job(target, role, True, note)
                    st.success(f"Acceptance recorded for {target}.")
                    st.rerun()
                except ValueError as error:
                    st.error(str(error))
            if return_col.button("Return to Maintenance", key=f"external_return_{target}"):
                try:
                    db.accept_job(target, role, False, note)
                    st.success(f"{target} returned to Maintenance.")
                    st.rerun()
                except ValueError as error:
                    st.error(str(error))
    else:
        st.info("No Work Orders have been issued for this external request yet.")

    if services:
        st.markdown("### Related Service Requests")
        st.dataframe([{
            "Service Request": item["doc_no"],
            "Service Type": db.SERVICE_TYPES.get(item.get("service_type"), item.get("service_type")),
            "Status": item.get("status"),
            "Executor": item.get("executor") or "—",
        } for item in services], hide_index=True, use_container_width=True)
