"""Daily manpower and work-hours entry page for maintenance departments."""

def render_daily_work_hours(
    *, st, db, pd, date, role, maint_depts, select_department,
    manpower_labels, number_value, status_label, render_kpi_cards,
    rerun_page, actor_name, embedded=False,
):
    if not embedded:
        st.header("Daily Work Hours Entry")
    dept = role if role in maint_depts else select_department("Department", maint_depts, "hrs_dept", db.dept_en)
    # Daily entry is always recorded against the server date; users cannot select another date.
    d = date.today()
    day_type = db.get_daily_workday_type(d)
    st.caption(f"Work Date: {d.isoformat()} (set automatically)")

    approved_manpower = db.get_department_approved(dept)
    with st.expander("Manpower (Headcount)", expanded=False):
        st.caption(
            "Record the actual technicians and supervisors available. Enter technicians received from "
            "another department under Rent; the lending department records them under Other. Rent "
            "is separate from the Approved headcount. Classify all "
            "remaining approved personnel under Leave, Absent, Sick, Training, Shift Rest, or Other. "
            "The combined distribution must equal the Approved total every day. Contractors are "
            "recorded separately and are not included in Approved."
        )
        mp = db.get_manpower(d, dept)
        if day_type and day_type["day_type"] == "NON_WORKING":
            st.info(
                "Record actual technicians and supervisors present, then classify the "
                "remaining approved personnel under the appropriate categories, such as Shift Rest. "
                "The combined distribution must equal the Approved total. Normal daily capacity "
                "limits do not apply to emergency work on a non-working day."
            )
        st.caption(f"Approved Total — Technicians + Supervisors (administrator-controlled): {approved_manpower}")
        with st.form(f"mp_{dept}_{d}"):
            cols = st.columns(6)
            daily_fields = [k for k in db.MANPOWER_FIELDS if k != "approved"]
            vals = {k: cols[i % 6].number_input(manpower_labels[k], min_value=0, step=1,
                                                value=int(mp.get(k, 0) or 0))
                    for i, k in enumerate(daily_fields)}
            if st.form_submit_button("Save Manpower"):
                try:
                    db.save_manpower(d, dept, actor_dept=role, **vals)
                    st.success("Saved")
                    rerun_page()
                except ValueError as e:
                    st.error(str(e))


    capacity = db.get_daily_labor_capacity(d, dept)
    if capacity["has_manpower"] and day_type and day_type["day_type"] == "NORMAL":
        render_kpi_cards(st, [
            ("Technicians Present", capacity["technicians"], "Department technicians plus Rent technicians", "", "people"),
            ("Regular Hours Capacity", f'{capacity["capacity"]:g} h', "(Department technicians + Rent) × standard daily hours", "", "hours"),
            ("Regular TECH Hours Used", f'{capacity["used"]:g} h', "Regular technician hours recorded", "", "hours"),
            ("Remaining Capacity", f'{capacity["remaining"]:g} h', "Available regular hours remaining", "", "hours"),
            ("Supervisor Administrative Hours", f'{capacity["supervisor_admin_hours"]:g} h',
             f"Minimum: {capacity['supervisor_admin_target']:g} h · {capacity['supervisor_admin_status'] or '—'}", "", "hours"),
        ])
        available_personnel = capacity["own_technicians"] + capacity["supervisors"]
        if available_personnel < approved_manpower:
            shortage = approved_manpower - available_personnel
            st.warning(
                f"Available technicians and supervisors ({available_personnel}) are below "
                f"the approved total ({approved_manpower}) by {shortage} person(s)."
            )
    rows = db.daily_report(dept, d)
    st.subheader(f"Jobs — {db.dept_en(dept)} on {d.isoformat()}")
    if not rows:
        st.info("No pending or in-progress jobs for this department on this date. "
                "Issue a Job Card or Work Order first.")
        return
    st.caption("Record daily hours below. Work Order status and progress are editable separately; Job Cards have no status or progress fields.")

    code_of = {v: k for k, v in db.STATUS.items()}
    hcols = ("Workers", "SPV", "TECH", "OV.T", "CONT")
    base = pd.DataFrame([{
        "No.": r["doc_no"], "Type": r["doc_type"], "Equipment": r["equip"],
        "Description": r["description"],
        "Status": (("Closed" if r["status"] == "C" else "Open")
                   if r["doc_type"] == "JC" else status_label(r["status"])),
        "Progress %": None if r["doc_type"] == "JC" else int(r["progress"] or 0),
        "Workers": int(r["workers"] or 0), "SPV": float(r["spv"] or 0),
        "TECH": float(r["tech"] or 0), "OV.T": float(r["ot"] or 0),
        "CONT": float(r["cont"] or 0), "Notes": r["remarks"] or ""} for r in rows])
    wo_base = base[base["Type"] == "WO"].drop(columns=["Type"]).reset_index(drop=True)
    jc_all = base[base["Type"] == "JC"]
    jc_base = jc_all[jc_all["Status"] != "Closed"][
        ["No.", "Equipment", "Description", *hcols]
    ].reset_index(drop=True)
    jc_closed = jc_all[jc_all["Status"] == "Closed"][
        ["No.", "Equipment", "Description", "Status", *hcols, "Notes"]
    ].reset_index(drop=True)
    hrs = st.column_config.NumberColumn(min_value=0.0, step=0.5, format="%.1f")

    st.subheader("Work Orders")
    if not wo_base.empty:
        wo_edited = st.data_editor(
            wo_base, hide_index=True, width="stretch",
            key=f"hrs_wo_{dept}_{d}_{st.session_state.get('hrs_v', 0)}",
            disabled=["No.", "Equipment", "Description"],
            column_config={
                "Status": st.column_config.SelectboxColumn(options=list(db.STATUS.values()), required=True),
                "Progress %": st.column_config.NumberColumn(min_value=0, max_value=100, step=5),
                "Workers": st.column_config.NumberColumn(min_value=0, step=1),
                "SPV": hrs, "TECH": hrs, "OV.T": hrs, "CONT": hrs,
                "Notes": st.column_config.TextColumn()})
    else:
        wo_edited = wo_base

    st.subheader("Job Cards — Hours Only")
    if not jc_base.empty:
        jc_edited = st.data_editor(
            jc_base, hide_index=True, width="stretch",
            key=f"hrs_jc_{dept}_{d}_{st.session_state.get('hrs_v', 0)}",
            disabled=["No.", "Equipment", "Description"],
            column_config={
                "Workers": st.column_config.NumberColumn(min_value=0, step=1),
                "SPV": hrs, "TECH": hrs, "OV.T": hrs, "CONT": hrs})
    else:
        jc_edited = jc_base
    if not jc_closed.empty:
        st.caption("Closed Job Cards — hours are read-only after Production closure.")
        st.dataframe(jc_closed, hide_index=True, width="stretch")

    # Daily labor summary includes open and closed documents.
    edited_hours = pd.concat(
        [wo_edited[list(hcols)], jc_edited[list(hcols)], jc_closed[list(hcols)]],
        ignore_index=True)
    spv_total = number_value(edited_hours["SPV"].sum())
    tech_total = number_value(edited_hours["TECH"].sum())
    ot_total = number_value(edited_hours["OV.T"].sum())
    cont_total = number_value(edited_hours["CONT"].sum())
    total = spv_total + tech_total + ot_total + cont_total
    render_kpi_cards(st, [
        ("Supervisor Hours", f"{spv_total:g} h", "Supervisor hours recorded for this date", "", "people"),
        ("Technician Hours", f"{tech_total:g} h", "Technician execution hours recorded", "", "hours"),
        ("Overtime Hours", f"{ot_total:g} h", "Overtime hours recorded", "", "hours"),
        ("Contractor Hours", f"{cont_total:g} h", "Contractor hours recorded", "", "people"),
        ("Total Hours", f"{total:g} h", "Combined hours across all workforce categories", "", "hours"),
    ])
    st.caption(f"Work Orders: {len(wo_edited)} · Open Job Cards: {len(jc_edited)} · Closed Job Cards: {len(jc_closed)}")

    if st.button("Save Daily Hours", type="primary", key=f"save_{dept}_{d}"):
        saved, errors, warns = 0, [], []
        for edited, original, is_wo in (
            (wo_edited, wo_base, True), (jc_edited, jc_base, False)
        ):
            for i in range(len(edited)):
                new, old = edited.iloc[i], original.iloc[i]
                job = new["No."]
                try:
                    hours = [number_value(new[c]) for c in hcols]
                    if hours != [number_value(old[c]) for c in hcols]:
                        db.set_daily_labor(job, d, int(hours[0]), *hours[1:],
                                            actor=actor_name, actor_dept=role)
                        saved += 1
                    if is_wo:
                        if sum(hours[1:]) > 0 and new["Status"] == db.STATUS["P"]:
                            warns.append(f"{job}: Hours were recorded for a job that is still Pending")
                        if (new["Status"] != old["Status"]
                                or int(number_value(new["Progress %"])) != int(old["Progress %"])
                                or (new["Notes"] or "") != (old["Notes"] or "")):
                            db.set_job_status(job, code_of[new["Status"]],
                                              int(number_value(new["Progress %"])),
                                              new["Notes"] or None, d, actor=role)
                            saved += 1
                except ValueError as e:
                    errors.append(f"{job}: {e}")
        for e in errors:
            st.error(e)
        for w in warns:
            st.warning(w)
        if saved:
            st.session_state["hrs_v"] = st.session_state.get("hrs_v", 0) + 1
        if saved and not errors and not warns:
            st.success("Saved")
            rerun_page()
        elif saved and not errors:
            st.success("Saved")
        elif not saved and not errors:
            st.info("No changes to save.")

# ----------------------------------------------------------------------------
# طلب الخدمة SR
# ----------------------------------------------------------------------------
