"""Read-only dashboard for Inspection workload and preparation requirements."""

from datetime import date


def render_inspection_dashboard(*, st, pd, db, render_kpi_cards, render_bar_chart, show_df):
    """Render Inspection workload indicators, stage/type charts and preparation requirements."""
    rows = db.list_tirs()
    today = date.today().isoformat()
    # A submitted report still awaits Planning review and dispatch.
    # The inspection workflow closes only after it is sent to the requester.
    open_rows = [r for r in rows if not r.get("sent_at")]
    overdue = [r for r in open_rows if r.get("due_date") and r["due_date"] < today]
    stages = {}
    types = {}
    req_total = req_waiting = req_done = 0
    operation_total = 0
    report_rows = [report for row in rows for report in row.get("reports", [])]
    reports_waiting_dispatch = sum(
        1 for report in report_rows
        if report.get("status") == "SUBMITTED" and not report.get("sent_at")
    )
    for r in rows:
        stages[r["stage_ar"]] = stages.get(r["stage_ar"], 0) + 1
        for operation in r.get("inspection_requirements", []):
            operation_total += 1
            typ = operation.get("type")
            label = db.INSP_TYPES.get(typ, typ or "—")
            types[label] = types.get(label, 0) + 1
        for req in r.get("reqs", []):
            req_total += 1
            if not req.get("doc_no"):
                req_waiting += 1
            elif req.get("done"):
                req_done += 1

    st.header("Technical Inspection — Dashboard")
    st.caption("Read-only overview of inspection workload, request stages and preparation requirements.")
    render_kpi_cards(st, [
        ("Total Requests", len(rows), "All inspection requests recorded", "", "request"),
        ("Open Requests", len(open_rows), "Requests not yet closed", "", "clock"),
        ("Overdue Requests", len(overdue), "Open requests past their required date", "", "alert"),
        ("Inspection Operations", operation_total, "Inspection operations requested or defined for each request", "", "equipment"),
        ("Reports Awaiting Dispatch", reports_waiting_dispatch, "Submitted reports not yet sent by Planning", "", "clock"),
        ("Preparations Awaiting Planning Document", req_waiting, "Preparation requirements without a linked WO or SR", "", "clock"),
    ])

    left, right = st.columns(2)
    with left:
        st.subheader("Requests by Stage")
        if stages:
            render_bar_chart(
                st, pd, [{"Stage": label, "Requests": count} for label, count in stages.items()],
                "Stage", "Requests", height=210
            )
        else:
            st.info("No inspection requests available.")
    with right:
        st.subheader("Inspection Operations by Type")
        if types:
            render_bar_chart(
                st, pd, [{"Inspection Operation": label, "Count": count} for label, count in types.items()],
                "Inspection Operation", "Count", height=210
            )
        else:
            st.info("No inspection types recorded.")

    st.subheader("Preparation Requirements")
    st.dataframe(pd.DataFrame([
        {"Metric": "Total requirements", "Count": req_total},
        {"Metric": "Awaiting Planning document", "Count": req_waiting},
        {"Metric": "Completed linked documents", "Count": req_done},
        {"Metric": "Linked but not completed", "Count": req_total - req_waiting - req_done},
    ]), hide_index=True, width="stretch")
    if overdue:
        st.subheader("Overdue Inspection Requests")
        show_df(overdue, {
            "doc_no": "No.", "doc_date": "Issue Date", "due_date": "Required By",
            "equip": "Equipment", "types_ar": "Inspection Types",
            "priority": "Priority", "stage_ar": "Stage"
        })
