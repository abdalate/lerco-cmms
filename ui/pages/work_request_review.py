"""Planning Work Request Review page.

The page logic is kept unchanged; application services and dialogs are injected
by the app wrapper to keep this module independent from app.py.
"""

REVIEW_VIEWS = {
    "pending": ("Pending Review", ("NEW", "STUDY")),
    "follow": ("Converted — Follow-up", ("CONVERTED", "SERVICE")),
    "all": ("All", ("NEW", "STUDY", "CONVERTED", "SERVICE", "RETURNED", "CANCELLED", "REJECTED", "CLOSED")),
}


def _request_review_bucket(status, workflow_step):
    """Filter a WR by its actual child-document workflow, not its original submission code."""
    if status in ("REJECTED", "CANCELLED", "CLOSED", "RETURNED") or workflow_step >= 6:
        return "Closed"
    if workflow_step >= 3:
        return "Converted — Follow-up"
    return "Pending Review"


def _request_review_status(status, workflow_step, workflow_stage=""):
    """Display the lifecycle state independently from the stored request submission code."""
    if status == "REJECTED":
        return "Rejected"
    if status == "RETURNED":
        return "Returned for Correction"
    if status == "CANCELLED":
        return "Cancelled"
    if status == "CLOSED" or workflow_step >= 6:
        return "Closed"
    if workflow_step == 5:
        if "Requester Closure" in workflow_stage:
            return "Completed — Awaiting Requester Closure"
        return "Completed — Awaiting Requester Acceptance"
    if workflow_step >= 3:
        return "In Progress"
    if status == "STUDY" or workflow_step == 2:
        return "Under Review"
    return "New"


