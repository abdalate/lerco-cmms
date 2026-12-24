"""Requester-facing My Requests page for Work Requests and Job Cards."""


def render_my_requests(
    *,
    st, db, ROLE, MAINT, dlg_wr, dlg_jc, ex_label,
    apply_table_controls, _h, record_browser,
    _render_my_request_record, stepper, rerun_current_page,
    show_timeline, _sent_reports, read_only=False,
):
    items = db.my_items(ROLE)
    is_maint = ROLE in MAINT
    h = st.columns([6, 2, 2])
    h[0].subheader(f"Requests — {db.dept_label(ROLE)}")
    if not read_only:
        if h[1].button("➕ Work Request / Assistance", type="primary"):
            dlg_wr()
        if ROLE in db.dept_codes("PRODUCTION") and h[2].button("⚡ Job Card"):
            dlg_jc()

    rows = [dict(
        item,
        kind_ar="Job Card" if item["kind"] == "JC" else "Work Request",
        equip=db.equipment_label(item["tag_no"], item["equipment_name"], item["location"]),
        ex=ex_label(item["exec_dept"], True),
    ) for item in items]
    if not rows:
        st.info("No requests have been submitted.")
        return

    stage_options = list(range(len(db.STEP_NAMES)))
    stage_labels = {index: label for index, label in enumerate(db.STEP_NAMES)}
    kind_options = ["WR", "JC"]
    kind_labels = {"WR": "Work Request", "JC": "Job Card"}
    executor_options = sorted({row["exec_dept"] for row in rows if row.get("exec_dept")})
    executor_labels = {code: db.dept_en(code) for code in executor_options}

    filtered = apply_table_controls(
        st, rows,
        {"doc_no": "No.", "doc_date": "Date", "equip": "Equipment",
         "description": "Description", "stage": "Stage", "progress": "Progress %",
         "ex": "Executor", "notes": "Notes"},
        key=f"my_requests_{ROLE}",
        filters=[
            {
                "key": "stage", "label": "Request Stage", "field": "step",
                "inline": True, "width": 1.7, "options": stage_options,
                "default": "All",
                "format_func": lambda value: stage_labels.get(value, value),
            },
            {
                "key": "kind", "label": "Document Type", "field": "kind",
                "options": kind_options,
                "format_func": lambda value: kind_labels.get(value, value),
            },
            {
                "key": "executor", "label": "Executing Department", "field": "exec_dept",
                "options": executor_options,
                "format_func": lambda value: executor_labels.get(value, value),
            },
        ],
        sort_options=["date_desc", "date_asc", "progress_asc", "progress_desc", "doc_asc"],
        default_sort="date_desc",
        date_key="doc_date",
        search_placeholder="Search request number, equipment, description...",
        show_sort=True,
    )
    if not filtered:
        return

    sel, detail = record_browser(
        filtered,
        {"doc_no": "No.", "doc_date": "Date", "equip": "Equipment",
         "description": "Description", "stage": "Stage", "progress": "Progress %",
         "ex": "Executor", "notes": "Notes"},
        f"my_{ROLE}_filtered", title="My Requests",
        height=_h(len(filtered), 480), progress="Progress %",
        filter_rows=False,
        details_expanded=read_only,
        panel_height=1350 if is_maint else 1100,
        table_height=1250 if is_maint else 1000,
    )
    if not sel:
        return

    # Load the selected source document and prepare references only.
    selected_is_wr = sel["kind"] == "WR"
    selected_record = None
    parent_request = None
    work_request_numbers = []
    work_order_numbers = []
    service_request_numbers = set()
    inspection_numbers = set()

    if selected_is_wr:
        wr_rows = db.query(
            "SELECT * FROM work_requests WHERE doc_no=?", (sel["doc_no"],)
        )
        selected_record = wr_rows[0] if wr_rows else None
        if selected_record:
            related_jobs = db.query(
                "SELECT * FROM jobs WHERE wr_no=? AND doc_type='WO' ORDER BY doc_no",
                (sel["doc_no"],)
            )
            related_srs = db.query(
                "SELECT doc_no FROM service_requests WHERE wr_no=? ORDER BY doc_no",
                (sel["doc_no"],)
            )
            work_order_numbers = [row["doc_no"] for row in related_jobs]
            service_request_numbers.update(row["doc_no"] for row in related_srs)

            # Include Service Requests and Inspections issued against child Work Orders.
            for related_job in related_jobs:
                job_srs = db.query(
                    "SELECT doc_no FROM service_requests WHERE job_no=? ORDER BY doc_no",
                    (related_job["doc_no"],)
                )
                service_request_numbers.update(row["doc_no"] for row in job_srs)
                inspection_numbers.update(
                    row["doc_no"] for row in db.tir_for_job(related_job)
                )
            inspection_numbers.update(
                row["doc_no"] for row in db.tir_children(sel["doc_no"])
            )
    else:
        selected_record = db.get_job(sel["doc_no"])
        if selected_record and selected_record.get("wr_no"):
            parent_rows = db.query(
                "SELECT * FROM work_requests WHERE doc_no=?",
                (selected_record["wr_no"],)
            )
            parent_request = parent_rows[0] if parent_rows else None
            work_request_numbers.append(selected_record["wr_no"])

        if selected_record:
            raised_requests = db.query(
                "SELECT * FROM work_requests WHERE src_jc=? ORDER BY doc_no",
                (selected_record["doc_no"],)
            )
            for raised_wr in raised_requests:
                work_request_numbers.append(raised_wr["doc_no"])
                raised_jobs, raised_srs = db.wr_children(raised_wr["doc_no"])
                work_order_numbers.extend(
                    job["doc_no"] for job in raised_jobs
                    if job.get("doc_type") == "WO"
                )
                service_request_numbers.update(
                    row["doc_no"] for row in raised_srs
                )
                inspection_numbers.update(
                    row["doc_no"] for row in db.tir_children(raised_wr["doc_no"])
                )
                for raised_job in raised_jobs:
                    job_srs = db.query(
                        "SELECT doc_no FROM service_requests WHERE job_no=? ORDER BY doc_no",
                        (raised_job["doc_no"],)
                    )
                    service_request_numbers.update(row["doc_no"] for row in job_srs)
                    inspection_numbers.update(
                        row["doc_no"] for row in db.tir_for_job(raised_job)
                    )

            service_request_numbers.update(
                row["doc_no"] for row in db.query(
                    "SELECT doc_no FROM service_requests WHERE job_no=? ORDER BY doc_no",
                    (selected_record["doc_no"],)
                )
            )
            inspection_numbers.update(
                row["doc_no"] for row in db.tir_for_job(selected_record)
            )

    work_request_numbers = list(dict.fromkeys(work_request_numbers))
    work_order_numbers = list(dict.fromkeys(work_order_numbers))
    service_request_numbers = sorted(service_request_numbers)
    inspection_numbers = sorted(inspection_numbers)

    with detail:
        with st.container(border=True):
            if not selected_record:
                st.warning("The selected document could not be loaded.")
                return

            # Document Header
            st.markdown("**Document Header**")
            header_cols = st.columns(3)
            header_values = (
                ("Document Number", selected_record.get("doc_no") or "—"),
                ("Issue Date", selected_record.get("doc_date") or "—"),
                ("Document Type", "Work Request" if selected_is_wr else "Job Card"),
            )
            for col, (label, value) in zip(header_cols, header_values):
                with col:
                    st.caption(label)
                    st.markdown(f"**{value}**")

            # Basic Information
            requesting_dept = (
                selected_record.get("requesting_dept")
                or (parent_request.get("requesting_dept") if parent_request else None)
            )
            requesting_entity = (
                selected_record.get("requesting_entity")
                or (parent_request.get("requesting_entity") if parent_request else None)
            )
            requester = (
                requesting_entity or db.dept_label(requesting_dept)
                if requesting_dept else requesting_entity or "—"
            )
            equipment = db.equipment_label(
                selected_record.get("tag_no"),
                selected_record.get("equipment_name"),
                selected_record.get("location"),
            ) or "—"
            st.markdown("**Basic Information**")
            basic_left, basic_right = st.columns(2)
            with basic_left:
                st.caption("Equipment")
                st.write(equipment)
                st.caption("Requesting Department / Entity")
                st.write(requester)
            with basic_right:
                st.caption("Executing Department")
                st.write(ex_label(selected_record.get("exec_dept"), True))
                st.caption("Cost Center")
                st.write(selected_record.get("cost_center") or "—")
            st.caption("Description")
            st.write(selected_record.get("description") or "—")

            with st.expander("Full Details", expanded=False):
                _render_my_request_record(
                    "Work Request Details" if selected_is_wr else "Job Card Details",
                    selected_record,
                )

            status_tab, documents_tab, timeline_tab = st.tabs(
                ["Status", "Related Documents", "Activity Timeline"]
            )

            with status_tab:
                st.markdown("**Current Status**")
                if selected_is_wr:
                    stepper(sel["step"])
                    status_col, progress_col = st.columns(2)
                    with status_col:
                        st.caption("Workflow Stage")
                        st.markdown(f"**{sel['stage']}**")
                    progress = max(0, min(100, int(sel.get("progress") or 0)))
                    with progress_col:
                        st.caption("Progress")
                        st.markdown(f"**{progress}%**")
                    st.progress(progress / 100)
                else:
                    st.caption("Job Card status")
                    _, jc_stage_label = db.job_stage(selected_record)
                    st.markdown(f"**{jc_stage_label}**")
                    if selected_record.get("close_note"):
                        st.caption("Production outcome")
                        st.write(selected_record["close_note"])
                    if selected_record.get("close_reason"):
                        st.caption("Legacy historical closure reason")
                        st.write(db.JC_CLOSE_REASONS.get(
                            selected_record["close_reason"], selected_record["close_reason"]
                        ))
                    if selected_record.get("status") != "C" and not read_only and ROLE == selected_record.get("requesting_dept"):
                        with st.form(f"close_jc_{selected_record['doc_no']}"):
                            outcome_note = st.text_area(
                                "Work outcome / remaining work (required)",
                                help="Record what was completed and what remains, if anything.",
                            )
                            if st.form_submit_button("Close Job Card", type="primary"):
                                try:
                                    db.close_job_card(selected_record["doc_no"], outcome_note, ROLE)
                                    rerun_current_page()
                                except ValueError as exc:
                                    st.error(str(exc))

                if selected_is_wr and selected_record.get("status") == "RETURNED":
                    st.warning("Planning returned this Work Request for correction: " +
                               (selected_record.get("reject_reason") or "No reason recorded."))
                    if not read_only and ROLE == selected_record.get("requesting_dept"):
                        st.markdown("**Edit and Resubmit Work Request**")
                        with st.form("edit_returned_wr_" + sel["doc_no"], border=False):
                            c1, c2 = st.columns(2)
                            exec_options = [""] + [dept for dept in MAINT if dept != ROLE]
                            exec_dept = c1.selectbox(
                                "Executing Department",
                                options=exec_options,
                                index=exec_options.index(selected_record.get("exec_dept") or "")
                                if (selected_record.get("exec_dept") or "") in exec_options else 0,
                                format_func=lambda value: "Not specified" if not value else db.dept_label(value),
                            )
                            priority_options = list(db.PRIORITY)
                            priority = c2.selectbox(
                                "Priority", priority_options,
                                index=priority_options.index(selected_record.get("priority"))
                                if selected_record.get("priority") in priority_options else 0,
                                format_func=lambda value: db.PRIORITY[value],
                            )
                            tag_no = st.text_input("Equipment Tag", value=selected_record.get("tag_no") or "")
                            equipment_name = st.text_input("Equipment Name", value=selected_record.get("equipment_name") or "")
                            location = st.text_input("Location", value=selected_record.get("location") or "")
                            description = st.text_area("Work Description", value=selected_record.get("description") or "")
                            need = st.text_input(
                                "Required Work / Assistance",
                                value=selected_record.get("need") or "",
                            )
                            contact = st.text_input("Contact", value=selected_record.get("contact") or "")
                            cost_center = st.text_input("Cost Center", value=selected_record.get("cost_center") or "")
                            materials = st.text_area("Materials", value=selected_record.get("materials") or "")
                            special_equip = st.text_area("Special Equipment", value=selected_record.get("special_equip") or "")
                            notes = st.text_area("Notes", value=selected_record.get("notes") or "")
                            update_data = {
                                "exec_dept": exec_dept, "priority": priority,
                                "tag_no": tag_no, "equipment_name": equipment_name,
                                "location": location, "description": description,
                                "need": need or None, "contact": contact,
                                "cost_center": cost_center, "materials": materials,
                                "special_equip": special_equip, "notes": notes,
                            }
                            if selected_record.get("requesting_dept") == "OTH":
                                update_data["requesting_entity"] = st.text_input(
                                    "Requesting Entity", value=selected_record.get("requesting_entity") or ""
                                )
                                update_data["legacy_no"] = st.text_input(
                                    "Paper Request Number", value=selected_record.get("legacy_no") or ""
                                )
                                update_data["paper_request_date"] = st.text_input(
                                    "Paper Request Date (YYYY-MM-DD)",
                                    value=selected_record.get("paper_request_date") or "",
                                )
                            if st.form_submit_button("Save Changes and Resubmit", type="primary"):
                                try:
                                    db.update_returned_wr(sel["doc_no"], update_data, ROLE)
                                    rerun_current_page()
                                except ValueError as exc:
                                    st.error(str(exc))
                        st.markdown("**Cancel Request**")
                        cancel_reason = st.text_input(
                            "Cancellation reason (required)",
                            key="cancel_returned_wr_reason_" + sel["doc_no"],
                        )
                        if st.button("Cancel Work Request", key="cancel_returned_wr_" + sel["doc_no"]):
                            try:
                                db.cancel_returned_wr(sel["doc_no"], ROLE, cancel_reason)
                                rerun_current_page()
                            except ValueError as exc:
                                st.error(str(exc))

                # Services linked to Inspection preparation requirements are
                # accepted only by Inspection, not by the parent Work Request requester.
                inspection_sr_numbers = set()
                inspection_rows = db.query(
                    "SELECT reqs_json FROM inspection_reports WHERE wr_no=?",
                    (sel["doc_no"],),
                )
                for inspection_row in inspection_rows:
                    for inspection_req in db._parse_reqs(dict(inspection_row)):
                        if inspection_req.get("doc_no"):
                            inspection_sr_numbers.add(inspection_req["doc_no"])

                if sel.get("awaiting_sr"):
                    for sr_no in sel["awaiting_sr"]:
                        if sr_no in inspection_sr_numbers:
                            st.info(
                                f"Service {sr_no} is linked to an Inspection requirement. "
                                "Inspection is responsible for accepting or returning this assistance."
                            )
                            continue
                        if read_only:
                            st.info(
                                f"Service {sr_no} completed — awaiting requester acceptance."
                            )
                        else:
                            st.success(
                                f"Service completed {sr_no} — Do you accept the completed service?"
                            )
                            sr_note = st.text_input(
                                "Reason (required when returning the service)",
                                key=f"sr_acc_{sr_no}",
                            )
                            sr_cols = st.columns(2)
                            if sr_cols[0].button(
                                "Accept Service", type="primary", key=f"sr_ok_{sr_no}"
                            ):
                                try:
                                    db.accept_sr(sr_no, ROLE, True)
                                    rerun_current_page()
                                except ValueError as exc:
                                    st.error(str(exc))
                            if sr_cols[1].button(
                                "Return Service", key=f"sr_back_{sr_no}"
                            ):
                                try:
                                    db.accept_sr(sr_no, ROLE, False, sr_note)
                                    rerun_current_page()
                                except ValueError as exc:
                                    st.error(str(exc))

                inspection_job_numbers = set()
                inspection_job_rows = db.query(
                    "SELECT reqs_json FROM inspection_reports WHERE wr_no=?",
                    (sel["doc_no"],),
                )
                for inspection_row in inspection_job_rows:
                    for inspection_req in db._parse_reqs(dict(inspection_row)):
                        if inspection_req.get("doc_no"):
                            inspection_job_numbers.add(inspection_req["doc_no"])

                for job_no in (sel.get("awaiting", []) if selected_is_wr else []):
                    if job_no in inspection_job_numbers:
                        st.info(
                            f"Work Order {job_no} is linked to an Inspection requirement. "
                            "Inspection is responsible for accepting or returning this work."
                        )
                        continue
                    if read_only:
                        st.info(
                            f"Work {job_no} completed — awaiting requester acceptance."
                        )
                    else:
                        st.success(
                            f"Work completed {job_no} — Do you accept the completed work?"
                        )
                        note = st.text_input(
                            "Note (required when returning to Maintenance)",
                            key=f"acc_{job_no}",
                        )
                        accept_col, return_col = st.columns(2)
                        if accept_col.button(
                            "✅ Confirm Acceptance", type="primary",
                            key=f"ok_{job_no}",
                        ):
                            db.accept_job(job_no, ROLE, True, note or None)
                            rerun_current_page()
                        if return_col.button(
                            "↩️ Return to Maintenance", key=f"back_{job_no}"
                        ):
                            try:
                                db.accept_job(job_no, ROLE, False, note)
                                rerun_current_page()
                            except ValueError as exc:
                                st.error(str(exc))

                # Inspection reports are dispatched by Planning, but the parent
                # Work Request remains open until its original requester closes it.
                if selected_is_wr and selected_record.get("accepted_date"):
                    accepted_by = selected_record.get("accepted_by") or ROLE
                    accepted_label = db.dept_label(accepted_by)
                    st.success(
                        f"Work Request closed by the requesting department on "
                        f"{selected_record['accepted_date']} ({accepted_label})."
                    )
                elif selected_is_wr and db.wr_ready_for_requester_close(sel["doc_no"]):
                    st.info(
                        "All related work is complete and the inspection report has been sent. "
                        "Review the report under Related Documents, then confirm closure of this Work Request."
                    )
                    if not read_only and st.button(
                        "✅ Confirm and Close Work Request",
                        type="primary",
                        key=f"wr_close_{sel['doc_no']}",
                    ):
                        try:
                            db.accept_wr(sel["doc_no"], ROLE)
                            rerun_current_page()
                        except ValueError as exc:
                            st.error(str(exc))

            with documents_tab:
                if work_request_numbers:
                    st.markdown("**Work Requests**")
                    st.write(" · ".join(work_request_numbers))
                if work_order_numbers:
                    st.markdown("**Work Orders**")
                    st.write(" · ".join(work_order_numbers))
                if service_request_numbers:
                    st.markdown("**Service Requests**")
                    st.write(" · ".join(service_request_numbers))
                if inspection_numbers:
                    st.markdown("**Inspection Requests**")
                    st.write(" · ".join(inspection_numbers))
                if not any((
                    work_request_numbers, work_order_numbers,
                    service_request_numbers, inspection_numbers,
                )):
                    st.caption("No related documents have been issued.")
                if selected_is_wr:
                    _sent_reports(sel["doc_no"])

            with timeline_tab:
                show_timeline(sel["doc_no"])

                # Keep each document's event history independent, but make the
                # related WO/SR/Inspection histories accessible from the parent WR.
                if selected_is_wr:
                    related_activity = (
                        [("Work Order", work_order_numbers)]
                        + [("Service Request", sorted(service_request_numbers))]
                        + [("Inspection Request", inspection_numbers)]
                    )
                    if any(numbers for _, numbers in related_activity):
                        st.markdown("**Related Documents Activity**")
                        for document_type, document_numbers in related_activity:
                            for document_no in document_numbers:
                                with st.expander(
                                    f"{document_type}: {document_no}",
                                    expanded=False,
                                ):
                                    show_timeline(document_no, height=300)


# ----------------------------------------------------------------------------
# التخطيط: الرئيسية + مراجعة الطلبات
