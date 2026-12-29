"""Planning Service Requests page.

The original page flow is retained; application dependencies are injected
explicitly by the app wrapper.
"""


def render_service_requests(
    *,
    st, db, ROLE, date, with_equip, fmt_prio, fmt_status, record_browser,
    _h, priority_badge, ltr, seg, show_df, show_timeline, rerun_current_page, _dept_user,
):
    st.subheader("Service Requests (SR)")
    st.caption("Planning issues Service Requests from reviewed Work Requests or to satisfy Inspection preparation requirements. "
               "Track execution, daily work hours and consumed materials here.")
    flt_col, sort_col = st.columns([2, 3], gap="medium")
    flt = flt_col.selectbox("View", ["Open", "All"], index=0, key="sr_flt")
    sr_sort = sort_col.selectbox(
        "Sort by", ["Date (newest first)", "Date (oldest first)", "Request No. (A–Z)"],
        key="sr_sort_order")
    rows = with_equip(db.query(
        "SELECT * FROM service_requests" +
        (" WHERE status!='C' OR accepted_date IS NULL" if flt == "Open" else "")
        + (" ORDER BY doc_date ASC, doc_no ASC" if sr_sort == "Date (oldest first)"
           else " ORDER BY doc_no ASC" if sr_sort == "Request No. (A–Z)"
           else " ORDER BY doc_date DESC, doc_no DESC")))
    for r in rows:
        r["service_ar"] = db.SERVICE_TYPES.get(r["service_type"], r["service_type"])
        r["priority"] = fmt_prio(r.get("priority"))
        if r["status"] == "C" and not r.get("accepted_date"):
            if r.get("requesting_dept") == "INSP":
                acceptance_owner = "Inspection"
            elif r.get("requesting_dept") == "OTH":
                acceptance_owner = "Planning"
            else:
                acceptance_owner = "Requester"
            r["status_ar"] = f"Awaiting {acceptance_owner} Acceptance"
        else:
            r["status_ar"] = fmt_status(r["status"])
    sel, detail = record_browser(rows, {"doc_no": "No.", "wr_no": "Work Request",
                                        "doc_date": "Date", "service_ar": "Service",
                                        "equip": "Equipment", "description": "Description",
                                        "status_ar": "Status", "progress": "Progress %",
                                        "executor": "Executing Party", "notes": "Notes"},
                                 f"sr_{flt}", title="Service Request List", height=_h(len(rows), 480),
                                 progress="Progress %",
                                 panel_height=1000, table_height=900)
    if sel:
        with detail:
            no = sel["doc_no"]
            closed = sel["status"] == "C"
            accepted = bool(sel.get("accepted_date"))
            inspection_links = db.sr_inspection_links(no)
            if inspection_links:
                acceptance_owner = "Inspection"
            elif sel.get("requesting_dept") == "OTH":
                acceptance_owner = "Planning"
            else:
                acceptance_owner = "Requester"
    
            # Document Header
            st.markdown("**Document Header**")
            header_cols = st.columns(3)
            header_values = (
                ("Document Number", no),
                ("Issue Date", sel.get("doc_date") or "—"),
                ("Document Type", "Service Request"),
            )
            for col, (label, value) in zip(header_cols, header_values):
                with col:
                    st.caption(label)
                    st.markdown(f"**{value}**")
    
            # Basic Information
            st.markdown("**Basic Information**")
            basic_left, basic_right = st.columns(2)
            with basic_left:
                st.caption("Service Type")
                st.write(sel.get("service_ar") or "—")
                st.caption("Equipment")
                st.write(sel.get("equip") or "—")
                st.caption("Requesting Department")
                st.write(db.dept_en(sel.get("requesting_dept")) or "—")
            with basic_right:
                st.caption("Executing Party")
                st.write(sel.get("executor") or "—")
                st.caption("Priority")
                st.markdown(priority_badge(sel.get("priority")), unsafe_allow_html=True)
                st.caption("Planned Period")
                st.write(f"{ltr(sel.get('from_date') or '—')} to {ltr(sel.get('to_date') or '—')}")
                st.caption("Estimated Hours")
                st.write(sel.get("est_hours") if sel.get("est_hours") is not None else "—")
            st.caption("Description")
            st.write(sel.get("description") or "—")
    
            with st.expander("Full Details", expanded=False):
                full_details = [
                    ("Service Request Number", no),
                    ("Issue Date", sel.get("doc_date")),
                    ("Work Request", sel.get("wr_no")),
                    ("Work Order", sel.get("job_no")),
                    ("Annual Plan Item", sel.get("plan_code")),
                    ("Service Type", sel.get("service_ar")),
                    ("Category", db.CATEGORY.get(sel.get("category"), sel.get("category"))
                     if sel.get("category") else None),
                    ("Requesting Department", db.dept_en(sel.get("requesting_dept"))
                     if sel.get("requesting_dept") else None),
                    ("Executing Party", sel.get("executor")),
                    ("Equipment Tag", sel.get("tag_no")),
                    ("Equipment Name", sel.get("equipment_name")),
                    ("Location", sel.get("location")),
                    ("Priority", sel.get("priority")),
                    ("Description", sel.get("description")),
                    ("From Date", sel.get("from_date")),
                    ("To Date", sel.get("to_date")),
                    ("Estimated Hours", sel.get("est_hours")),
                    ("Contact", sel.get("contact")),
                    ("Planning Note", sel.get("planning_note")),
                    ("Status Remarks", sel.get("remarks")),
                    ("Notes", sel.get("notes")),
                    ("Legacy Reference", sel.get("legacy_no")),
                    ("Created At", sel.get("created_at")),
                ]
                for start_index in range(0, len(full_details), 2):
                    cols = st.columns(2)
                    for col, (label, value) in zip(cols, full_details[start_index:start_index + 2]):
                        with col:
                            st.caption(label)
                            st.write(value if value not in (None, "") else "—")
    
            status_tab, hours_tab, materials_tab, documents_tab, timeline_tab = st.tabs(
                ["Status", "Work Hours", "Inventory & Materials",
                 "Related Documents", "Activity Timeline"]
            )
    
            with status_tab:
                st.markdown("**Current Status**")
                status_label = (
                    f"Awaiting {acceptance_owner} Acceptance"
                    if closed and not accepted else fmt_status(sel.get("status"))
                )
                status_col, progress_col = st.columns(2)
                with status_col:
                    st.caption("Service Request Status")
                    st.markdown(f"**{status_label}**")
                progress_value = max(0, min(100, int(sel.get("progress") or 0)))
                with progress_col:
                    st.caption("Completion")
                    st.markdown(f"**{progress_value}%**")
                st.progress(progress_value / 100)
    
                if closed and not accepted:
                    st.warning(f"Service completed — awaiting acceptance by {acceptance_owner}.")
                elif closed and accepted:
                    st.success(
                        f"Service accepted by {db.dept_en(sel.get('accepted_by')) or sel.get('accepted_by')} "
                        f"on {sel.get('accepted_date')}."
                    )
                elif not closed:
                    ns = seg("Status", list(db.STATUS), f"srs_{no}",
                             fmt_status, default=sel["status"])
                    progress = st.slider(
                        "Completion Percentage", 0, 99,
                        min(99, int(sel.get("progress") or 0)),
                        key=f"sr_progress_{no}"
                    )
                    reason = st.text_input(
                        "Notes / Reason (required for Pending or completion without hours)",
                        value=sel.get("remarks") or "", key=f"sr_reason_{no}"
                    )
                    delay_evaluation = None
                    if ns == "C":
                        delay_evaluation = st.radio(
                            "Service Delivery Evaluation",
                            ["Service Delivered on Time", "Service Delayed"],
                            horizontal=True, key=f"sr_delay_{no}"
                        )
                    if st.button("Update Status and Progress", type="primary", key=f"srb_{no}"):
                        try:
                            db.set_sr_status(no, ns, remarks=reason or None,
                                             actor=ROLE, progress=progress,
                                             delay_evaluation=delay_evaluation)
                            rerun_current_page()
                        except ValueError as e:
                            st.error(str(e))
                if sel.get("remarks"):
                    st.caption("Recorded Remarks")
                    st.write(sel.get("remarks"))
    
            with hours_tab:
                if not closed:
                    st.caption("Recording hours for the same date replaces the previous entry.")
                    with st.form(f"srh_{no}", border=False):
                        a_, b_, c_ = st.columns(3)
                        wd = a_.date_input("Work Date", date.today())
                        wk = b_.number_input("Number of Workers", min_value=0, step=1)
                        hr_ = c_.number_input("Total Hours", min_value=0.0, step=0.5)
                        note = st.text_input("Note")
                        if st.form_submit_button("Save Daily Hours", type="primary"):
                            try:
                                db.set_sr_daily_hours(no, wd, wk, hr_, note or None,
                                                       actor=_dept_user["display_name"], actor_dept=ROLE)
                                st.session_state["_flash"] = "Service hours recorded"
                                rerun_current_page()
                            except ValueError as e:
                                st.error(str(e))
                hrs_rows = db.query(
                    "SELECT work_date, workers, hours, note FROM sr_labor_log "
                    "WHERE sr_no=? ORDER BY work_date DESC", (no,)
                )
                if hrs_rows:
                    st.metric("Total Hours", f"{sum(r_['hours'] or 0 for r_ in hrs_rows):g}")
                show_df(hrs_rows, {"work_date": "Date", "workers": "Workers",
                                   "hours": "Hours", "note": "Note"}, 170)
    
            with materials_tab:
                if not closed:
                    with st.form(f"srm_{no}", border=False):
                        a_, b_, c_ = st.columns([1, 3, 1])
                        stock = a_.text_input("Stock No.")
                        desc = b_.text_input("Description *")
                        unit = c_.text_input("Unit")
                        d_, e_ = st.columns(2)
                        q = d_.number_input("Quantity", min_value=0.0, step=1.0)
                        rt = e_.number_input("Returned", min_value=0.0, step=1.0)
                        if st.form_submit_button("Add Material", type="primary"):
                            try:
                                db.add_sr_material(no, stock, desc, unit, q, rt,
                                                   actor=ROLE)
                                st.session_state["_flash"] = "Material added"
                                rerun_current_page()
                            except ValueError as e:
                                st.error(str(e))
                show_df(
                    db.query("SELECT * FROM sr_materials WHERE sr_no=?", (no,)),
                    {"stock_no": "Stock No.", "description": "Description", "unit": "Unit",
                     "qty": "Quantity", "returned": "Returned"}, 170
                )
    
            with documents_tab:
                related_documents = [
                    ("Work Requests", sel.get("wr_no")),
                    ("Work Orders", sel.get("job_no")),
                    ("Annual Plan Items", sel.get("plan_code")),
                ]
                displayed = False
                for label, value in related_documents:
                    if value:
                        st.markdown(f"**{label}**")
                        st.write(value)
                        displayed = True
                if inspection_links:
                    st.markdown("**Inspection Requests**")
                    for link in inspection_links:
                        st.write(link["tir_no"])
                    st.markdown("**Inspection Preparation Requirements**")
                    for link in inspection_links:
                        st.write(f'{link["tir_no"]} / {link["requirement_id"]}')
                    displayed = True
                if not displayed:
                    st.caption("No related documents have been recorded for this Service Request.")
    
            with timeline_tab:
                show_timeline(no)
