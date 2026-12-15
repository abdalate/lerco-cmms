"""Home page for a Production requesting department."""


def render_production_home(*, st, db, date, dept, render_kpi_cards, render_my_requests, render_home_daily_workday_settings=None):
    """Render concise Production KPIs and the department's request register."""
    counts = {r["status"]: int(r["n"] or 0) for r in db.query(
        "SELECT status, COUNT(*) n FROM work_requests WHERE requesting_dept=? GROUP BY status",
        (dept,))}
    wr_nos = [r["doc_no"] for r in db.query(
        "SELECT doc_no FROM work_requests WHERE requesting_dept=?", (dept,))]
    if wr_nos:
        marks = ",".join("?" for _ in wr_nos)
        wo = db.query(
            f"SELECT COUNT(*) n FROM jobs WHERE doc_type='WO' AND status!='C' "
            f"AND (requesting_dept=? OR wr_no IN ({marks}))", [dept] + wr_nos)[0]["n"]
        sr = db.query(
            f"SELECT COUNT(*) n FROM service_requests WHERE status!='C' "
            f"AND (requesting_dept=? OR wr_no IN ({marks}))", [dept] + wr_nos)[0]["n"]
    else:
        wo = db.query("SELECT COUNT(*) n FROM jobs WHERE doc_type='WO' AND status!='C' "
                      "AND requesting_dept=?", (dept,))[0]["n"]
        sr = db.query("SELECT COUNT(*) n FROM service_requests WHERE status!='C' "
                      "AND requesting_dept=?", (dept,))[0]["n"]

    wr_marks = ",".join("?" for _ in wr_nos)
    if wr_nos:
        jc_rows = db.query(
            f"SELECT doc_no, doc_date, status FROM jobs WHERE doc_type='JC' "
            f"AND (requesting_dept=? OR wr_no IN ({wr_marks}))", [dept] + wr_nos)
    else:
        jc_rows = db.query(
            "SELECT doc_no, doc_date, status FROM jobs WHERE doc_type='JC' AND requesting_dept=?",
            (dept,))
    today_iso = date.today().isoformat()
    jc_issued_today = sum(1 for j in jc_rows if j["doc_date"] == today_iso)
    jc_completed_today = sum(1 for j in jc_rows if j["doc_date"] == today_iso and j["status"] == "C")

    st.header(f"{db.dept_en(dept)} — Home")
    st.caption(f"Key operational indicators · {today_iso}")
    if render_home_daily_workday_settings:
        render_home_daily_workday_settings()
    render_kpi_cards(st, [
        ("Total Work Requests", sum(counts.values()), "All requests submitted by this department", "", "request"),
        ("New Requests", counts.get("NEW", 0), "Requests awaiting Planning review", "", "clock"),
        ("Under Review", counts.get("STUDY", 0), "Requests currently under assessment", "gold", "clock"),
        ("Open Work Orders", int(wo or 0), "Work orders not yet completed", "", "work"),
        ("Open Service Requests", int(sr or 0), "Service requests not yet completed", "", "request"),
    ])
    render_kpi_cards(st, [
        ("Job Cards Issued Today", jc_issued_today, "Job cards issued today", "", "request"),
        ("Job Cards Completed Today", jc_completed_today, "Job cards completed today", "", "check"),
    ])
    st.divider()
    render_my_requests(read_only=True)
