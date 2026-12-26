"""Work Order and Job Card detail rendering helpers."""

from datetime import datetime

from services.work_order_state import (
    active_pending_event, active_pending_since, display_work_order_note, work_order_state,
)



def active_job_return_event(events, doc_no):
    """Return the latest requester-return event unless a later completion resolved it."""
    relevant = [
        event for event in (events or [])
        if event.get("doc_no") == doc_no
        and event.get("event") in ("JOB_RETURNED", "JOB_COMPLETED")
    ]

    def event_order(event):
        return (str(event.get("ts") or ""), int(event.get("id") or 0))

    latest_return = max(
        (event for event in relevant if event.get("event") == "JOB_RETURNED"),
        key=event_order,
        default=None,
    )
    latest_completion = max(
        (event for event in relevant if event.get("event") == "JOB_COMPLETED"),
        key=event_order,
        default=None,
    )
    if latest_return and (
        not latest_completion or event_order(latest_return) > event_order(latest_completion)
    ):
        return latest_return
    return None


def create_job_detail_helpers(
    *,
    st, db, tir_form, ROLE, MAINT, done, fmt_status, fmt_cat,
    priority_badge, MY_REQUEST_DETAIL_LABELS, _my_request_detail_value,
    show_df, show_timeline, ex_label, NEED_LABELS, _h, seg,
    rerun_current_page, dlg_labor, dlg_spare, dlg_wr,
):
    """Create read-only and editable job detail renderers from application services."""
    def _job_tir(job):
        """Show submitted inspection reports independently, respecting requester visibility."""
        for tir in db.tir_for_job(job):
            requirements = {
                item.get("id"): item for item in tir.get("inspection_requirements", [])
            }
            for report in tir.get("reports", []):
                if report.get("status") != "SUBMITTED":
                    continue
                if ROLE in MAINT and not (
                    report.get("sent_at") and report.get("sent_with_recs")
                ):
                    continue
                form = report.get("form") or {}
                if not form and report.get("legacy"):
                    form = {
                        "summary": tir.get("findings") or "",
                        "recommendations": tir.get("recommendations") or "",
                    }
                if not form:
                    continue
                requirement = requirements.get(report.get("requirement_id"), {})
                operation = db.INSP_TYPES.get(
                    requirement.get("type"), requirement.get("type") or "Inspection"
                )
                if requirement.get("detail"):
                    operation += f" — {requirement['detail']}"
                with st.expander(
                    f"🔬 {report.get('report_no')} — {operation}", expanded=False
                ):
                    tir_form.requirements_card(form)


    def _render_job_detail_group(record, title, keys, wide_keys=()):
        """Render a compact, grouped set of Work Order fields."""
        entries = []
        boolean_keys = {"cat_set", "need_crane", "need_forklift", "need_scaffold",
                        "need_transport"}
        for key in keys:
            if key not in record:
                continue
            value = record.get(key)
            if value is None or (isinstance(value, str) and not value.strip()):
                continue
            if key in boolean_keys:
                value = bool(value)
            entries.append((key, value))
    
        if not entries:
            return
    
        with st.container(border=True):
            st.markdown(f"**{title}**")
            compact = [(key, value) for key, value in entries if key not in wide_keys]
            for start in range(0, len(compact), 2):
                cols = st.columns(2)
                for col, (key, value) in zip(cols, compact[start:start + 2]):
                    label = MY_REQUEST_DETAIL_LABELS.get(
                        key, key.replace("_", " ").strip().title()
                    )
                    with col:
                        st.caption(label)
                        st.write(_my_request_detail_value(key, value))
            for key, value in entries:
                if key in wide_keys:
                    st.caption(MY_REQUEST_DETAIL_LABELS.get(
                        key, key.replace("_", " ").strip().title()
                    ))
                    st.write(_my_request_detail_value(key, value))
    
    
    def _render_job_full_details(job):
        """Render all non-tabular Work Order fields in four compact sections."""
        record = dict(job)
        if job.get("wr_no"):
            requests = db.query(
                "SELECT requesting_dept, requesting_entity FROM work_requests WHERE doc_no=?",
                (job["wr_no"],))
            if requests:
                request = requests[0]
                record["requesting_entity"] = request.get("requesting_entity")
                record["requesting_dept"] = (
                    record.get("requesting_dept") or request.get("requesting_dept")
                )
    
        _render_job_detail_group(
            record, "General Information",
            ("doc_no", "doc_type", "doc_date", "wr_no", "requesting_dept",
             "requesting_entity", "exec_dept", "tag_no", "equipment_name",
             "location", "cost_center", "contact", "description"),
            wide_keys=("description",),
        )
        _render_job_detail_group(
            record, "Planning & Requirements",
            ("category", "cat_set", "priority", "est_hours", "plan_code",
             "group_no", "planning_note", "need_crane", "need_forklift",
             "need_scaffold", "need_transport", "stock_checked"),
            wide_keys=("planning_note",),
        )
        _render_job_detail_group(
            record, "Execution Details",
            ("start_date", "end_date", "completed_at", "accepted_date",
             "accepted_by", "auto_closed_at", "close_reason", "close_note"),
            wide_keys=("close_note",),
        )
        _render_job_detail_group(
            record, "Additional Information",
            ("legacy_no", "remarks", "notes", "created_at", "updated_at"),
            wide_keys=("remarks", "notes"),
        )
    
    
    def _render_job_current_status(job):
        """Render status, progress, and priority as consistent compact cards."""
        progress = 100 if job.get("status") == "C" else max(
            0, min(100, int(job.get("progress") or 0))
        )
        status = fmt_status(job.get("status")) or "—"
        if job.get("doc_type") == "WO":
            history = db.timeline(job.get("doc_no"))
            try:
                threshold_days = float(db.get_setting("suspension_alert_days") or 14)
            except (TypeError, ValueError):
                threshold_days = 14.0
            status = work_order_state(
                job, active_pending_since(history), active_pending_event(history),
                long_suspended_after_days=threshold_days, as_of=datetime.now(),
            )[0]
        with st.container(border=True):
            st.markdown("**Current Status**")
            status_col, progress_col, priority_col = st.columns(3)
            with status_col:
                with st.container(border=True, height=105):
                    st.caption("Status")
                    st.markdown(
                        f'<div style="text-align:center;padding:5px 2px;">'
                        f'<span style="display:inline-block;padding:5px 12px;border-radius:7px;'
                        f'background:#E8EEE7;color:#354A39;font-weight:800;'
                        f'border:1px solid #C9D6C7;">{status}</span></div>',
                        unsafe_allow_html=True,
                    )
            with progress_col:
                with st.container(border=True, height=105):
                    st.caption("Progress")
                    st.markdown(
                        f'<div style="text-align:center;padding:5px 2px;">'
                        f'<span style="display:inline-block;padding:5px 12px;border-radius:7px;'
                        f'background:#E8EEE7;color:#354A39;font-weight:800;'
                        f'border:1px solid #C9D6C7;">{progress}%</span></div>',
                        unsafe_allow_html=True,
                    )
            with priority_col:
                with st.container(border=True, height=105):
                    st.caption("Priority")
                    st.markdown(
                        f'<div style="text-align:center;padding:5px 2px;">'
                        f'{priority_badge(job.get("priority"))}</div>',
                        unsafe_allow_html=True,
                    )
    
    
    def _render_job_overview(job):
        """Show the Work Order summary and linked-document references by default."""
        request_dept = job.get("requesting_dept")
        request_entity = job.get("requesting_entity")
        if job.get("wr_no"):
            requests = db.query(
                "SELECT requesting_dept, requesting_entity FROM work_requests WHERE doc_no=?",
                (job["wr_no"],))
            if requests:
                request_dept = request_dept or requests[0].get("requesting_dept")
                request_entity = request_entity or requests[0].get("requesting_entity")
    
        if request_entity and request_dept:
            requester = f"{db.dept_en(request_dept)} — {request_entity}"
        elif request_entity:
            requester = request_entity
        elif request_dept:
            requester = db.dept_en(request_dept)
        else:
            requester = "—"
    
        # Keep document identity and key equipment/requester details compact.
        with st.container(border=True):
            header = st.columns(3)
            for col, label, value in zip(
                header,
                ("Work Order", "Issue Date", "Document Type"),
                (job.get("doc_no") or "—", job.get("doc_date") or "—", "Work Order"),
            ):
                col.caption(label)
                col.markdown(f"**{value}**")
    
            info = st.columns(3)
            for col, label, value in zip(
                info,
                ("Equipment / Location", "Requesting Department / Entity", "Executing Department"),
                (
                    db.equipment_label(
                        job.get("tag_no"), job.get("equipment_name"), job.get("location")
                    ) or "—",
                    requester,
                    db.dept_en(job.get("exec_dept")) or "—",
                ),
            ):
                with col:
                    st.caption(label)
                    st.write(value)
    
            st.caption("Description")
            st.write(job.get("description") or "—")
    
        # Status, progress, and priority are visible immediately for both read-only
        # and editable department views, without requiring the Status tab.
        _render_job_current_status(job)
    
        with st.expander("Full Details", expanded=False):
            _render_job_full_details(job)
    
        links = []
        if job.get("wr_no"):
            links.append(("Work Request", job["wr_no"]))
        if job.get("group_no"):
            links.append(("Work Group", job["group_no"]))
    
        service_rows = db.query(
            "SELECT doc_no, service_type, status FROM service_requests "
            "WHERE job_no=? OR (? IS NOT NULL AND wr_no=?) ORDER BY doc_no",
            (job["doc_no"], job.get("wr_no"), job.get("wr_no")),
        )
        if service_rows:
            links.append((
                "Service Requests",
                ", ".join(
                    f"{row['doc_no']} ({db.SERVICE_TYPES.get(row['service_type'], '')} — "
                    f"{fmt_status(row['status'])})" for row in service_rows
                ),
            ))
    
        inspection_rows = db.tir_for_job(job)
        if inspection_rows:
            links.append(("Inspection Reports", ", ".join(
                row["doc_no"] for row in inspection_rows
            )))
    
        raised_requests = db.query(
            "SELECT doc_no, requesting_dept, exec_dept FROM work_requests "
            "WHERE parent_job=? ORDER BY doc_no", (job["doc_no"],)
        )
        if raised_requests:
            links.append((
                "Work Requests Raised During Execution",
                ", ".join(
                    f"{row['doc_no']} ({db.dept_en(row['requesting_dept'])} → "
                    f"{db.dept_en(row['exec_dept'])})" for row in raised_requests
                ),
            ))
    
        st.markdown("**Linked Documents**")
        if links:
            for start in range(0, len(links), 2):
                cols = st.columns(2)
                for col, (label, value) in zip(cols, links[start:start + 2]):
                    with col:
                        st.caption(label)
                        st.write(value)
        else:
            st.caption("No linked documents.")
    
    
    def _render_job_card_overview(job):
        """Show a Job Card header and concise information; details remain collapsed."""
        request_dept = job.get("requesting_dept")
        request_entity = job.get("requesting_entity")
        if job.get("wr_no"):
            requests = db.query(
                "SELECT requesting_dept, requesting_entity FROM work_requests WHERE doc_no=?",
                (job["wr_no"],)
            )
            if requests:
                request_dept = request_dept or requests[0].get("requesting_dept")
                request_entity = request_entity or requests[0].get("requesting_entity")
    
        if request_entity and request_dept:
            requester = f"{db.dept_en(request_dept)} — {request_entity}"
        elif request_entity:
            requester = request_entity
        elif request_dept:
            requester = db.dept_en(request_dept)
        else:
            requester = "—"
    
        st.markdown("**Document Header**")
        header = st.columns(3)
        for col, label, value in (
            (header[0], "Document Number", job.get("doc_no") or "—"),
            (header[1], "Issue Date", job.get("doc_date") or "—"),
            (header[2], "Document Type", "Job Card"),
        ):
            col.caption(label)
            col.markdown(f"**{value}**")
    
        st.markdown("**Basic Information**")
        basic_left, basic_right = st.columns(2)
        with basic_left:
            st.caption("Equipment")
            st.write(db.equipment_label(
                job.get("tag_no"), job.get("equipment_name"), job.get("location")
            ) or "—")
            st.caption("Requesting Department / Entity")
            st.write(requester)
            st.caption("Description")
            st.write(job.get("description") or "—")
        with basic_right:
            st.caption("Executing Department")
            st.write(db.dept_en(job.get("exec_dept")) or "—")
            st.caption("Priority")
            st.markdown(priority_badge(job.get("priority")), unsafe_allow_html=True)
            st.caption("Cost Center")
            st.write(job.get("cost_center") or "—")
    
        with st.expander("Full Details", expanded=False):
            detail_record = dict(job)
            if not detail_record.get("cat_set"):
                detail_record["category"] = None
            _render_job_full_details(detail_record)
    
    
    def _show_active_job_return_reason(job):
        """Show the current requester return reason prominently to the executing department."""
        if job.get("doc_type") != "WO":
            return
        event = active_job_return_event(db.timeline(job["doc_no"]), job["doc_no"])
        if not event:
            return
        reason = (event.get("note") or "").strip() or "No return reason was recorded."
        st.warning(
            "**Returned by the requesting department — action required**\n\n"
            f"**Return reason:** {reason}"
        )
        details = []
        if event.get("ts"):
            details.append(f"Returned at {event['ts']}")
        if event.get("actor"):
            details.append(f"Returned by {event['actor']}")
        if details:
            st.caption(" · ".join(details))


    def _job_readonly(job):
        """Display a selected Work Order or Job Card in its document-specific read-only layout."""
        if job["doc_type"] == "WO":
            _render_job_overview(job)
    
            # Non-maintenance roles review inspection requirements without the
            # maintenance status workflow; only maintenance departments receive Status.
            if ROLE not in MAINT:
                _job_tir(job)
                tab_labels = ["Hours", "Spare Parts", "Activity Timeline"]
            else:
                tab_labels = ["Status", "Hours", "Spare Parts", "Activity Timeline"]
    
            tab_items = st.tabs(tab_labels)
            if ROLE not in MAINT:
                hours_tab, parts_tab, timeline_tab = tab_items
            else:
                status_tab, hours_tab, parts_tab, timeline_tab = tab_items
                with status_tab:
                    _job_tir(job)
    
            with hours_tab:
                rows = db.query(
                    "SELECT work_date, workers, spv_hours, tech_hours, ot_hours, cont_hours"
                    " FROM labor_log WHERE job_no=? ORDER BY work_date DESC", (job["doc_no"],))
                show_df(rows, {"work_date": "Date", "workers": "Workers", "spv_hours": "SPV",
                               "tech_hours": "TECH", "ot_hours": "OV.T", "cont_hours": "CONT"}, 220)
            with parts_tab:
                show_df(db.query("SELECT * FROM spare_parts WHERE job_no=?", (job["doc_no"],)),
                        {"stock_no": "Stock No.", "description": "Description", "unit": "Unit",
                         "qty": "Quantity", "returned": "Returned"}, 220)
            with timeline_tab:
                show_timeline(job["doc_no"])
            return
    
        # Job Cards are one-day work records: no status, progress, or spare-parts workflow.
        _render_job_card_overview(job)
        details_tab, hours_tab, documents_tab, timeline_tab = st.tabs(
            ["Work Details", "Work Hours", "Related Documents", "Activity Timeline"]
        )
        with details_tab:
            _job_tir(job)
            info = [
                ("Executing Department", db.dept_en(job.get("exec_dept"))),
                ("Maintenance Category", fmt_cat(job.get("category")) if job.get("cat_set") else None),
                ("Work Date", job.get("doc_date")),
                ("Estimated Hours", job.get("est_hours")),
                ("Work Group", job.get("group_no")),
            ]
            for start_index in range(0, len(info), 2):
                cols = st.columns(2)
                for col, (label, value) in zip(cols, info[start_index:start_index + 2]):
                    with col:
                        st.caption(label)
                        st.write(value if value not in (None, "") else "—")
            if job.get("close_reason"):
                st.caption("Legacy historical closure reason")
                st.write(db.JC_CLOSE_REASONS.get(job.get("close_reason"), job.get("close_reason")))
            if job.get("close_note"):
                st.caption("Closure Notes")
                st.write(job.get("close_note"))
            if job.get("remarks"):
                st.caption("Notes")
                current_note = display_work_order_note(job.get("remarks"), job.get("status"))
                if current_note:
                    st.write(current_note)
    
        with hours_tab:
            rows = db.query(
                "SELECT work_date, workers, spv_hours, tech_hours, ot_hours, cont_hours"
                " FROM labor_log WHERE job_no=? ORDER BY work_date DESC", (job["doc_no"],)
            )
            show_df(rows, {"work_date": "Date", "workers": "Workers", "spv_hours": "SPV",
                           "tech_hours": "TECH", "ot_hours": "OV.T", "cont_hours": "CONT"}, 220)
    
        with documents_tab:
            raised_requests = db.query(
                "SELECT doc_no, doc_date, exec_dept, need, description, status, reject_reason "
                "FROM work_requests WHERE src_jc=? ORDER BY doc_no", (job["doc_no"],)
            )
            if raised_requests:
                st.markdown("**Work Requests Raised from this Job Card**")
                show_df(
                    [{"No.": row["doc_no"], "Date": row.get("doc_date") or "—",
                      "Executing Department": ex_label(row.get("exec_dept"), True),
                      "Requested Item": NEED_LABELS.get(row.get("need"), row.get("need") or "—"),
                      "Description": row.get("description") or "—",
                      "Status": db.WR_STATUS.get(row.get("status"), row.get("status")),
                      "Rejection Reason": row.get("reject_reason") or "—"}
                     for row in raised_requests],
                    height=_h(len(raised_requests), 220),
                )
            else:
                st.caption("No Work Requests have been raised from this Job Card.")
            inspection_rows = db.tir_for_job(job)
            if inspection_rows:
                st.markdown("**Related Inspection Requests**")
                show_df(
                    [{"No.": row["doc_no"], "Inspection Types": row.get("types_ar") or "—",
                      "Status": row.get("status_ar") or "—"}
                     for row in inspection_rows],
                    height=_h(len(inspection_rows), 180),
                )
    
        with timeline_tab:
            show_timeline(job["doc_no"])
    def _sync_readiness_category_to_notes(category_key, reason_key, previous_key):
        """Keep the selected readiness category at the start of the editable reason."""
        selected = str(st.session_state.get(category_key) or "").strip()
        if not selected:
            return
        current = str(st.session_state.get(reason_key) or "")
        previous = str(st.session_state.get(previous_key) or "").strip()
        if previous and current.startswith(previous):
            details = current[len(previous):].lstrip("\\r\\n ")
        elif current.strip() == selected:
            details = ""
        else:
            details = current.strip()
        st.session_state[reason_key] = (
            f"{selected}\\n{details}" if details else selected
        )
        st.session_state[previous_key] = selected


    def _job_editable(job):
        """Track and update jobs (Maintenance departments)."""
        no = job["doc_no"]
        if job.get("status") == "C" and (job.get("accepted_date") or job.get("auto_closed_at")):
            if job.get("auto_closed_at"):
                st.warning(f"🔒 Administratively closed on {job['auto_closed_at']} because the requesting "
                           "department did not confirm acceptance within the allowed period. "
                           "This is not an actual acceptance.")
            else:
                st.success(f"🔒 Work is complete and finally accepted on {job['accepted_date']} "
                           f"({job.get('accepted_by') or ''}) — closed and cannot be modified.")
            _job_readonly(job)
            return
        if job["doc_type"] == "WO":
            _render_job_overview(job)
            _show_active_job_return_reason(job)
        else:
            _render_job_card_overview(job)
        tabs = (["Status", "Work Hours", "Spare Parts", "Related Requests", "Activity Timeline"]
                if job["doc_type"] == "WO" else
                ["Work Details", "Work Hours", "Related Requests", "Activity Timeline"])
        tab_items = st.tabs(tabs)
        t1, t2 = tab_items[0], tab_items[1]
        if job["doc_type"] == "WO":
            t3, t4, t5 = tab_items[2], tab_items[3], tab_items[4]
        else:
            t4, t5 = tab_items[2], tab_items[3]
        with t1:
            _job_tir(job)
            if job["doc_type"] == "WO":
                if not job.get("stock_checked"):
                    already_started = bool(job.get("start_date"))
                    st.info(
                        "Confirm execution readiness again before resuming this Work Order."
                        if already_started else
                        "Confirm execution readiness before starting this Work Order."
                    )
                    category_key = f"readiness_category_{no}"
                    reason_key = f"readiness_reason_{no}"
                    previous_category_key = f"readiness_previous_category_{no}"
                    readiness_category = st.selectbox(
                        "Readiness requirement / obstacle category",
                        db.EXECUTION_READINESS_CATEGORIES,
                        key=category_key,
                        on_change=_sync_readiness_category_to_notes,
                        args=(category_key, reason_key, previous_category_key),
                    )
                    if reason_key not in st.session_state:
                        st.session_state[reason_key] = job.get("remarks") or ""
                    if previous_category_key not in st.session_state:
                        st.session_state[previous_category_key] = ""
                    readiness_reason = st.text_area(
                        "Details explaining why execution is not ready (required for Pending)",
                        key=reason_key,
                    )
                    ready_col, blocked_col = st.columns(2)
                    with ready_col:
                        if st.button(
                            "Execution Ready — Resume Work" if already_started
                            else "Execution Ready — Start Work",
                            type="primary", key=f"execution_ready_{no}",
                        ):
                            try:
                                db.confirm_work_order_materials(
                                    no, True, actor=ROLE, category=readiness_category
                                )
                                st.session_state["_flash"] = (
                                    "Execution readiness confirmed — Work Order resumed"
                                    if already_started else
                                    "Execution readiness confirmed — Work Order started"
                                )
                                rerun_current_page()
                            except ValueError as e:
                                st.error(str(e))
                    with blocked_col:
                        if st.button("Not Ready — Set Pending",
                                     key=f"execution_not_ready_{no}"):
                            try:
                                db.confirm_work_order_materials(
                                    no, False, reason=readiness_reason, actor=ROLE,
                                    category=readiness_category,
                                )
                                st.session_state["_flash"] = "Work Order set to Pending — execution not ready"
                                rerun_current_page()
                            except ValueError as e:
                                st.error(str(e))
                else:
                    new = seg("New Status", list(db.STATUS), f"st_{no}", fmt_status, default=job["status"])
                    prog = st.slider("Completion Percentage", 0, 99,
                                     min(99, int(job["progress"] or 0)), key=f"pg_{no}")
                    rem = st.text_input("Notes / Reason", value=job["remarks"] or "", key=f"rm_{no}")
                    if st.button("Update Status and Progress", type="primary", key=f"up_{no}"):
                        try:
                            db.set_job_status(no, new, prog, rem or None, actor=ROLE)
                            st.session_state["_flash"] = "Updated"
                            rerun_current_page()
                        except ValueError as e:
                            st.error(str(e))
        with t2:
            if job["doc_type"] != "JC" or job["status"] != "C":
                if st.button("➕ Record Hours", key=f"labbtn_{no}"):
                    dlg_labor(no)
            show_df(db.query("SELECT * FROM labor_log WHERE job_no=? ORDER BY work_date DESC", (no,)),
                    {"work_date": "Date", "workers": "Workers", "spv_hours": "SPV",
                     "tech_hours": "TECH", "ot_hours": "OV.T", "cont_hours": "CONT",
                     "note": "Note"}, 190)
        if job["doc_type"] == "WO":
            with t3:
                if st.button("➕ Spare Part", key=f"spbtn_{no}"):
                    dlg_spare(no)
                show_df(db.query("SELECT * FROM spare_parts WHERE job_no=?", (no,)),
                        {"stock_no": "Stock No.", "description": "Description", "unit": "Unit",
                         "qty": "Quantity", "returned": "Returned"}, 190)
        with t4:
            if job["doc_type"] == "JC":
                st.info("If additional work is required, Production must submit a separate Work Request. "
                        "It is not converted from this Job Card.")
            elif job.get("plan_code"):
                st.warning(f"🔒 Work scheduled in the Annual Plan (item code {job['plan_code']}): Maintenance Planning "
                           "is responsible for issuing all required Work Orders, Service Requests, and Inspections. Maintenance departments must not submit requests for this item. "
                           "Maintenance departments must not submit requests against it. Enter requirements in the Status tab Notes for Planning to follow up.")
            elif job["doc_type"] == "WO":
                st.caption("Need equipment maintenance or assistance during execution? Submit a Work Request — Planning will review it "
                           "and issue a Work Order and/or Service Request, or assign the executing department if not specified.")
                if st.button("➕ Work Request / Assistance", key=f"subwr_{no}", type="primary"):
                    dlg_wr(parent=job)
            wrs = (db.query("SELECT * FROM work_requests WHERE parent_job=? ORDER BY doc_no", (no,))
                   if job["doc_type"] == "WO" else [])
            show_df([dict(w, status=db.WR_STATUS.get(w["status"], w["status"]),
                          target=ex_label(w["exec_dept"], True),
                          need_ar=NEED_LABELS.get(w["need"], w["need"] or ""),
                          docs=", ".join(x["doc_no"] for x in
                                         db.wr_children(w["doc_no"])[0] + db.wr_children(w["doc_no"])[1]))
                     for w in wrs],
                    {"doc_no": "Request", "target": "Executor", "need_ar": "Requested",
                     "description": "Description", "status": "Status", "docs": "Issued Documents"}, 150)
            sr_rows = (db.query("SELECT * FROM service_requests WHERE job_no=? ORDER BY doc_no", (no,))
                       if job["doc_type"] == "WO" else [])
            show_df([dict(r, service_type=db.SERVICE_TYPES.get(r["service_type"], ""),
                          status=fmt_status(r["status"])) for r in sr_rows],
                    {"doc_no": "Service Request", "service_type": "Service", "description": "Description",
                     "status": "Status"}, 130)
        with t5:
            show_timeline(no)

    return _job_readonly, _job_editable
