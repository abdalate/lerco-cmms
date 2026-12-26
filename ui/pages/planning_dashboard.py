"""Detailed read-only overview dashboard for Maintenance Planning."""

from datetime import datetime

from services.work_order_state import (
    active_pending_event, active_pending_since, work_order_state,
)


def render_planning_dashboard(
    *, st, pd, db, date, cdb, render_annual_plan_dashboard,
    render_kpi_cards, render_bar_chart, fmt_status, show_df, table_height,
):
    """Render the existing Planning overview without changing its workflow."""
    today = date.today()
    ov = cdb("planning_overview")
    groups = cdb("list_groups", False)

    wr_counts = {r["status"]: int(r["n"] or 0) for r in db.query(
        "SELECT status, COUNT(*) n FROM work_requests GROUP BY status")}
    wr_pending = wr_counts.get("NEW", 0)
    wr_study = wr_counts.get("STUDY", 0)
    wr_converted = wr_counts.get("CONVERTED", 0) + wr_counts.get("SERVICE", 0)
    wr_rejected = wr_counts.get("REJECTED", 0)
    wr_total = sum(wr_counts.values())

    wo_jobs = db.query(
        "SELECT * FROM jobs WHERE doc_type='WO' ORDER BY exec_dept, doc_date, doc_no"
    )
    pending_doc_nos = [
        row["doc_no"] for row in wo_jobs
        if row.get("status") == "P" and row.get("doc_no")
    ]
    events_by_doc = {}
    for offset in range(0, len(pending_doc_nos), 400):
        chunk = pending_doc_nos[offset:offset + 400]
        marks = ",".join("?" for _ in chunk)
        events = db.query(
            f"SELECT doc_no, ts, event, field, note, actor, new_value FROM events "
            f"WHERE doc_no IN ({marks}) AND event IN "
            "('JOB_PENDING','WO_MATERIALS_UNAVAILABLE','JOB_STARTED','JOB_REOPENED','JOB_STATUS') "
            "ORDER BY ts,id",
            tuple(chunk),
        )
        for event in events:
            events_by_doc.setdefault(event.get("doc_no"), []).append(event)

    try:
        suspension_threshold_days = float(db.get_setting("suspension_alert_days") or 14)
    except (TypeError, ValueError):
        suspension_threshold_days = 14.0
    wo_states = {}
    wo_counts_by_dept_status = {}
    for row in wo_jobs:
        history = events_by_doc.get(row.get("doc_no"), [])
        status_label, state_key = work_order_state(
            row, active_pending_since(history), active_pending_event(history),
            long_suspended_after_days=suspension_threshold_days,
            as_of=datetime.now(),
        )
        wo_states[row.get("doc_no")] = state_key
        key = (row.get("exec_dept"), status_label or "Complete")
        wo_counts_by_dept_status[key] = wo_counts_by_dept_status.get(key, 0) + 1
    wo_rows = [
        {"exec_dept": dept, "status": status, "n": count}
        for (dept, status), count in sorted(wo_counts_by_dept_status.items())
    ]
    wo_total = len(wo_jobs)
    wo_open = sum(1 for row in wo_jobs if wo_states.get(row.get("doc_no")) != "closed")
    wo_completed = sum(1 for row in wo_jobs if row.get("status") == "C")

    sr_rows = db.query("SELECT status, COUNT(*) n FROM service_requests GROUP BY status")
    sr_counts = {r["status"]: int(r["n"] or 0) for r in sr_rows}
    sr_total = sum(sr_counts.values())
    sr_open = sum(n for status, n in sr_counts.items() if status != "C")
    sr_completed = sr_counts.get("C", 0)

    group_total = len(groups)
    group_in_progress = sum(1 for g in groups if g["status"] == "O")
    group_pending = sum(1 for g in groups if g["status"] == "P")
    group_progress = (sum(float(g.get("progress") or 0) for g in groups) / group_total
                      if group_total else 0)

    st.header("Maintenance Planning — Overview Dashboard")
    st.caption(f"Detailed operational analysis · {today.isoformat()}")
    render_annual_plan_dashboard()

    st.subheader("Work Request Pipeline")
    render_kpi_cards(st, [
        ("Total Work Requests", wr_total, "All work requests in the system", "", "request"),
        ("New / Pending Review", wr_pending, "Requests awaiting initial review", "", "clock"),
        ("Under Study", wr_study, "Requests being assessed by Planning", "gold", "clock"),
        ("Converted to WO / SR", wr_converted, "Requests converted to execution documents", "blue", "work"),
        ("Rejected", wr_rejected, "Requests not accepted for execution", "", "alert"),
    ], columns=5, top_margin=14)

    st.subheader("Execution Documents")
    render_kpi_cards(st, [
        ("Total Work Orders", wo_total, "All work orders issued", "", "work"),
        ("Open Work Orders", wo_open, "Work Orders not finally closed; includes completed orders awaiting requester acceptance", "", "clock"),
        ("Total Service Requests", sr_total, "All service requests issued", "", "request"),
        ("Open Service Requests", sr_open, "Service requests not yet completed", "", "clock"),
    ])

    st.subheader("Work Groups — Overall Progress")
    render_kpi_cards(st, [
        ("Active Work Groups", group_total, "Work groups currently registered", "", "people"),
        ("Not Started", group_pending, "Work groups awaiting execution", "", "clock"),
        ("In Progress", group_in_progress, "Work groups with execution underway", "blue", "work"),
        ("Average Progress", f"{group_progress:.1f}%" if group_total else "—", "Mean recorded progress across work groups", "", "check"),
    ])

    t1, t2, t3, t4 = st.tabs([
        "Work Request Status", "Work Orders by Department",
        "Service Request Status", "Work Group Progress"
    ])
    with t1:
        rows = [{"Status": label, "Count": count} for label, count in [
            ("New", wr_pending), ("Under Study", wr_study),
            ("Converted", wr_converted), ("Rejected", wr_rejected)] if count]
        if rows:
            render_bar_chart(st, pd, rows, "Status", "Count", height=320,
                                 chart_width=850, bar_size=60,
                                 chart_background="#FFFFFF", band_padding_inner=0.0)
        else:
            st.info("No Work Requests recorded.")
    with t2:
        if wo_rows:
            chart_rows = [{"Department": db.dept_en(r["exec_dept"]),
                "Status": r["status"], "Work Orders": int(r["n"])}
                for r in wo_rows]
            render_bar_chart(st, pd, chart_rows, "Department", "Work Orders",
                                 color_col="Status",
                                 color_domain=["Complete", "Awaiting Acceptance", "Needs Planning Review",
                                               "In Progress", "Long Suspended", "Suspended", "Pending", "New"],
                                 color_range=["#4E7A3E", "#79A9D1", "#C68D54", "#A6CC3A",
                                              "#B56B39", "#D8A34D", "#87957D", "#C9D6C7"],
                                 height=330, chart_width=850, bar_size=60,
                                 chart_background="#FFFFFF", band_padding_inner=0.0)
        else:
            st.info("No Work Orders recorded.")
        st.caption(f"Execution complete: {wo_completed} · Not yet closed: {wo_open} · "
            f"Average response time: {ov['avg_response_h'] if ov['avg_response_h'] is not None else '—'} hours")
    with t3:
        rows = [{"Status": fmt_status(status), "Count": count}
                for status, count in sorted(sr_counts.items()) if count]
        if rows:
            render_bar_chart(st, pd, rows, "Status", "Count", height=320,
                                 chart_width=850, bar_size=60,
                                 chart_background="#FFFFFF", band_padding_inner=0.0)
        else:
            st.info("No Service Requests recorded.")
        st.caption(f"Completed Service Requests: {sr_completed} · Open: {sr_open}")
    with t4:
        if groups:
            group_rows = [{"Work Group": g["group_no"], "Work Description": g["title"],
                "Status": fmt_status(g["status"]),
                "Overall Progress (%)": float(g.get("progress") or 0),
                "Work Requests": len(g.get("wrs", [])), "Documents": len(g.get("docs", []))}
                for g in groups]
            group_df = pd.DataFrame(group_rows).sort_values(
                ["Overall Progress (%)", "Work Group"], ascending=[True, True])
            st.dataframe(group_df, hide_index=True, width="stretch",
                height=table_height(len(group_df), 460),
                column_config={"Overall Progress (%)": st.column_config.ProgressColumn(
                    min_value=0, max_value=100, format="%.1f%%")})
            st.caption("Overall progress is weighted by estimated document duration. "
                "Individual document progress is available in Work Groups and the Daily Report.")
        else:
            st.info("No active Work Groups recorded.")

    st.divider()
    st.subheader("Current Planning Follow-up")
    render_kpi_cards(st, [
        ("Work Requests Awaiting Review", wr_pending + wr_study, "New and under-study requests", "", "clock"),
        ("Open Work Orders", wo_open, "Work orders not yet completed", "", "work"),
        ("Open Service Requests", sr_open, "Service requests awaiting completion", "", "request"),
    ])
    if ov["open_wo"]:
        st.caption(f"Open Work Order backlog: {ov['backlog_hours']:g} estimated hours · "
                   f"{ov['aged']} Work Orders older than 14 days.")