def render_work_request_review(
    *,
    st, db, ROLE, MAINT, NEED_LABELS, with_equip, ex_label, fmt_prio,
    fmt_status, apply_table_controls, pd, _show_blank, style_priority_df,
    RECORD_BROWSER_TABLE_HEIGHT, RECORD_BROWSER_PANEL_HEIGHT,
    rerun_current_page, _render_my_request_record, show_df, _h, stepper,
    priority_badge, dlg_wo, dlg_sr, dlg_tir, dlg_reject, show_timeline,
):
    st.markdown("## Work Request Review")
    st.caption("Browse requests by status, then select a request to view its details and available actions.")
    all_statuses = tuple(dict.fromkeys(code for _, codes in REVIEW_VIEWS.values() for code in codes))
    wrs = db.query(
        "SELECT * FROM work_requests WHERE status IN (%s) "
        "ORDER BY doc_date DESC, doc_no DESC" % ",".join("?" * len(all_statuses)),
        all_statuses,
    )
    if not wrs:
        st.success("No Work Requests recorded.")
        return

    # Derive the displayed state and filter from linked execution documents,
    # including Inspection Requests. The parent row can remain NEW in storage
    # when Planning has issued an inspection-only request.
    workflow_by_wr = {}
    requesting_departments = sorted({
        row["requesting_dept"] for row in wrs if row.get("requesting_dept")
    })
    for requesting_dept in requesting_departments:
        for item in db.my_items(requesting_dept):
            if item.get("kind") == "WR":
                workflow_by_wr[item["doc_no"]] = item

    request_rows = []
    for w in wrs:
        workflow = workflow_by_wr.get(w["doc_no"], {})
        workflow_step = int(workflow.get("step") or 0)
        bucket = _request_review_bucket(w.get("status"), workflow_step)
        display_status = _request_review_status(
            w.get("status"), workflow_step, workflow.get("stage") or ""
        )
        request_rows.append(dict(
            w,
            req=(w.get("requesting_entity") or db.dept_en(w["requesting_dept"])),
            src=("External" if w["requesting_dept"] == "OTH" else
                 "Maintenance" if w["requesting_dept"] in MAINT else "Production"),
            ex=ex_label(w["exec_dept"], True),
            need_ar=NEED_LABELS.get(w["need"], w["need"] or ""),
            prio=fmt_prio(w["priority"]),
            status=bucket,
            doc_status=w.get("status"),
            st_ar=display_status,
            workflow_step=workflow_step,
        ))
    cnt = {
        "pending": sum(1 for row in request_rows if row["status"] == "Pending Review"),
        "follow": sum(1 for row in request_rows if row["status"] == "Converted — Follow-up"),
        "closed": sum(1 for row in request_rows if row["status"] == "Closed"),
    }
    rows = with_equip(request_rows)
    rename = {"doc_no": "No.", "doc_date": "Date", "src": "Source",
              "req": "Requester", "st_ar": "Status", "ex": "Executor",
              "equip": "Equipment", "description": "Description",
              "notes": "Notes", "prio": "Priority"}

    # عند طلب العودة إلى عرض الجدول , نمسح اختيار الصف قبل إنشاء الجدول مجدداً.
    if st.session_state.pop("_rev_force_list", False):
        for state_key in list(st.session_state.keys()):
            if str(state_key).startswith("rev_pick_"):
                del st.session_state[state_key]

    filtered = apply_table_controls(
        st, rows, rename, key="work_request_review",
        filters=[
            {"key": "status", "label": "Request Status", "field": "status", "inline": True,
             "width": 1.75, "options": ["Pending Review", "Converted — Follow-up", "Closed"],
             "default": "Pending Review",
             "format_func": lambda value: (f"{value} ({cnt['pending']})" if value == "Pending Review"
                                           else f"{value} ({cnt['follow']})" if value == "Converted — Follow-up"
                                           else f"{value} ({cnt['closed']})" if value == "Closed"
                                           else value),
             "predicate": lambda row, value: (
                 row.get("status") == "Pending Review" if value == "Pending Review"
                 else row.get("status") == "Converted — Follow-up" if value == "Converted — Follow-up"
                 else row.get("status") == "Closed" if value == "Closed"
                 else True)},
            {"key": "priority", "label": "Priority", "field": "prio"},
            {"key": "requester", "label": "Requesting Department / Entity", "field": "req"},
            {"key": "executor", "label": "Executing Department", "field": "ex"},
        ],
        sort_options=["date_desc", "date_asc", "priority", "doc_asc"],
        default_sort="date_desc",
        search_placeholder="Search request number, requester, equipment, description...",
        show_sort=True,
    )
    if not filtered:
        return

    # تُحفظ حالة اختيار الصف بواسطة Streamlit؛ وجود اختيار سابق يفعّل عرض التفاصيل.
    table_key = f"rev_pick_{len(filtered)}"
    selection_state = st.session_state.get(table_key, {})
    selected_indexes = []
    try:
        selected_indexes = list(selection_state["selection"]["rows"])
    except (KeyError, TypeError, AttributeError):
        try:
            selected_indexes = list(selection_state.selection.rows)
        except (AttributeError, TypeError):
            selected_indexes = []
    selected = filtered[selected_indexes[0]] if selected_indexes and selected_indexes[0] < len(filtered) else None

    def render_request_table():
        df = pd.DataFrame(filtered)
        df = _show_blank(df[[c for c in rename if c in df.columns]].rename(columns=rename))
        st.dataframe(style_priority_df(df), hide_index=True, width="stretch", height=RECORD_BROWSER_TABLE_HEIGHT,
                     on_select="rerun", selection_mode="single-row", key=table_key)

    if selected is None:
        # العرض الأولي: الجدول بكامل عرض الصفحة.
        with st.container(border=True, height=RECORD_BROWSER_PANEL_HEIGHT):
            st.markdown("### Work Request List")
            st.caption(f"Requests in current view: {len(filtered)} — Select a row to view details and actions.")
            render_request_table()
        return

    # بعد اختيار طلب: تصغير الجدول وإظهار التفاصيل بجانبه.
    left, right = st.columns([1, 1], gap="medium")
    with left:
        with st.container(border=True, height=RECORD_BROWSER_PANEL_HEIGHT):
            st.markdown("### Work Request List")
            st.caption(f"Requests: {len(filtered)} — Select another row to change the details.")
            render_request_table()
    with right:
        with st.container(border=True, height=RECORD_BROWSER_PANEL_HEIGHT):
            head, close = st.columns([5, 2])
            head.markdown("### Request Details")
            if close.button("↩ Hide Details", key="rev_hide_details", use_container_width=True):
                st.session_state["_rev_force_list"] = True
                rerun_current_page()

            w = selected
            requester = (
                w.get("requesting_entity")
                or db.dept_label(w.get("requesting_dept"))
                or "—"
            )
            info = db.my_items(w["requesting_dept"], only=w["doc_no"])
            stage_no, stage_label = (
                (info[0]["step"], info[0]["stage"])
                if info else db.wr_stage(w)
            )
            request_status = _request_review_status(
                w.get("doc_status"), stage_no, stage_label or ""
            )

            jobs, srs = db.wr_children(w["doc_no"])
            tirs = db.tir_children(w["doc_no"])
            pinfo = db.plan_wr_info(w["doc_no"]) if w.get("plan_ref") else None
            history = (
                [item for item in db.equipment_history(w["tag_no"])
                 if item["doc_no"] != w["doc_no"]][:5]
                if w.get("tag_no") else []
            )
            group_rows = (
                db.query(
                    "SELECT group_no, title FROM work_groups WHERE group_no=?",
                    (w.get("group_no"),)
                )
                if w.get("group_no") else []
            )

            # Document Header
            st.markdown("**Document Header**")
            header_cols = st.columns(3)
            header_values = (
                ("Document Number", w.get("doc_no") or "—"),
                ("Issue Date", w.get("doc_date") or "—"),
                ("Document Type", "Work Request"),
            )
            for col, (label, value) in zip(header_cols, header_values):
                with col:
                    st.caption(label)
                    st.markdown(f"**{value}**")

            # Basic Information
            st.markdown("**Basic Information**")
            basic_left, basic_right = st.columns(2)
            with basic_left:
                st.caption("Requesting Department / Entity")
                st.write(requester)
                st.caption("Requested Executing Department")
                st.write(ex_label(w.get("exec_dept")) or "—")
                st.caption("Requested Item")
                st.write(NEED_LABELS.get(w.get("need"), w.get("need") or "—"))
            with basic_right:
                st.caption("Equipment")
                st.write(w.get("equip") or "—")
                st.caption("Priority")
                st.markdown(priority_badge(w.get("priority")), unsafe_allow_html=True)
                st.caption("Cost Center")
                st.write(w.get("cost_center") or "—")
            st.caption("Work Description")
            st.write(w.get("description") or "No description recorded.")

            with st.expander("Full Details", expanded=False):
                _render_my_request_record("Work Request Details", w)

                if w.get("requesting_dept") == "OTH":
                    st.markdown("**External Paper Request Details**")
                    paper_cols = st.columns(2)
                    with paper_cols[0]:
                        st.caption("Paper Request Number")
                        st.write(w.get("legacy_no") or "—")
                    with paper_cols[1]:
                        st.caption("Paper Request Date")
                        st.write(w.get("paper_request_date") or "—")
                    st.caption("Requesting Department / Entity")
                    st.write(w.get("requesting_entity") or "—")

                if pinfo:
                    st.markdown("**Annual Plan Link Details**")
                    plan_details = [
                        ("Plan Item Code", pinfo.get("code")),
                        ("Equipment Type", pinfo.get("eq_type")),
                        ("Plan Type", db.PLAN_TYPES.get(pinfo.get("plan_type"), pinfo.get("plan_type"))),
                        ("Planned Month", (
                            f"{db.MONTHS_EN[pinfo['month'] - 1]} {pinfo['year']}"
                            if pinfo.get("month") and pinfo.get("year") else None
                        )),
                        ("Equipment Tags", ", ".join(pinfo.get("tags") or [])),
                        ("Requested Executing Departments", " + ".join(
                            db.plan_dept_en(x) for x in pinfo.get("depts", [])
                        )),
                        ("Plan Notes", pinfo.get("notes")),
                    ]
                    for start_index in range(0, len(plan_details), 2):
                        cols = st.columns(2)
                        for col, (label, value) in zip(cols, plan_details[start_index:start_index + 2]):
                            with col:
                                st.caption(label)
                                st.write(value if value not in (None, "") else "—")

                if w.get("parent_job"):
                    st.caption("Parent Work Order")
                    st.write(w["parent_job"])
                if w.get("src_tir"):
                    st.caption("Source Inspection Report")
                    st.write(w["src_tir"])
                if w.get("src_jc"):
                    st.caption("Source Job Card")
                    st.write(w["src_jc"])

                if history:
                    st.markdown(f"**Previous Work on Same Equipment ({len(history)})**")
                    show_df(
                        [{"Document No.": item["doc_no"],
                          "Document Type": item.get("kind") or "—",
                          "Date": item.get("doc_date") or "—",
                          "Status": item.get("status_ar") or "—"}
                         for item in history],
                        height=_h(len(history), 180),
                    )

            status_tab, documents_tab, timeline_tab = st.tabs(
                ["Status", "Related Documents", "Activity Timeline"]
            )

            with status_tab:
                st.markdown("**Current Status**")
                status_col, stage_col = st.columns(2)
                with status_col:
                    st.caption("Work Request Status")
                    st.markdown(f"**{request_status}**")
                with stage_col:
                    st.caption("Workflow Stage")
                    st.markdown(f"**{stage_label or '—'}**")
                stepper(stage_no)

                if w.get("doc_status") == "RETURNED":
                    st.warning("Returned to requester for correction: " + (w.get("reject_reason") or "No reason recorded."))
                elif w.get("doc_status") == "CANCELLED":
                    st.info("Cancelled by requester: " + (w.get("reject_reason") or ""))
                elif w.get("doc_status") == "REJECTED":
                    st.error(
                        "Work Request rejected: "
                        + (w.get("reject_reason") or "No rejection reason recorded.")
                    )
                elif db.is_wr_closed(w["doc_no"]):
                    if w.get("doc_status") == "CLOSED" or w.get("accepted_date"):
                        st.success(
                            "The requesting department has accepted and closed this Work Request. "
                            "No further changes or documents can be issued."
                        )
                    else:
                        st.info(
                            "All issued documents are accepted or administratively closed. "
                            "This Work Request cannot receive additional documents."
                        )

                # Planning Actions — retain the existing role, status and closure rules.
                st.markdown("**Planning Actions**")
                w_closed = db.is_wr_closed(w["doc_no"])
                if w.get("doc_status") == "RETURNED":
                    st.caption("This request is awaiting correction and resubmission by its original requester.")
                elif w.get("doc_status") in ("REJECTED", "CANCELLED"):
                    st.caption("This Work Request is closed and cannot be modified.")
                elif w_closed:
                    st.caption("This Work Request is closed and cannot receive additional documents.")
                else:
                    done_st = w.get("doc_status") in ("CONVERTED", "SERVICE") or bool(jobs or srs or tirs)
                    if w.get("doc_status") in ("NEW", "STUDY") and not (jobs or srs or tirs):
                        if st.button("Return to Requester for Correction", type="secondary",
                                     key="wr_return_" + w["doc_no"]):
                            dlg_reject(w["doc_no"])
                    is_inspection_plan = bool(
                        pinfo and str(pinfo.get("plan_type") or "").startswith("INSPECTION:")
                    )
                    if is_inspection_plan:
                        # Annual Inspection Plan items follow the normal WR review,
                        # but Planning issues an Inspection Request rather than a WO/SR.
                        if st.button(
                            "🔬 Additional Inspection" if tirs else "🔬 Issue Inspection Request",
                            type="primary", key=f"mktir_{w['doc_no']}", use_container_width=True,
                        ):
                            dlg_tir(w)
                    else:
                        buttons = st.columns(3)
                        need = w.get("need") or ""
                        if buttons[0].button(
                            "📋 Additional Work Order" if done_st else "📋 Issue Work Order",
                            type="primary" if need in ("", "WO", "BOTH") else "secondary",
                            key=f"mkwo_{w['doc_no']}", use_container_width=True,
                        ):
                            dlg_wo(w)
                        if buttons[1].button(
                            "🚧 Additional Service" if done_st else "🚧 Issue Service Request",
                            type="primary" if need in ("SR", "BOTH") else "secondary",
                            key=f"mksr_{w['doc_no']}", use_container_width=True,
                        ):
                            dlg_sr(wr=w)
                        if buttons[2].button(
                            "🔬 Additional Inspection" if tirs else "🔬 Inspection Request",
                            type="secondary", key=f"mktir_{w['doc_no']}", use_container_width=True,
                        ):
                            dlg_tir(w)

                    if w.get("doc_status") in ("NEW", "STUDY") and not (jobs or srs or tirs):
                        review_cols = st.columns(2)
                        if w.get("doc_status") == "NEW" and review_cols[0].button(
                            "🔎 Start Review", key=f"study_{w['doc_no']}",
                            use_container_width=True,
                        ):
                            try:
                                db.wr_review(w["doc_no"], "STUDY", ROLE)
                                rerun_current_page()
                            except ValueError as e:
                                st.error(str(e))

            with documents_tab:
                st.markdown("**Related Documents**")
                displayed = False

                if w.get("group_no"):
                    st.markdown("**Work Groups**")
                    st.write(
                        f"{w['group_no']}"
                        + (f" — {group_rows[0]['title']}" if group_rows else "")
                    )
                    displayed = True

                if w.get("src_jc"):
                    st.markdown("**Source Job Card**")
                    st.write(w["src_jc"])
                    displayed = True
                if w.get("parent_job"):
                    st.markdown("**Parent Work Order**")
                    st.write(w["parent_job"])
                    displayed = True
                if w.get("src_tir"):
                    st.markdown("**Source Inspection Report**")
                    st.write(w["src_tir"])
                    displayed = True

                work_order_rows = [
                    job for job in jobs if job.get("doc_type") == "WO"
                ]
                if work_order_rows:
                    st.markdown("**Work Orders**")
                    show_df(
                        [{"No.": job["doc_no"],
                          "Executing Department": db.dept_en(job.get("exec_dept")),
                          "Status": fmt_status(job.get("status")),
                          "Progress %": job.get("progress") or 0}
                         for job in work_order_rows],
                        height=_h(len(work_order_rows), 220),
                    )
                    displayed = True

                if srs:
                    st.markdown("**Service Requests**")
                    show_df(
                        [{"No.": sr["doc_no"],
                          "Service Type": db.SERVICE_TYPES.get(
                              sr.get("service_type"), sr.get("service_type") or "—"
                          ),
                          "Executing Party": sr.get("executor") or "—",
                          "Status": fmt_status(sr.get("status")),
                          "Progress %": 100 if sr.get("status") == "C"
                          else (sr.get("progress") or 0)}
                         for sr in srs],
                        height=_h(len(srs), 220),
                    )
                    displayed = True

                if tirs:
                    st.markdown("**Inspection Requests**")
                    show_df(
                        [{"No.": tir["doc_no"],
                          "Inspection Types": tir.get("types_ar") or "—",
                          "Status": tir.get("status_ar") or "—",
                          "Workflow Stage": tir.get("stage_ar") or "—",
                          "Required By": tir.get("due_date") or "—"}
                         for tir in tirs],
                        height=_h(len(tirs), 220),
                    )
                    displayed = True

                if not displayed:
                    st.caption("No related documents have been issued for this Work Request.")

            with timeline_tab:
                show_timeline(w["doc_no"])

                # Keep the WR timeline limited to its own events; expose related
                # child-document histories below it, clearly labeled by document.
                related_activity = (
                    [("Work Order", [job["doc_no"] for job in jobs if job.get("doc_type") == "WO"])]
                    + [("Service Request", [sr["doc_no"] for sr in srs])]
                    + [("Inspection Request", [tir["doc_no"] for tir in tirs])]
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
