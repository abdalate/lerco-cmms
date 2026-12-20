"""Home page for a Production requesting department."""

from datetime import date as date_type


def _age(start, today):
    try:
        return max(0, (today - date_type.fromisoformat(str(start)[:10])).days) if start else 0
    except (TypeError, ValueError):
        return 0


def _active_pending(events):
    """Return the current pending event, cleared by a subsequent start/resume."""
    pending = None
    for event in events or []:
        name = event.get("event")
        if name == "JOB_PENDING":
            pending = event
        elif name in ("JOB_STARTED", "JOB_REOPENED"):
            pending = None
    return pending


def render_production_home(
    *, st, db, date, dept, show_df, table_height,
):
    """Render a compact, read-only request-tracking home for Production."""
    today = date_type.today()
    wrs = db.query(
        "SELECT * FROM work_requests WHERE requesting_dept=? ORDER BY doc_date DESC,doc_no DESC",
        (dept,),
    )
    numbers = [row["doc_no"] for row in wrs]
    jobs, services, inspections = [], [], []
    if numbers:
        marks = ",".join("?" for _ in numbers)
        args = tuple(numbers)
        jobs = db.query(f"SELECT * FROM jobs WHERE wr_no IN ({marks})", args)
        services = db.query(f"SELECT * FROM service_requests WHERE wr_no IN ({marks})", args)
        inspections = db.query(f"SELECT * FROM inspection_reports WHERE wr_no IN ({marks})", args)

    docs_by_wr = {}
    docs = [("WO" if x.get("doc_type") == "WO" else "JC", x) for x in jobs]
    docs += [("SR", x) for x in services] + [("TIR", x) for x in inspections]
    for kind, item in docs:
        docs_by_wr.setdefault(item.get("wr_no"), []).append((kind, item))

    docnos = [item.get("doc_no") for _, item in docs if item.get("doc_no")]
    events = {}
    if docnos:
        marks = ",".join("?" for _ in docnos)
        for event in db.query(
            f"SELECT doc_no,ts,event,note FROM events WHERE doc_no IN ({marks}) ORDER BY ts,id",
            tuple(docnos),
        ):
            events.setdefault(event["doc_no"], []).append(dict(event))

    st.header(f"{db.dept_en(dept)} — Home")
    st.caption(f"Maintenance request status · {today.strftime('%d %b %Y')}")

    request_rows = []
    attention = []
    counts = {
        "all": len(wrs), "review": 0, "open": 0, "suspended": 0,
        "acceptance": 0, "returned": 0, "completed": 0,
    }

    for wr in wrs:
        wr_docs = docs_by_wr.get(wr.get("doc_no"), [])
        latest_return = None
        pending_event = None
        awaiting_acceptance = None
        open_docs = []
        for kind, item in wr_docs:
            history = events.get(item.get("doc_no"), [])
            if history and history[-1].get("event") in ("JOB_RETURNED", "SR_RETURNED"):
                candidate = history[-1]
                if latest_return is None or str(candidate.get("ts") or "") > str(latest_return.get("ts") or ""):
                    latest_return = candidate
            pending = _active_pending(history) if kind == "WO" else None
            if pending and (pending_event is None or str(pending.get("ts") or "") > str(pending_event.get("ts") or "")):
                pending_event = pending
            if kind in ("WO", "SR") and item.get("status") == "C" and not item.get("accepted_date"):
                if awaiting_acceptance is None:
                    awaiting_acceptance = item
            if kind in ("WO", "JC", "SR") and item.get("status") in ("P", "O"):
                open_docs.append(item)
            elif kind == "TIR" and (item.get("status") in ("P", "O") or
                                    (item.get("status") == "C" and not item.get("sent_at"))):
                open_docs.append(item)

        # One mutually exclusive status per Work Request prevents double-counting.
        if latest_return or wr.get("status") == "REJECTED":
            key, status = "returned", "Returned — Action Required"
            reason = (
                (latest_return.get("note") if latest_return else None)
                or wr.get("reject_reason")
                or "Request returned for Production follow-up"
            )
            status_date = latest_return.get("ts") if latest_return else wr.get("reviewed_at") or wr.get("doc_date")
        elif pending_event:
            key, status = "suspended", "Suspended / Pending"
            reason = pending_event.get("note") or "Execution is pending"
            status_date = pending_event.get("ts")
        elif open_docs:
            key, status = "open", "Open for Execution"
            reason = ""
            status_date = wr.get("doc_date")
        elif awaiting_acceptance:
            key, status = "acceptance", "Completed — Awaiting Production Acceptance"
            reason = "Review completion and record acceptance"
            status_date = awaiting_acceptance.get("completed_at") or awaiting_acceptance.get("doc_date")
        elif wr.get("status") in ("NEW", "STUDY"):
            key, status = "review", (
                "New — Awaiting Planning Review" if wr.get("status") == "NEW"
                else "Under Planning Review"
            )
            reason = wr.get("notes") or ""
            status_date = wr.get("doc_date")
        else:
            key, status = "completed", "Completed"
            reason = ""
            status_date = wr.get("doc_date")

        counts[key] += 1
        linked = [item.get("doc_no") for _, item in wr_docs if item.get("doc_no")]
        equipment = db.equipment_label(
            wr.get("tag_no"), wr.get("equipment_name"), wr.get("location")
        ) or "—"
        age = _age(wr.get("doc_date"), today)
        request_rows.append({
            "wr_no": wr.get("doc_no"), "date": wr.get("doc_date") or "—",
            "equipment": equipment, "description": wr.get("description") or "",
            "status": status, "execution_docs": ", ".join(linked) or "—",
            "age_days": age, "priority": wr.get("priority") or "—",
        })

        # Attention is reserved for cases requiring a Production follow-up or decision.
        if key in ("returned", "acceptance", "suspended") or (
            key == "review" and wr.get("status") == "NEW"
        ):
            attention.append({
                "wr_no": wr.get("doc_no"), "equipment": equipment,
                "status": status, "reason": reason or status,
                "age_days": _age(status_date, today),
            })

    attention.sort(key=lambda row: (-row["age_days"], row["wr_no"] or ""))
    request_rows.sort(key=lambda row: (row["date"], row["wr_no"] or ""), reverse=True)

    st.subheader("Needs Attention")
    attention_columns = {
        "wr_no": "WR No.", "equipment": "Equipment", "status": "Current Status",
        "reason": "Reason / Required Follow-up", "age_days": "Age (Days)",
    }
    if attention:
        show_df(
            attention, attention_columns,
            height=table_height(min(len(attention), 8), 320),
            filter_rows=False, auto_fit=tuple(attention_columns.values()),
        )
    else:
        st.info("No requests currently require Production follow-up.")

    st.subheader("Work Requests")
    filters = [
        ("all", "All Requests"), ("review", "Planning Review"),
        ("open", "Open for Execution"), ("suspended", "Suspended"),
        ("acceptance", "Awaiting Acceptance"), ("returned", "Returned"),
        ("completed", "Completed"),
    ]
    state_key = "production_home_request_filter"
    if state_key not in st.session_state:
        st.session_state[state_key] = "all"
    button_cols = st.columns(len(filters))
    for column, (key, label) in zip(button_cols, filters):
        with column:
            selected = st.session_state[state_key] == key
            button_label = f"{'✓ ' if selected else ''}{label} ({counts[key]})"
            if st.button(button_label, key=f"production_filter_{key}", use_container_width=True):
                st.session_state[state_key] = key

    selected_filter = st.session_state[state_key]
    filtered_rows = request_rows
    if selected_filter != "all":
        # Filter by the mutually exclusive status assigned to each Work Request.
        labels = {
            "review": ("New — Awaiting Planning Review", "Under Planning Review"),
            "open": ("Open for Execution",),
            "suspended": ("Suspended / Pending",),
            "acceptance": ("Completed — Awaiting Production Acceptance",),
            "returned": ("Returned — Action Required",),
            "completed": ("Completed",),
        }
        allowed = labels[selected_filter]
        filtered_rows = [row for row in request_rows if row["status"] in allowed]

    request_columns = {
        "wr_no": "WR No.", "date": "Date", "equipment": "Equipment",
        "description": "Description", "status": "Current Status",
        "execution_docs": "Execution Document(s)", "age_days": "Age (Days)",
        "priority": "Priority",
    }
    if filtered_rows:
        show_df(
            filtered_rows, request_columns,
            height=table_height(min(len(filtered_rows), 10), 400),
            filter_rows=False, auto_fit=tuple(request_columns.values()),
        )
    else:
        st.info("No Work Requests match the selected status.")
