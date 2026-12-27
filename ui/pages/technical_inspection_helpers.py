"""Detail renderer helpers for the technical inspection page."""


def create_technical_inspection_helpers(*, st, tir_form, db, priority_badge, fmt_prio, ROLE, rerun_current_page, show_df, _h, dlg_tir_study, dlg_wo, dlg_sr, dlg_tir_submit, done, show_timeline):
    """Build the technical inspection detail renderer with app callbacks."""

    def _tir_detail(tir, read_only=False):
        """Render the selected Technical Inspection Request using the shared details layout."""
        if not tir:
            st.warning("The selected Inspection Request could not be loaded.")
            return
    
        no = tir["doc_no"]
        equip_lbl = tir.get("equip") or "—"
        status = tir.get("status")
        wr_rows = db.query(
            "SELECT requesting_dept, requesting_entity FROM work_requests WHERE doc_no=?",
            (tir.get("wr_no"),)
        ) if tir.get("wr_no") else []
        requester = "—"
        if wr_rows:
            requester = (
                wr_rows[0].get("requesting_entity")
                or db.dept_en(wr_rows[0].get("requesting_dept"))
                or "—"
            )
    
        # Document Header
        st.markdown("**Document Header**")
        header_cols = st.columns(3)
        header_values = (
            ("Document Number", no),
            ("Issue Date", tir.get("doc_date") or "—"),
            ("Document Type", "Technical Inspection Request"),
        )
        for col, (label, value) in zip(header_cols, header_values):
            with col:
                st.caption(label)
                st.markdown(f"**{value}**")
    
        # Basic Information
        st.markdown("**Basic Information**")
        basic_left, basic_right = st.columns(2)
        with basic_left:
            st.caption("Equipment")
            st.write(equip_lbl)
            st.caption("Inspection Types")
            st.write(tir.get("types_ar") or "—")
            st.caption("Requesting Department / Entity")
            st.write(requester)
        with basic_right:
            st.caption("Work Request")
            st.write(tir.get("wr_no") or "—")
            st.caption("Reason for Inspection")
            st.write(db.TIR_REASONS.get(tir.get("reason"), tir.get("reason") or "—"))
            st.caption("Priority")
            st.markdown(
                priority_badge(tir.get("priority")) if tir.get("priority") else "—",
                unsafe_allow_html=True,
            )
            st.caption("Required By")
            st.write(tir.get("due_date") or "—")
        if tir.get("requesting_note"):
            st.caption("Inspection Scope / Planning Note")
            st.write(tir["requesting_note"])
    
        with st.expander("Full Details", expanded=False):
            full_details = [
                ("Document Number", no),
                ("Issue Date", tir.get("doc_date")),
                ("Work Request", tir.get("wr_no")),
                ("Equipment Tag", tir.get("tag_no")),
                ("Equipment Name", tir.get("equipment_name")),
                ("Location", tir.get("location")),
                ("Inspection Types", tir.get("types_ar")),
                ("Inspection Scope", tir.get("scope_ar")),
                ("Reason", db.TIR_REASONS.get(tir.get("reason"), tir.get("reason"))),
                ("Priority", fmt_prio(tir.get("priority")) if tir.get("priority") else None),
                ("Required By", tir.get("due_date")),
                ("Equipment Status", db.EQUIP_STATES.get(
                    tir.get("equip_state"), tir.get("equip_state")
                )),
                ("Planning Note", tir.get("requesting_note")),
                ("Notes", tir.get("notes")),
                ("Study Completed At", tir.get("studied_at")),
                ("All Reports Submitted At", tir.get("submitted_at")),
                ("All Reports Sent At", tir.get("sent_at")),
                ("Sent By", tir.get("sent_by")),
            ]
            for start_index in range(0, len(full_details), 2):
                cols = st.columns(2)
                for col, (label, value) in zip(cols, full_details[start_index:start_index + 2]):
                    with col:
                        st.caption(label)
                        st.write(value if value not in (None, "") else "—")
    
        status_tab, preparations_tab, report_tab, documents_tab, timeline_tab = st.tabs(
            ["Status", "Preparations", "Inspection Reports", "Related Documents", "Activity Timeline"]
        )
    
        with status_tab:
            st.markdown("**Current Status**")
            status_label = db.TIR_STATUS.get(status, status or "—")
            status_col, stage_col = st.columns(2)
            with status_col:
                st.caption("Inspection Request Status")
                st.markdown(f"**{status_label}**")
            with stage_col:
                st.caption("Workflow Stage")
                st.markdown(f"**{tir.get('stage_ar') or '—'}**")
    
            if tir.get("sent_at"):
                st.success("All required Inspection Reports have been sent to the requesting department.")
            elif status == "C":
                st.info("All required Inspection Reports have been submitted; Planning dispatch is still in progress.")
            elif status == "O":
                st.info("Inspection is in progress.")
            else:
                st.info("Inspection Request is awaiting Inspection action.")
    
            if not read_only and ROLE == "INSP" and status == "P":
                if st.button("▶️ Start Inspection", key=f"tir_start_{no}", type="primary"):
                    try:
                        db.set_tir_status(no, "O", actor=ROLE)
                        rerun_current_page()
                    except ValueError as e:
                        st.error(str(e))
    
        with preparations_tab:
            st.markdown("**Preparations Required Before Inspection**")
            if tir.get("studied_at"):
                if tir.get("reqs"):
                    show_df(
                        [{"Ref": r["id"], "Requirement": r["kind_ar"],
                          "Details": r["detail"], "Planning Document": r["state_ar"]}
                         for r in tir["reqs"]],
                        height=_h(len(tir["reqs"]), 220),
                    )
                else:
                    st.caption("None — Inspection confirmed that no preparation is required.")

                if not read_only and ROLE == "INSP" and status != "C":
                    for req in tir.get("reqs", []):
                        if (req.get("doc_type") == "SR" and req.get("doc_status") == "C"
                                and not req.get("accepted_date")):
                            sr_no = req.get("doc_no")
                            st.info(
                                f"Service Request {sr_no} is complete. Confirm whether "
                                "the assistance satisfies this inspection requirement."
                            )
                            return_reason = st.text_input(
                                "Reason for returning the service (required)",
                                key=f"tir_sr_return_reason_{no}_{req.get('id')}",
                            )
                            accept_col, return_col = st.columns(2)
                            if accept_col.button(
                                "Accept Assistance",
                                key=f"tir_sr_accept_{no}_{req.get('id')}",
                                type="primary",
                                use_container_width=True,
                            ):
                                try:
                                    db.accept_sr(
                                        sr_no, actor=ROLE, accept=True,
                                        note=f"Accepted by Inspection for {no} / {req.get('id')}",
                                    )
                                    done(f"Assistance {sr_no} accepted by Inspection")
                                except ValueError as e:
                                    st.error(str(e))
                            if return_col.button(
                                "Return for Follow-up",
                                key=f"tir_sr_return_{no}_{req.get('id')}",
                                use_container_width=True,
                            ):
                                try:
                                    db.accept_sr(
                                        sr_no, actor=ROLE, accept=False,
                                        note=return_reason,
                                    )
                                    done(f"Assistance {sr_no} returned for follow-up")
                                except ValueError as e:
                                    st.error(str(e))
                if not read_only and ROLE == "INSP" and status != "C":
                    for req in tir.get("reqs", []):
                        if (req.get("doc_type") == "WO" and req.get("doc_status") == "C"
                                and not req.get("accepted_date")):
                            wo_no = req.get("doc_no")
                            st.info(
                                f"Work Order {wo_no} is complete. Confirm whether "
                                "the work satisfies this inspection requirement."
                            )
                            return_reason = st.text_input(
                                "Reason for returning the work (required)",
                                key=f"tir_wo_return_reason_{no}_{req.get('id')}",
                            )
                            accept_col, return_col = st.columns(2)
                            if accept_col.button(
                                "Accept Completed Work",
                                key=f"tir_wo_accept_{no}_{req.get('id')}",
                                type="primary",
                                use_container_width=True,
                            ):
                                try:
                                    db.accept_job(
                                        wo_no, actor=ROLE, accept=True,
                                        note=f"Accepted by Inspection for {no} / {req.get('id')}",
                                    )
                                    done(f"Work Order {wo_no} accepted by Inspection")
                                except ValueError as e:
                                    st.error(str(e))
                            if return_col.button(
                                "Return for Follow-up",
                                key=f"tir_wo_return_{no}_{req.get('id')}",
                                use_container_width=True,
                            ):
                                try:
                                    db.accept_job(
                                        wo_no, actor=ROLE, accept=False,
                                        note=return_reason,
                                    )
                                    done(f"Work Order {wo_no} returned for follow-up")
                                except ValueError as e:
                                    st.error(str(e))

            elif status == "P":
                st.caption("Inspection has not studied the request yet.")
            else:
                st.caption("No preparation requirements have been recorded.")
    
            if not read_only and ROLE == "INSP" and status != "C":
                if st.button(
                    "🔎 Study Request / Requirements",
                    key=f"tir_study_{no}", type="primary",
                ):
                    dlg_tir_study(tir)
                if tir.get("stage") in ("STUDY", "ISSUE", "PREP"):
                    st.warning(
                        "Preparations are not complete yet — you can still start, "
                        "but check the requirements above."
                    )
    
            if not read_only and ROLE == "PLN":
                open_reqs = [r for r in tir.get("reqs", []) if not r.get("doc_no")]
                if open_reqs and status != "C":
                    st.warning(
                        f"{len(open_reqs)} requirement(s) need a Planning document. "
                        "Issue them on the main Work Request and select the requirement in the dialog."
                    )
                    w = db.query(
                        "SELECT * FROM work_requests WHERE doc_no=?",
                        (tir.get("wr_no"),)
                    ) if tir.get("wr_no") else []
                    if w:
                        c = st.columns(2)
                        if c[0].button(
                            "📋 Issue Work Order", key=f"tirwo_{no}", use_container_width=True
                        ):
                            dlg_wo(w[0], inspection_tir=no)
                        if c[1].button(
                            "🚧 Issue Service Request", key=f"tirsr_{no}", use_container_width=True
                        ):
                            dlg_sr(wr=w[0], inspection_tir=no)
    
        with report_tab:
            st.markdown("**Independent Inspection Reports**")
            reports = tir.get("reports") or []
            if not reports:
                st.caption("Inspection operations have not yet been defined.")
            for report in reports:
                report_no = report.get("report_no") or "—"
                requirement = next(
                    (item for item in tir.get("inspection_requirements", [])
                     if item.get("id") == report.get("requirement_id")), None
                )
                operation = (
                    db.INSP_TYPES.get(requirement.get("type"), requirement.get("type"))
                    if requirement else "Legacy inspection report"
                )
                if requirement and requirement.get("detail"):
                    operation += f" — {requirement['detail']}"
                with st.expander(f"{report_no} — {operation}", expanded=not report.get("sent_at")):
                    report_status = report.get("status") or "DRAFT"
                    if report_status == "SUBMITTED":
                        st.caption(f"Status: Submitted to Planning · {report.get('submitted_at') or '—'}")
                    else:
                        st.caption("Status: Draft — awaiting Inspection completion")
                    report_form = report.get("form") or {}
                    if report_form:
                        tir_form.view_ui(report_form)
                    elif report.get("legacy") and (tir.get("findings") or tir.get("recommendations")):
                        st.markdown("**Findings**")
                        st.write(tir.get("findings") or "—")
                        st.markdown("**Recommendations**")
                        st.write(tir.get("recommendations") or "No recommendations recorded.")
                    else:
                        st.caption("No report form has been saved for this operation.")
                    if report.get("sent_at"):
                        st.success(f"Sent to requesting department: {report['sent_at']}")
                    elif not read_only and ROLE == "INSP" and report_status != "SUBMITTED":
                        if st.button(
                            "📋 Fill / Submit this Inspection Report",
                            type="primary", key=f"tir_report_edit_{report_no}",
                        ):
                            dlg_tir_submit(tir, report)
                    elif not read_only and ROLE == "PLN" and report_status == "SUBMITTED":
                        note = st.text_input(
                            "Note to the requester (optional)",
                            key=f"tirsend_note_{report_no}",
                        )
                        has_rec = tir_form.has_recommendations(report_form) or (report.get("legacy") and bool(tir.get("recommendations")))
                        st.info(
                            "Review this report, then send it to the requesting department."
                            + (" It contains recommendations." if has_rec else "")
                        )
                        if st.button(
                            "📤 Send this Report to Requesting Department",
                            type="primary", key=f"tirsend_{report_no}",
                        ):
                            try:
                                db.tir_send(
                                    no, ROLE, note, has_rec, report_id=report_no
                                )
                                done(f"Report {report_no} sent to the requesting department")
                            except ValueError as e:
                                st.error(str(e))
            if tir.get("sent_at"):
                st.caption("All required Inspection Reports have been sent to the requesting department.")
        with documents_tab:
            st.markdown("**Related Documents**")
            if tir.get("wr_no"):
                st.markdown("**Work Requests**")
                st.write(tir["wr_no"])
    
            linked_nos = list(dict.fromkeys(
                r.get("doc_no") for r in tir.get("reqs", []) if r.get("doc_no")
            ))
            work_orders, service_requests = [], []
            if linked_nos:
                marks = ",".join("?" for _ in linked_nos)
                job_rows = db.query(
                    f"SELECT doc_no, doc_type FROM jobs WHERE doc_no IN ({marks})",
                    linked_nos,
                )
                sr_rows = db.query(
                    f"SELECT doc_no FROM service_requests WHERE doc_no IN ({marks})",
                    linked_nos,
                )
                work_orders = [
                    r["doc_no"] for r in job_rows if r.get("doc_type") == "WO"
                ]
                service_requests = [r["doc_no"] for r in sr_rows]
    
            if work_orders:
                st.markdown("**Work Orders**")
                st.write(" · ".join(sorted(work_orders)))
            if service_requests:
                st.markdown("**Service Requests**")
                st.write(" · ".join(sorted(service_requests)))
            if not tir.get("wr_no") and not work_orders and not service_requests:
                st.caption("No related documents have been recorded for this Inspection Request.")
            elif tir.get("wr_no") and not work_orders and not service_requests:
                st.caption("No Work Orders or Service Requests have been issued against its preparation requirements.")
    
        with timeline_tab:
            show_timeline(no)

    return _tir_detail
