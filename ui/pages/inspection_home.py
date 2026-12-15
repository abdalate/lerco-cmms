"""Home page for the Technical Inspection department."""


def render_inspection_home(*, st, db, date, render_kpi_cards, render_inspection_page, render_home_daily_workday_settings=None):
    """Render Inspection KPIs and delegate the inspection register to its page renderer."""
    rows = db.list_tirs()
    today = date.today().isoformat()
    open_rows = [r for r in rows if r["status"] != "C"]
    overdue = [r for r in open_rows if r.get("due_date") and r["due_date"] < today]
    counts = {k: sum(1 for r in rows if r["status"] == k) for k in ("P", "O", "C")}
    st.header("Technical Inspection — Home")
    st.caption(f"Key operational indicators · {today}")
    if render_home_daily_workday_settings:
        render_home_daily_workday_settings()
    render_kpi_cards(st, [
        ("Total Inspection Requests", len(rows), "All technical inspection requests", "", "request"),
        ("Awaiting Inspection", counts["P"], "Requests waiting for Inspection action", "", "clock"),
        ("Inspection in Progress", counts["O"], "Requests currently being inspected", "blue", "work"),
        ("Reports Issued", counts["C"], "Requests with reports issued", "", "check"),
        ("Overdue Requests", len(overdue), "Open requests past their required date", "", "alert"),
    ])
    st.divider()
    render_inspection_page(read_only=True)
