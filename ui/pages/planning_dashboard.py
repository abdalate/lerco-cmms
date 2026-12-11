"""Detailed read-only overview dashboard for Maintenance Planning."""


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

    wo_rows = db.query(
        """SELECT exec_dept, status, COUNT(*) AS n FROM jobs
           WHERE doc_type='WO' GROUP BY exec_dept, status
           ORDER BY exec_dept, status""")
    wo_total = sum(int(r["n"] or 0) for r in wo_rows)
    wo_open = sum(int(r["n"] or 0) for r in wo_rows if r["status"] != "C")
    wo_completed = sum(int(r["n"] or 0) for r in wo_rows if r["status"] == "C")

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
        ("Open Work Orders", wo_open, "Work orders not yet completed", "", "clock"),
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
                "Status": fmt_status(r["status"]), "Work Orders": int(r["n"])}
                for r in wo_rows]
            render_bar_chart(st, pd, chart_rows, "Department", "Work Orders",
                                 color_col="Status", color_domain=["Completed", "In Progress", "Pending"],
                                 color_range=["#4E7A3E", "#A6CC3A", "#87957D"],
                                 height=330, chart_width=850, bar_size=60,
                                 chart_background="#FFFFFF", band_padding_inner=0.0)
        else:
            st.info("No Work Orders recorded.")
        st.caption(f"Completed Work Orders: {wo_completed} · Open Work Orders: {wo_open} · "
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
