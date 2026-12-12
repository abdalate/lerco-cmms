"""Planning Work Groups page."""


def render_work_groups(
    *,
    st,
    db,
    cdb,
    fmt_status,
    record_browser,
    _h,
    dlg_group,
    dlg_link,
    hier_rows,
    show_df,
    show_timeline,
):
    h = st.columns([8, 2])
    h[0].subheader("Work Groups (Link Work Requests)")
    if h[1].button("➕ Work Group", type="primary"):
        dlg_group()
    st.caption("A Work Group combines Work Requests related to the same job. Its Work Orders and "
               "Service Requests and Inspections appear under it. Its status and progress are tracked independently: completing one order does not mean "
               "the overall job is complete while other documents remain open.")
    show_closed = st.toggle("Show Closed", key="wg_closed")
    groups = cdb("list_groups", show_closed)
    if not groups:
        st.info("No Work Groups found.")
        return

    rows = [dict(g, depts_s=" + ".join(map(db.dept_en, g["depts"])) or "—",
                 st_ar=fmt_status(g["status"]), n_wr=len(g["wrs"]), n_docs=len(g["docs"]))
            for g in groups]
    sel, detail = record_browser(
        rows,
        {"group_no": "No.", "title": "Work Group", "depts_s": "Departments",
         "st_ar": "Status", "progress": "Overall Progress %", "notes": "Notes"},
        f"wg_{show_closed}", title="Work Group List", height=_h(len(rows), 440),
        progress="Overall Progress %", panel_height=1000, table_height=900,
    )
    if not sel:
        return

    with detail:
        no = sel["group_no"]
        closed = sel.get("status") == "C"
        requester = db.dept_en(sel.get("requesting_dept")) if sel.get("requesting_dept") else "—"
        equipment = db.equipment_label(
            sel.get("tag_no"), sel.get("equipment_name"), sel.get("location")
        ) or "—"
        departments = sel.get("depts_s") or "—"
        wrs = sel.get("wrs") or []
        docs = sel.get("docs") or []

        # Document Header
        st.markdown("**Document Header**")
        header_cols = st.columns(3)
        header_values = (
            ("Document Number", no),
            ("Issue Date", sel.get("doc_date") or "—"),
            ("Document Type", "Work Group"),
        )
        for col, (label, value) in zip(header_cols, header_values):
            with col:
                st.caption(label)
                st.markdown(f"**{value}**")

        # Basic Information
        st.markdown("**Basic Information**")
        basic_left, basic_right = st.columns(2)
        with basic_left:
            st.caption("Work Group Title")
            st.write(sel.get("title") or "—")
            st.caption("Requesting Department")
            st.write(requester)
            st.caption("Equipment")
            st.write(equipment)
        with basic_right:
            st.caption("Executing Departments")
            st.write(departments)
            st.caption("Linked Work Requests")
            st.write(len(wrs))
            st.caption("Issued Documents")
            st.write(len(docs))

        with st.expander("Full Details", expanded=False):
            full_details = [
                ("Work Group Number", no),
                ("Title", sel.get("title")),
                ("Issue Date", sel.get("doc_date")),
                ("Requesting Department", requester),
                ("Equipment Tag", sel.get("tag_no")),
                ("Equipment Name", sel.get("equipment_name")),
                ("Location", sel.get("location")),
                ("Executing Departments", departments),
                ("Work Requests", len(wrs)),
                ("Issued Documents", len(docs)),
                ("Start Date", sel.get("start_date")),
                ("End Date", sel.get("end_date")),
                ("Remarks", sel.get("remarks")),
                ("Notes", sel.get("notes")),
            ]
            for start_index in range(0, len(full_details), 2):
                cols = st.columns(2)
                for col, (label, value) in zip(cols, full_details[start_index:start_index + 2]):
                    with col:
                        st.caption(label)
                        st.write(value if value not in (None, "") else "—")

        status_tab, documents_tab, timeline_tab = st.tabs(
            ["Status", "Related Documents", "Activity Timeline"]
        )

        with status_tab:
            st.markdown("**Current Status**")
            status_col, progress_col = st.columns(2)
            with status_col:
                st.caption("Work Group Status")
                st.markdown(f"**{fmt_status(sel.get('status'))}**")
            with progress_col:
                st.caption("Overall Progress")
                st.markdown(f"**{int(sel.get('progress') or 0)}%**")
            st.progress(
                max(0, min(100, int(sel.get("progress") or 0))) / 100
            )
            st.caption(
                "Status and progress are calculated automatically from all linked Work Requests "
                "and their issued documents. The Work Group is complete only when all required "
                "documents are complete and no Work Request remains under review."
            )
            summary_cols = st.columns(3)
            summary_cols[0].metric("Work Requests", len(wrs))
            summary_cols[1].metric(
                "Work Orders", sum(1 for doc in docs if doc.get("kind") == "WO")
            )
            summary_cols[2].metric(
                "Service Requests", sum(1 for doc in docs if doc.get("kind") == "SR")
            )
            st.caption(
                f"Inspection Requests: {sum(1 for doc in docs if doc.get('kind') == 'TIR')}"
            )
            date_cols = st.columns(2)
            with date_cols[0]:
                st.caption("Start Date")
                st.write(sel.get("start_date") or "—")
            with date_cols[1]:
                st.caption("End Date")
                st.write(sel.get("end_date") or "—")

            if not closed:
                if st.button(
                    "🔗 Link / Unlink Work Requests",
                    type="primary", key=f"lnk_{no}",
                ):
                    dlg_link(no)
            else:
                st.success("Work Group complete — all linked documents are complete.")

        with documents_tab:
            st.markdown("**Work Requests and Their Documents**")
            if wrs:
                group_row = dict(
                    sel, kind="WG", key=no,
                    equip=equipment,
                    mh_today=0,
                )
                hierarchy = hier_rows([group_row], hours=False)
                show_df(
                    hierarchy, None,
                    _h(len(docs) + len(wrs) + 1, 520),
                )
            else:
                st.info("No Work Requests are linked to this Work Group yet.")

            if not closed:
                st.caption(
                    "Use Link / Unlink Work Requests in the Status tab to add or remove "
                    "Work Requests. Their Work Orders, Service Requests and Inspection Requests "
                    "are included automatically."
                )

        with timeline_tab:
            show_timeline(no, 400)
