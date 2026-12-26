"""Read-only dashboard for a Production department."""

from datetime import datetime

from services.work_order_state import (
    active_pending_event, active_pending_since, work_order_state,
)


def _production_work_order_label(state_key, state_label):
    """Show requesters whether execution started without exposing readiness internals."""
    if state_key in ("awaiting_readiness", "readiness_blocked"):
        return "Not Started"
    return state_label


def render_production_dashboard(
    *, st, pd, db, dept, cdb, render_annual_plan_dashboard,
    render_kpi_cards, render_bar_chart, show_df, table_height, fmt_status,
):
    """Render the Production dashboard using dependencies supplied by app.py."""
    dept_name = db.dept_en(dept)
    wrs = db.query(
        "SELECT * FROM work_requests WHERE requesting_dept=? ORDER BY doc_date DESC, doc_no DESC",
        (dept,))
    wr_nos = [w["doc_no"] for w in wrs]
    wr_counts = {r["status"]: int(r["n"] or 0) for r in db.query(
        "SELECT status, COUNT(*) n FROM work_requests WHERE requesting_dept=? GROUP BY status",
        (dept,))}
    wr_total = sum(wr_counts.values())
    new_count = wr_counts.get("NEW", 0)
    study_count = wr_counts.get("STUDY", 0)

    if wr_nos:
        marks = ",".join("?" for _ in wr_nos)
        jobs = db.query(
            f"SELECT * FROM jobs WHERE doc_type='WO' AND (requesting_dept=? OR wr_no IN ({marks})) "
            "ORDER BY doc_date DESC, doc_no DESC", [dept] + wr_nos)
        srs = db.query(
            f"SELECT * FROM service_requests WHERE (requesting_dept=? OR wr_no IN ({marks})) "
            "ORDER BY doc_date DESC, doc_no DESC", [dept] + wr_nos)
    else:
        jobs = db.query(
            "SELECT * FROM jobs WHERE doc_type='WO' AND requesting_dept=? ORDER BY doc_date DESC, doc_no DESC",
            (dept,))
        srs = db.query(
            "SELECT * FROM service_requests WHERE requesting_dept=? ORDER BY doc_date DESC, doc_no DESC",
            (dept,))

    pending_wo_numbers = [
        row.get("doc_no") for row in jobs
        if row.get("status") == "P" and row.get("doc_no")
    ]
    work_order_events = {}
    for offset in range(0, len(pending_wo_numbers), 400):
        chunk = pending_wo_numbers[offset:offset + 400]
        marks = ",".join("?" for _ in chunk)
        for event in db.query(
            f"SELECT doc_no,ts,event,new_value FROM events "
            f"WHERE doc_no IN ({marks}) AND event IN "
            "('JOB_PENDING','WO_MATERIALS_UNAVAILABLE','JOB_STARTED','JOB_REOPENED','JOB_STATUS') "
            "ORDER BY ts,id",
            tuple(chunk),
        ):
            work_order_events.setdefault(event.get("doc_no"), []).append(event)
    try:
        suspension_threshold_days = float(db.get_setting("suspension_alert_days") or 14)
    except (TypeError, ValueError):
        suspension_threshold_days = 14.0

    wo_states = {}
    wo_labels = {}
    for job in jobs:
        history = work_order_events.get(job.get("doc_no"), [])
        label, state_key = work_order_state(
            job, active_pending_since(history), active_pending_event(history),
            long_suspended_after_days=suspension_threshold_days,
            as_of=datetime.now(),
        )
        wo_states[job.get("doc_no")] = state_key
        wo_labels[job.get("doc_no")] = _production_work_order_label(state_key, label)
    wo_open = sum(1 for j in jobs if wo_states.get(j.get("doc_no")) != "closed")
    wo_done = sum(1 for j in jobs if j.get("status") == "C")
    sr_open = sum(1 for x in srs if x["status"] != "C")
    sr_done = sum(1 for x in srs if x["status"] == "C")

    st.header(f"{dept_name} — Department Dashboard")
    st.caption(f"Read-only operational overview for {dept_name}. Data is restricted to this requesting department.")
    render_annual_plan_dashboard(prod_dept=dept)
    all_groups_for_dept = cdb("list_groups", True)
    dept_groups_for_kpi = [
        g for g in all_groups_for_dept
        if g.get("requesting_dept") == dept
        or any(w.get("requesting_dept") == dept for w in g.get("wrs", []))
    ]
    render_kpi_cards(st, [
        ("Work Requests", wr_total, "Requests submitted by this department", "", "request"),
        ("New / Under Review", new_count + study_count, "Requests awaiting or undergoing review", "", "clock"),
        ("Open Work Orders", wo_open, "Work orders not finally closed; includes completed orders awaiting requester acceptance", "", "work"),
        ("Open Service Requests", sr_open, "Service requests awaiting completion", "", "request"),
        ("Active Work Groups", sum(1 for g in dept_groups_for_kpi if g.get("status") != "C"), "Work groups linked to this department and still active", "", "people"),
    ])

    st.divider()
    left, right = st.columns(2)
    with left:
        st.subheader("Work Request Status")
        wr_labels = {"NEW": "New", "STUDY": "Under Review", "CONVERTED": "Converted to WO",
                     "SERVICE": "Converted to Service", "REJECTED": "Rejected"}
        wr_data = [{"Status": wr_labels.get(code, code), "Requests": wr_counts.get(code, 0)}
                   for code in wr_labels]
        show_df(wr_data, height=220)
        if wr_total:
            render_bar_chart(st, pd, wr_data, "Status", "Requests", height=190)
    with right:
        st.subheader("Work Orders by Maintenance Department")
        wo_by_dept = {}
        production_state_order = [
            "Not Started", "In Progress", "Suspended", "Long Suspended",
            "Awaiting Acceptance", "Needs Planning Review", "Complete",
        ]
        for j in jobs:
            code = j.get("exec_dept") or "Other"
            wo_by_dept.setdefault(code, {label: 0 for label in production_state_order})
            label = wo_labels.get(j.get("doc_no"), "Not Started")
            wo_by_dept[code][label] = wo_by_dept[code].get(label, 0) + 1
        wo_data = [{"Maintenance Department": db.dept_en(code), **vals}
                   for code, vals in sorted(wo_by_dept.items())]
        if wo_data:
            chart_rows = [
                {"Maintenance Department": row["Maintenance Department"],
                 "Status": status, "Work Orders": row[status]}
                for row in wo_data for status in production_state_order
                if row.get(status)
            ]
            render_bar_chart(st, pd, chart_rows, "Maintenance Department", "Work Orders",
                             color_col="Status", color_domain=production_state_order,
                             color_range=["#C9D6C7", "#A6CC3A", "#D8A34D", "#B56B39",
                                          "#79A9D1", "#C68D54", "#4E7A3E"],
                             height=220)
        else:
            st.info("No Work Orders have been issued for this department.")

    st.divider()
    left, right = st.columns(2)
    with left:
        st.subheader("External Service Requests")
        sr_counts = {}
        for service in srs:
            sr_counts[service["status"]] = sr_counts.get(service["status"], 0) + 1
        sr_labels = {"P": "Pending", "O": "In Progress", "C": "Completed"}
        sr_data = [{"Status": sr_labels.get(code, code), "Requests": sr_counts.get(code, 0)}
                   for code in ("P", "O", "C")]
        show_df(sr_data, height=180)
        if srs:
            render_bar_chart(st, pd, sr_data, "Status", "Requests", height=180)
        else:
            st.info("No external Service Requests have been recorded.")
    with right:
        st.subheader("Work Order Summary")
        wo_status_counts = {}
        for job in jobs:
            label = wo_labels.get(job.get("doc_no"), "Not Started")
            wo_status_counts[label] = wo_status_counts.get(label, 0) + 1
        wo_data_status = [
            {"Status": label, "Work Orders": wo_status_counts.get(label, 0)}
            for label in (
                "Not Started", "In Progress", "Suspended", "Long Suspended",
                "Awaiting Acceptance", "Needs Planning Review", "Complete",
            )
            if wo_status_counts.get(label, 0)
        ]
        show_df(wo_data_status, height=220)

    st.divider()
    st.subheader("Work Groups & Overall Progress")
    all_groups = all_groups_for_dept
    dept_groups = []
    for group in all_groups:
        group_wrs = [w for w in group.get("wrs", [])
                     if w.get("requesting_dept") == dept]
        if group.get("requesting_dept") == dept or group_wrs:
            docs = [doc for w in group_wrs for doc in w.get("children", [])]
            group_view = dict(group)
            group_view["department_wrs"] = group_wrs
            group_view["department_docs"] = docs
            group_view["department_progress"] = db.calc_progress(docs) if docs else 0
            dept_groups.append(group_view)

    active_groups = [g for g in dept_groups if g.get("status") != "C"]
    if dept_groups:
        group_rows = [{
            "Work Group": g["group_no"], "Title": g["title"],
            "Status": fmt_status(g.get("status")),
            "Group Overall Progress %": g.get("progress", 0),
            "Department Progress %": g["department_progress"],
            "Work Requests": len(g["department_wrs"]),
            "Documents": len(g["department_docs"])
        } for g in dept_groups]
        show_df(group_rows, height=table_height(len(group_rows), 360))
        if active_groups:
            st.metric("Active Work Groups", len(active_groups))
        for group in dept_groups:
            with st.expander(
                f"{group['group_no']} — {group['title']} · "
                f"Department {group['department_progress']}% / Overall {group.get('progress', 0)}%"
            ):
                st.caption(
                    f"Department progress: {group['department_progress']}% · "
                    f"Overall Work Group progress: {group.get('progress', 0)}%"
                )
                docs = group["department_docs"]
                if docs:
                    doc_rows = [{
                        "Document": d.get("doc_no"), "Type": d.get("kind"),
                        "Executing Department": d.get("party") or
                            (db.dept_en(d.get("dept")) if d.get("dept") else "External Service"),
                        "Status": (
                            wo_labels.get(d.get("doc_no"), "Not Started")
                            if d.get("kind") == "WO" else fmt_status(d.get("status"))
                        ),
                        "Progress %": 100 if d.get("status") == "C" else (d.get("progress") or 0),
                        "Estimated Hours": d.get("est_hours") or 0
                    } for d in docs]
                    show_df(doc_rows, height=table_height(len(doc_rows), 260))
                    st.progress(max(0, min(100, group["department_progress"])) / 100)
                else:
                    st.info("No execution documents have been issued for this Work Group yet.")
    else:
        st.info("No Work Groups are currently linked to this department.")

    st.divider()
    st.subheader("Recent Work Requests")
    if wrs:
        request_rows = [{
            "Request": w["doc_no"], "Date": w["doc_date"],
            "Description": w["description"],
            "Requested Executor": db.dept_en(w["exec_dept"]),
            "Status": db.WR_STATUS.get(w["status"], w["status"])
        } for w in wrs[:30]]
        show_df(request_rows, height=table_height(len(request_rows), 360))
    else:
        st.info("No Work Requests have been submitted by this department.")
