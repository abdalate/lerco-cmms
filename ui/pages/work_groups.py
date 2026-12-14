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


def create_work_group_dialogs(
    *,
    st,
    db,
    date,
    ROLE,
    PROD,
    seg,
    equip_inputs,
    register_equipment_master_values,
    done,
    table_pick,
):
    """Create the Work Group dialogs with dependencies supplied by the app."""

    @st.dialog("New Work Group", width="large")
    def dlg_group():
        free = db.query(
            "SELECT doc_no, description FROM work_requests WHERE group_no IS NULL"
            " AND status!='REJECTED' ORDER BY doc_date DESC, doc_no DESC"
        )
        names = {
            w["doc_no"]: f"{w['doc_no']} — {(w['description'] or '')[:45]}"
            for w in free
        }
        with st.form("wg_form", border=False):
            c1, c2 = st.columns(2)
            issue_date = c1.date_input("Issue Date", value=date.today(), disabled=True)
            title = c2.text_input("Work Title")
            req = seg(
                "Requesting Department", [""] + PROD, "wg_req",
                lambda x: "—" if not x else db.dept_en(x),
            )
            tag, ename, loc = equip_inputs({}, "equip_group")
            notes = st.text_area(
                "Notes", height=75, key="wg_notes",
                help="Optional notes about this combined job.",
            )
            wrs = st.multiselect(
                "Link Work Requests (WR)", list(names), format_func=names.get,
                help="Only the Work Request is linked; its Work Orders, Services, and Inspections appear "
                     "under the Work Group automatically.",
            )
            if st.form_submit_button("Create", type="primary"):
                try:
                    register_equipment_master_values(tag, ename, loc)
                    no = db.create_group(
                        issue_date, title, req or None, tag, ename, loc,
                        actor=ROLE, wr_nos=wrs, notes=notes,
                    )
                    done(
                        f"Created — {no}"
                        + (f" and linked {len(wrs)} Work Request(s)" if wrs else "")
                    )
                except ValueError as exc:
                    st.error(str(exc))

    @st.dialog("Manage Work Request Links", width="large")
    def dlg_link(group_no):
        st.markdown(f"Work Group: **{group_no}**")
        rows = db.query(
            "SELECT doc_no, doc_date, requesting_dept, description, notes, status, group_no "
            "FROM work_requests ORDER BY doc_date DESC, doc_no DESC"
        )
        for row in rows:
            row["requesting_dept"] = db.dept_en(row["requesting_dept"])
            row["status"] = db.WR_STATUS.get(row["status"], row["status"])

        linked = [row for row in rows if row.get("group_no") == group_no]
        unlinked = [row for row in rows if not row.get("group_no")]

        st.markdown("### Currently linked Work Requests")
        if linked:
            labels = {
                row["doc_no"]: (
                    f'{row["doc_no"]} | {row.get("requesting_dept") or "—"} | '
                    f'{row.get("description") or "—"}'
                )
                for row in linked
            }
            selected_unlink = st.selectbox(
                "Select a linked Work Request to remove from this Work Group",
                options=list(labels),
                format_func=lambda value: labels[value],
                key=f"wg_unlink_select_{group_no}",
            )
            selected_row = next(
                row for row in linked if row["doc_no"] == selected_unlink
            )
            if selected_row.get("notes"):
                st.caption(f'Notes: {selected_row["notes"]}')
            if st.button(
                f"✂️ Unlink {selected_unlink}",
                type="secondary",
                key=f"wg_unlink_btn_{group_no}",
            ):
                try:
                    db.link_to_group(selected_unlink, None, ROLE)
                    done(f"Unlinked {selected_unlink} from {group_no}")
                except ValueError as exc:
                    st.error(str(exc))
        else:
            st.info("No Work Requests are currently linked to this Work Group.")

        st.divider()
        st.markdown("### Link an unassigned Work Request")
        if unlinked:
            selected = table_pick(
                unlinked,
                {
                    "doc_no": "No.", "doc_date": "Date",
                    "requesting_dept": "Requester", "description": "Description",
                    "notes": "Notes", "status": "Status",
                },
                f"wg_link_tbl_{group_no}", height=260,
            )
            if selected:
                if selected.get("notes"):
                    st.info(f'Notes: {selected["notes"]}')
                if st.button(
                    f"🔗 Link {selected['doc_no']}",
                    type="primary",
                    key=f"wg_link_btn_{group_no}",
                ):
                    try:
                        db.link_to_group(selected["doc_no"], group_no, ROLE)
                        done(f"Linked {selected['doc_no']} to {group_no}")
                    except ValueError as exc:
                        st.error(str(exc))
        else:
            st.info("There are no unassigned Work Requests available to link.")

    return dlg_group, dlg_link
