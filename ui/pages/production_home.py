"""Home page for a Production requesting department."""

from datetime import date as date_type


def _age(start, today):
    try:
        return max(0, (today - date_type.fromisoformat(str(start)[:10])).days) if start else 0
    except (TypeError, ValueError):
        return 0


def render_production_home(
    *, st, db, date, dept, render_kpi_cards, render_my_requests,
    show_df, table_height,
):
    """Render read-only operational queues for the signed-in Production department."""
    today = date.today()
    today_iso = today.isoformat()
    wrs = db.query(
        "SELECT * FROM work_requests WHERE requesting_dept=? ORDER BY doc_date DESC,doc_no DESC",
        (dept,),
    )
    numbers = [row["doc_no"] for row in wrs]
    counts = {row["status"]: int(row["n"] or 0) for row in db.query(
        "SELECT status,COUNT(*) n FROM work_requests WHERE requesting_dept=? GROUP BY status",
        (dept,),
    )}
    jobs, services, inspections = [], [], []
    if numbers:
        marks = ",".join("?" for _ in numbers)
        args = tuple(numbers)
        jobs = db.query(f"SELECT * FROM jobs WHERE wr_no IN ({marks})", args)
        services = db.query(f"SELECT * FROM service_requests WHERE wr_no IN ({marks})", args)
        inspections = db.query(f"SELECT * FROM inspection_reports WHERE wr_no IN ({marks})", args)

    st.header(f"{db.dept_en(dept)} — Home")
    st.caption(f"Current operational status · {today.strftime('%d %b %Y')}")
    open_wo = sum(1 for x in jobs if x.get("doc_type") == "WO" and (x.get("status") != "C" or not x.get("accepted_date")))
    open_sr = sum(1 for x in services if x.get("status") != "C" or not x.get("accepted_date"))
    today_jc = [x for x in jobs if x.get("doc_type") == "JC" and x.get("doc_date") == today_iso]
    render_kpi_cards(st, [
        ("Total Work Requests", sum(counts.values()), "All requests submitted by this department", "", "request"),
        ("New Requests", counts.get("NEW", 0), "Requests awaiting Planning review", "", "clock"),
        ("Under Review", counts.get("STUDY", 0), "Requests currently under assessment", "gold", "clock"),
        ("Open Work Orders", open_wo, "Work orders linked to this department's requests", "", "work"),
        ("Open Service Requests", open_sr, "Service requests linked to this department's requests", "", "request"),
    ])
    render_kpi_cards(st, [
        ("Job Cards Issued Today", len(today_jc), "Job cards issued today", "", "request"),
        ("Job Cards Completed Today", sum(1 for x in today_jc if x.get("status") == "C"), "Job cards completed today", "", "check"),
    ])

    docs = [("WO" if x.get("doc_type") == "WO" else "JC", x) for x in jobs]
    docs += [("SR", x) for x in services] + [("TIR", x) for x in inspections]
    docnos = [x.get("doc_no") for _, x in docs if x.get("doc_no")]
    events = {}
    if docnos:
        marks = ",".join("?" for _ in docnos)
        for event in db.query(
            f"SELECT doc_no,ts,event,note FROM events WHERE doc_no IN ({marks}) ORDER BY ts,id",
            tuple(docnos),
        ):
            events.setdefault(event["doc_no"], []).append(dict(event))

    attention, execution = [], []
    for kind, x in docs:
        history = events.get(x.get("doc_no"), [])
        returned = next((e for e in reversed(history) if e.get("event") in ("JOB_RETURNED", "SR_RETURNED")), None)
        if kind in ("WO", "SR") and x.get("status") == "C" and not x.get("accepted_date"):
            stage, start, note = "Awaiting Requester Acceptance", x.get("completed_at"), x.get("remarks") or x.get("notes") or ""
        elif returned:
            stage, start, note = "Returned — Action Required", returned.get("ts"), returned.get("note") or x.get("remarks") or x.get("notes") or ""
        else:
            stage = start = note = None
        if stage:
            attention.append({
                "doc_no": x.get("doc_no"), "date": x.get("doc_date") or "—",
                "description": x.get("description") or x.get("scope") or "",
                "priority": x.get("priority") or "—", "stage": stage,
                "age_days": _age(start, today), "notes": note,
            })

        if kind in ("WO", "JC", "SR"):
            is_open = x.get("status") != "C" or not x.get("accepted_date")
            stage = {"P": "Issued — Awaiting Execution", "O": "In Progress",
                     "C": "Awaiting Requester Acceptance" if not x.get("accepted_date") else "Accepted"}.get(x.get("status"), "—")
        else:
            is_open = x.get("status") != "C" or not x.get("sent_at")
            stage = {"P": "Awaiting Inspection", "O": "Inspection in Progress",
                     "C": "Awaiting Report Dispatch" if not x.get("sent_at") else "Report Dispatched"}.get(x.get("status"), "—")
        if is_open:
            execution.append({
                "doc_no": x.get("doc_no"), "type": kind, "date": x.get("doc_date") or "—",
                "equipment": db.equipment_label(x.get("tag_no"), x.get("equipment_name"), x.get("location")) or "—",
                "description": x.get("description") or x.get("scope") or "",
                "stage": stage, "priority": x.get("priority") or "—",
                "notes": x.get("remarks") or x.get("notes") or x.get("reason") or "",
            })

    for x in wrs:
        if x.get("status") == "NEW":
            attention.append({
                "doc_no": x["doc_no"], "date": x.get("doc_date") or "—",
                "description": x.get("description") or "", "priority": x.get("priority") or "—",
                "stage": "Awaiting Planning Review", "age_days": _age(x.get("doc_date"), today),
                "notes": x.get("notes") or "",
            })

    followup = []
    for x in wrs:
        if x.get("accepted_date"):
            continue
        followup.append({
            "doc_no": x["doc_no"], "date": x.get("doc_date") or "—",
            "description": x.get("description") or "",
            "stage": {"NEW": "Awaiting Planning Review", "STUDY": "Under Planning Review",
                      "SERVICE": "Service Request Issued", "CONVERTED": "Execution Documents Issued"}.get(x.get("status"), x.get("status") or "—"),
            "age_days": _age(x.get("doc_date"), today),
            "priority": x.get("priority") or "—", "notes": x.get("notes") or "",
        })

    attention.sort(key=lambda x: (-x["age_days"], x["doc_no"] or ""))
    execution.sort(key=lambda x: (x["date"], x["doc_no"] or ""))
    followup.sort(key=lambda x: (x["date"], x["doc_no"] or ""))

    def table(title, rows, columns, empty):
        st.subheader(title)
        if not rows:
            st.info(empty)
            return
        show_df(rows, columns, height=table_height(min(len(rows), 10), 400),
                filter_rows=False, auto_fit=tuple(columns.values()))

    table("Needs Attention", attention, {
        "doc_no": "Document No.", "date": "Date", "description": "Description",
        "priority": "Priority", "stage": "Attention Status", "age_days": "Age (Days)", "notes": "Notes",
    }, "No documents currently require attention.")

    left, right = st.columns(2)
    with left:
        table("Open Execution Documents", execution, {
            "doc_no": "Document No.", "type": "Type", "date": "Date", "equipment": "Equipment",
            "description": "Description", "stage": "Stage", "priority": "Priority", "notes": "Notes",
        }, "No open execution documents.")
    with right:
        table("Work Requests Follow-up", followup, {
            "doc_no": "Document No.", "date": "Date", "description": "Description",
            "stage": "Stage", "age_days": "Age (Days)", "priority": "Priority", "notes": "Notes",
        }, "No open Work Requests require follow-up.")

    st.divider()
    render_my_requests(read_only=True)
