"""Daily maintenance report for maintenance departments."""

from datetime import datetime, time

from services.work_order_state import (
    active_pending_event, active_pending_since, work_order_state,
)


def render_maintenance_daily_report(
    *, st, pd, date, db, role, maint_depts, select_department,
    manpower_labels, render_kpi_cards, report_builder, show_df, actor_name=None,
):
    st.header("Daily Report")
    c1, c2 = st.columns(2)
    dept = role if role in maint_depts else select_department(
        "Department", maint_depts, "dly_dept", db.dept_en
    )
    d = c2.date_input("Report Date", date.today())

    day_type = db.get_daily_workday_type(d)
    if day_type:
        label = db.DAILY_WORKDAY_TYPE_LABELS[day_type["day_type"]]
        st.info(f"Day Type: {label}")
        if day_type["day_type"] == "NON_WORKING":
            st.caption(
                "The combined technician and supervisor headcount remains reconciled against the Approved total. "
                "Normal daily capacity limits do not apply; actual emergency work hours remain reportable."
            )
    else:
        st.warning("No shared day type has been recorded for this date.")
    mp = db.get_manpower(d, dept)
    st.subheader("Manpower (Headcount)")
    st.dataframe(
        pd.DataFrame([{manpower_labels[k]: mp.get(k, 0) for k in db.MANPOWER_FIELDS}]),
        hide_index=True, width="stretch"
    )
    st.caption("Technicians, supervisors, and other attendance categories are reconciled against the Approved total on all day types. Contractors are recorded separately.")
    if day_type and day_type["day_type"] == "NON_WORKING":
        st.info(
            "Non-working day: normal operational capacity limits are not applied. "
            "The recorded manpower distribution remains part of the daily record."
        )


    capacity = db.get_daily_labor_capacity(d, dept)
    if day_type and day_type["day_type"] == "NORMAL":
        st.subheader("Available Daily Work Hours")
        render_kpi_cards(st, [
            ("Technicians Available", f"{capacity['capacity']:g} h",
             f"{capacity['own_technicians']} department + {capacity['rent_technicians']} Rent × {capacity['shift_hours']:g} h", "", "people"),
            ("Contractors Available", f"{capacity['contractor_capacity']:g} h",
             f"{capacity['contractors']} contractors × {capacity['shift_hours']:g} h", "", "people"),
            ("Supervisor Standard Hours", f"{capacity['supervisor_capacity']:g} h",
             f"{capacity['supervisors']} supervisors × {capacity['shift_hours']:g} h/shift", "", "people"),
            ("Supervisor Administrative Hours", f"{capacity['supervisor_admin_hours']:g} h",
             f"Minimum {capacity['supervisor_admin_target']:g} h · {capacity['supervisor_admin_status']}", "", "hours"),
        ])
        st.caption("Supervisor technical participation is recorded separately as SPV; regular SPV hours are deducted from administrative hours. Overtime does not reduce administrative hours.")
    elif day_type and day_type["day_type"] == "NON_WORKING":
        st.info(
            "This is a non-working day. Manpower remains reconciled against Approved; "
            "normal daily capacity limits do not apply. Actual hours below represent emergency work, if any."
        )
    else:
        st.warning(
            "The day type is not classified. Manpower distribution remains reconciled against "
            "Approved; normal capacity evaluation is withheld until Admin reviews this date."
        )

    rows = db.daily_report(dept, d)
    wo_numbers = [
        row.get("doc_no") for row in rows
        if row.get("doc_type") == "WO" and row.get("doc_no")
    ]
    events_by_doc = {}
    for offset in range(0, len(wo_numbers), 400):
        chunk = wo_numbers[offset:offset + 400]
        marks = ",".join("?" for _ in chunk)
        for event in db.query(
            f"SELECT doc_no,ts,event,field,note,new_value FROM events "
            f"WHERE doc_no IN ({marks}) AND substr(ts,1,10)<=? "
            "AND event IN ('JOB_PENDING','WO_MATERIALS_UNAVAILABLE','JOB_STARTED',"
            "'JOB_REOPENED','JOB_STATUS','JOB_ACCEPTED','JOB_RETURNED') ORDER BY ts,id",
            (*chunk, d.isoformat()),
        ):
            events_by_doc.setdefault(event.get("doc_no"), []).append(event)
    try:
        suspension_threshold_days = float(db.get_setting("suspension_alert_days") or 14)
    except (TypeError, ValueError):
        suspension_threshold_days = 14.0
    report_cutoff = datetime.combine(d, time.max)
    for row in rows:
        if row.get("doc_type") != "WO":
            continue
        history = events_by_doc.get(row.get("doc_no"), [])
        accepted_event_found = False
        accepted_at = None
        for event in history:
            name = event.get("event")
            if name == "JOB_ACCEPTED":
                accepted_event_found = True
                accepted_at = event.get("ts")
            elif accepted_event_found and (
                name in ("JOB_RETURNED", "JOB_REOPENED")
                or (name == "JOB_STATUS" and event.get("new_value") != "C")
            ):
                accepted_at = None
        if accepted_event_found:
            row["accepted_date"] = (
                str(accepted_at)[:10] if accepted_at else None
            )
        # When the event stream has no historical acceptance entry, preserve
        # the legacy acceptance date already clipped by database.daily_report().
        auto_closed_at = row.get("auto_closed_at")
        if auto_closed_at and str(auto_closed_at)[:10] > d.isoformat():
            row["auto_closed_at"] = None
        row["status_label"] = work_order_state(
            row, active_pending_since(history), active_pending_event(history),
            long_suspended_after_days=suspension_threshold_days,
            as_of=report_cutoff,
        )[0]
    st.subheader(f"Jobs — {db.dept_en(dept)} on {d.isoformat()}")
    view = [
        dict(
            r,
            status=("Closed" if r["status"] == "C" else "Open")
                   if r["doc_type"] == "JC" else r.get("status_label", r["status"]),
            cat_pm="*" if r["category"] == "PM" else "",
            cat_cm="*" if r["category"] == "CM" else "",
            cat_pd="*" if r["category"] == "PD" else "",
        )
        for r in rows
    ]
    show_df(view, {
        "doc_no": "W.O & J.C", "equip": "Equipment / Tag",
        "description": "Description", "status": "Status",
        "start_date": "Started", "end_date": "End Date",
        "progress": "Progress %", "spv": "SPV", "tech": "TECH",
        "ot": "OV.T", "cont": "CONT", "cat_pm": "PM", "cat_cm": "CM",
        "cat_pd": "PD", "remarks": "Notes"
    })
    spv_total = sum((r["spv"] or 0) for r in rows)
    tech_total = sum((r["tech"] or 0) for r in rows)
    ot_total = sum((r["ot"] or 0) for r in rows)
    cont_total = sum((r["cont"] or 0) for r in rows)
    total = spv_total + tech_total + ot_total + cont_total
    if capacity.get("is_non_working_day"):
        if total > 0:
            st.warning(f"Emergency work recorded on this non-working day: {total:g} actual hours.")
        else:
            st.info("No emergency work hours were recorded on this non-working day.")
    st.subheader("Consumed Man-Hours Breakdown")
    consumed_metrics = [
        ("Supervisor Used", f"{spv_total:g} h", "Supervisor hours in this daily report", "", "hours"),
        ("Technician Hours", f"{tech_total:g} h", "Technician execution hours in this daily report", "", "hours"),
        ("Overtime Hours", f"{ot_total:g} h", "Overtime hours in this daily report", "", "hours"),
        ("Contractor Hours", f"{cont_total:g} h", "Contractor hours in this daily report", "", "people"),
        ("Total Hours", f"{total:g} h", "Combined man-hours for the selected date", "", "hours"),
    ]
    if day_type and day_type["day_type"] == "NORMAL":
        consumed_metrics[0:0] = [
            ("Supervisor Standard Hours", f"{capacity['supervisor_limit']:g} h",
             f"{capacity['supervisors']} supervisors × {capacity['shift_hours']:g} h/day", "", "people"),
            ("Supervisor Remaining", f"{capacity['supervisor_remaining']:g} h",
             "Regular technical SPV hours remaining within standard shift", "", "hours"),
            ("Administrative Hours", f"{capacity['supervisor_admin_hours']:g} h",
             f"Minimum {capacity['supervisor_admin_target']:g} h · {capacity['supervisor_admin_status']}", "", "hours"),
        ]
    render_kpi_cards(st, consumed_metrics)
    xlsx = report_builder(dept, d, rows, mp)
    file_name = f"Daily_Report_{db.dept_en(dept)}_{d.isoformat()}.xlsx"
    st.download_button(
        "Download Report (Excel)", xlsx,
        file_name=file_name,
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        type="primary", on_click=db.archive_report_version,
        args=("DAILY", dept, d, d, file_name, xlsx, actor_name or role,
              "Archived when downloaded"),
    )
