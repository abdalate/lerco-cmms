"""Master Data page rendering."""


def render_master_data(*, st, db, role, dlg_equipment, record_browser, show_df, table_height, done):
    h = st.columns([8, 2])
    h[0].subheader("Master Data")
    if h[1].button("➕ Add Equipment", type="primary"):
        dlg_equipment()
    t1, t2, t3, t4 = st.tabs(["Equipment", "Approved Departments", "Executing Parties (Service Requests)",
                              "Report Settings"])
    with t1:
        eqs = db.list_equipment()
        for e in eqs:
            e["cls_ar"] = db.EQ_CLASSES.get(e["eq_class"], e["eq_class"]) if e["eq_class"] else ""
            e["dept_ar"] = db.dept_en(e["maint_dept"]) if e["maint_dept"] else ""
        sel, detail = record_browser(eqs, {"tag_no": "Tag No.", "name": "Name", "location": "Location",
                                           "cost_center": "Cost Center", "cls_ar": "Equipment Type",
                                           "dept_ar": "Maintenance Department"},
                                     "eq_tbl", title="Equipment List", height=340,
                                     panel_height=900, table_height=800)
        if sel:
            with detail:
                tag_no = sel.get("tag_no")
                equipment_name = sel.get("name") or "—"
                location = sel.get("location") or "—"
                history = db.equipment_history(tag_no) if tag_no else []

                # Equipment Identification
                st.markdown("**Equipment Identification**")
                identity_cols = st.columns(3)
                for col, label, value in (
                    (identity_cols[0], "Tag Number", tag_no or "—"),
                    (identity_cols[1], "Equipment Name", equipment_name),
                    (identity_cols[2], "Location", location),
                ):
                    col.caption(label)
                    col.markdown(f"**{value}**")

                # Basic Information
                st.markdown("**Basic Information**")
                basic_left, basic_right = st.columns(2)
                with basic_left:
                    st.caption("Equipment Type")
                    st.write(sel.get("cls_ar") or "—")
                    st.caption("Maintenance Department")
                    st.write(sel.get("dept_ar") or "—")
                    st.caption("Operating Department")
                    st.write(db.dept_en(sel.get("op_dept")) if sel.get("op_dept") else "—")
                with basic_right:
                    st.caption("Cost Center")
                    st.write(sel.get("cost_center") or "—")
                    st.caption("Description")
                    st.write(sel.get("description") or "—")

                with st.expander("Full Details", expanded=False):
                    full_details = [
                        ("Equipment ID", sel.get("id")),
                        ("Tag Number", tag_no),
                        ("Equipment Name", sel.get("name")),
                        ("Location", sel.get("location")),
                        ("Cost Center", sel.get("cost_center")),
                        ("Description", sel.get("description")),
                        ("Equipment Type", sel.get("eq_class")),
                        ("Maintenance Department", sel.get("maint_dept")),
                        ("Operating Department", sel.get("op_dept")),
                        ("Operating Hours", sel.get("run_hours")),
                        ("Overhaul Interval", sel.get("overhaul_interval")),
                        ("Last Overhaul Hours", sel.get("last_overhaul_hours")),
                        ("Last Overhaul Date", sel.get("last_overhaul_date")),
                        ("Vibration (mm/s)", sel.get("vibration")),
                        ("Condition", db.CONDITION.get(sel.get("condition"), sel.get("condition"))),
                        ("Readings Date", sel.get("readings_date")),
                    ]
                    for start_index in range(0, len(full_details), 2):
                        cols = st.columns(2)
                        for col, (label, value) in zip(cols, full_details[start_index:start_index + 2]):
                            with col:
                                st.caption(label)
                                st.write(value if value not in (None, "") else "—")

                readings_tab, history_tab = st.tabs(["Technical Readings", "Work History"])

                with readings_tab:
                    st.markdown("**Latest Technical Readings**")
                    reading_cols = st.columns(3)
                    readings = (
                        ("Operating Hours", sel.get("run_hours")),
                        ("Overhaul Interval", sel.get("overhaul_interval")),
                        ("Last Overhaul Hours", sel.get("last_overhaul_hours")),
                        ("Last Overhaul Date", sel.get("last_overhaul_date")),
                        ("Vibration (mm/s)", sel.get("vibration")),
                        ("Equipment Condition", db.CONDITION.get(
                            sel.get("condition"), sel.get("condition")
                        )),
                        ("Readings Date", sel.get("readings_date")),
                    )
                    for index, (label, value) in enumerate(readings):
                        col = reading_cols[index % 3]
                        with col:
                            st.caption(label)
                            st.write(value if value not in (None, "") else "—")

                with history_tab:
                    st.markdown(
                        f"**Work History — {tag_no or equipment_name}**"
                        " — Includes plan items that grouped this equipment with others."
                    )
                    if history:
                        show_df(
                            [dict(item, via="From Plan Item" if item["via_plan"] else "")
                             for item in history],
                            {"kind": "Type", "doc_no": "No.", "doc_date": "Date",
                             "status_ar": "Status", "plan_code": "Plan Code", "via": "Note"},
                            table_height(len(history), 300),
                        )
                    elif not tag_no:
                        st.caption(
                            "Work history lookup requires a Tag Number. "
                            "No Tag Number is registered for this equipment."
                        )
                    else:
                        st.caption("No documents recorded for this equipment yet.")
    with t2:
        show_df([{"Code": c, "Name": en, "Name": ar, "Type": k}
                 for c, en, ar, k in db.DEPARTMENTS])
    with t3:
        st.caption("List of parties assigned Service Requests. New parties are automatically added to the end of the "
                   "list when the first Service Request is assigned to them.")
        use = db.executor_usage()
        show_df(use, {"id": "No.", "name": "Executing Party", "total": "Service Requests",
                      "open": "Open"}, table_height(len(use), 360))
    with t4:
        st.caption("Targets and limits used by the monthly reports and the Job Card automatic closure time.")
        with st.form("settings_form", border=False):
            cur = {x["key"]: x for x in db.settings_all()}
            vals = {k: st.text_input(x["label"], value=str(x["value"]), key=f"set_{k}") for k, x in cur.items()}
            if st.form_submit_button("Save Settings", type="primary"):
                errs, n = [], 0
                for k, v in vals.items():
                    if v.strip() != str(cur[k]["value"]):
                        try:
                            db.set_setting(k, v, role)
                            n += 1
                        except ValueError as e:
                            errs.append(f"{cur[k]['label']}: {e}")
                for e in errs:
                    st.error(e)
                if n and not errs:
                    done(f"{n} setting(s) saved")


# ----------------------------------------------------------------------------
