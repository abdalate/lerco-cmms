"""Detailed read-only dashboard for a maintenance department."""


def render_department_dashboard(
    *, st, pd, db, date, dept, render_annual_plan_dashboard,
    render_kpi_cards, render_completion_bar, show_df, table_height,
):
    """Render department KPIs, daily manpower, and open work orders."""
    today = date.today()
    st.header(f"{db.dept_en(dept)} — Department Dashboard")
    st.caption("Department KPIs include Work Orders and direct Job Cards assigned to this department.")
    render_annual_plan_dashboard(maint_dept=dept)

    doc_counts = db.query(
        """SELECT doc_type, status, COUNT(*) AS n FROM jobs
           WHERE exec_dept=? AND doc_type IN ('WO','JC')
           GROUP BY doc_type, status""", (dept,))
    summary = {"WO": {}, "JC": {}}
    for row in doc_counts:
        summary.setdefault(row["doc_type"], {})[row["status"]] = int(row["n"] or 0)

    def doc_total(kind):
        return sum(summary.get(kind, {}).values())

    def doc_open(kind):
        return sum(n for status, n in summary.get(kind, {}).items() if status != "C")

    wo_total, jc_total = doc_total("WO"), doc_total("JC")
    wo_completed = summary.get("WO", {}).get("C", 0)
    wo_pending = summary.get("WO", {}).get("P", 0)
    wo_progress = summary.get("WO", {}).get("O", 0)
    wo_completion = (wo_completed / wo_total * 100) if wo_total else 0.0
    jc_today = db.query(
        "SELECT COUNT(*) AS issued, "
        "SUM(CASE WHEN status='C' THEN 1 ELSE 0 END) AS completed "
        "FROM jobs WHERE exec_dept=? AND doc_type='JC' AND doc_date=?",
        (dept, today.isoformat()))[0]
    jc_issued_today = int(jc_today["issued"] or 0)
    jc_completed_today = int(jc_today["completed"] or 0)

    mp = db.get_manpower(today, dept)
    labor = db.query(
        """SELECT COALESCE(SUM(l.spv_hours),0) AS spv,
                  COALESCE(SUM(l.tech_hours),0) AS tech,
                  COALESCE(SUM(l.ot_hours),0) AS ot,
                  COALESCE(SUM(l.cont_hours),0) AS cont
           FROM labor_log l JOIN jobs j ON j.doc_no=l.job_no
           WHERE j.exec_dept=? AND l.work_date=?""", (dept, today.isoformat()))[0]
    capacity = db.get_daily_labor_capacity(today, dept)

    st.subheader("Work Orders")
    render_kpi_cards(st, [
        ("Total Work Orders", wo_total, "Work orders assigned to this department", "", "work"),
        ("Open Work Orders", doc_open("WO"), "Work orders not yet completed", "", "clock"),
        ("Completed", wo_completed, "Work orders closed successfully", "", "check"),
        ("Pending", wo_pending, "Work orders awaiting execution", "", "clock"),
        ("In Progress", wo_progress, "Work orders currently being executed", "blue", "work"),
        ("Work Order Completion Rate", f"{wo_completion:.1f}%", "Completed work orders as a share of total", "", "check"),
    ])
    if wo_total:
        st.progress(wo_completion / 100)

    st.subheader("Job Cards — Daily Activity")
    render_kpi_cards(st, [
        ("Job Cards Issued Today", jc_issued_today, "Job cards issued on the selected date", "", "request"),
        ("Job Cards Completed Today", jc_completed_today, "Job cards completed on the selected date", "", "check"),
    ])

    st.subheader("Work Order Completion Rate")
    chart_rows = []
    for label, total, completed_count in (("Work Orders", wo_total, wo_completed),):
        if total:
            completed_pct = completed_count / total * 100
            chart_rows.extend([
                {"Document Type": label, "Status": "Completed",
                 "Percentage": completed_pct, "Count": completed_count, "Total": total},
                {"Document Type": label, "Status": "Remaining",
                 "Percentage": 100 - completed_pct, "Count": total - completed_count, "Total": total},
            ])
    if chart_rows:
        render_completion_bar(st, pd, chart_rows, height=135)
    else:
        st.info("No Work Orders or Job Cards are assigned to this department yet.")

    st.subheader(f"Manpower & Hours — {today.isoformat()}")
    render_kpi_cards(st, [
        ("Approved Technicians", mp.get("approved", 0), "Approved technician strength for this department", "", "people"),
        ("Technicians Present", mp.get("technicians", 0), "Technicians recorded as present today", "", "people"),
        ("Regular Hours Capacity", f'{capacity["capacity"]:g} h', "Present technicians × standard daily hours", "", "hours"),
        ("Regular Technician Hours Used", f'{capacity["used"]:g} h', "Regular technician hours recorded today", "", "hours"),
    ])
    if int(mp.get("technicians", 0) or 0) < int(mp.get("approved", 0) or 0):
        st.warning(f'Technician attendance is below approved strength by {int(mp.get("approved",0))-int(mp.get("technicians",0))} technician(s).')
    render_kpi_cards(st, [
        ("Supervisor Hours", f'{labor["spv"]:g} h', "Supervisor hours recorded today", "", "people"),
        ("Technician Hours", f'{labor["tech"]:g} h', "Technician execution hours recorded today", "", "hours"),
        ("Overtime Hours", f'{labor["ot"]:g} h', "Overtime hours recorded today", "", "hours"),
        ("Contractor Hours", f'{labor["cont"]:g} h', "Contractor hours recorded today", "", "people"),
        ("Total Hours Today", f'{sum(float(labor[k] or 0) for k in ("spv","tech","ot","cont")):g} h', "Combined hours across workforce categories today", "", "hours"),
    ])

    st.subheader("Open Work Orders & Job Cards")
    open_rows = db.query(
        """SELECT doc_no, doc_type, doc_date, description, status, progress, est_hours
           FROM jobs WHERE exec_dept=? AND doc_type='WO' AND status!='C'
           ORDER BY doc_date, doc_no""", (dept,))
    show_df(open_rows, {"doc_no":"Document No.","doc_date":"Issue Date",
                        "description":"Description","status":"Status","progress":"Progress %",
                        "est_hours":"Estimated Hours"})
