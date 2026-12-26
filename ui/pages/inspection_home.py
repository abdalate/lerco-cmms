"""Home page for the Technical Inspection department."""


def render_inspection_home(*, st, db, date, render_kpi_cards, render_inspection_page):
    """Render Inspection KPIs and delegate the inspection register to its page renderer."""
    rows = db.list_tirs()
    today = date.today().isoformat()
    open_rows = [r for r in rows if not r.get("sent_at")]
    overdue = [r for r in open_rows if r.get("due_date") and r["due_date"] < today]
    counts = {k: sum(1 for r in rows if r["status"] == k) for k in ("P", "O", "C")}
    st.header("Technical Inspection — Home")
    st.caption(f"Key operational indicators · {today}")
    render_kpi_cards(st, [
        ("Total Inspection Requests", len(rows), "All technical inspection requests", "", "request"),
        ("Awaiting Inspection", counts["P"], "Requests waiting for Inspection action", "", "clock"),
        ("Inspection in Progress", counts["O"], "Requests currently being inspected", "blue", "work"),
        ("All Reports Submitted", counts["C"], "Requests where every required report has been submitted", "", "check"),
        ("Overdue Requests", len(overdue), "Open requests past their required date", "", "alert"),
    ])
    st.divider()
    render_inspection_page(read_only=True)
