"""Home page for a Production requesting department."""

from datetime import date as date_type


def _as_day(value):
    if not value:
        return None
    try:
        return date_type.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def _age(start, today):
    start_day = _as_day(start)
    return max(0, (today - start_day).days) if start_day else 0


def _latest_unresolved_return(history, return_event, execution_events):
    """Keep a return active until a later execution-related event is recorded."""
    returned = None
    for event in history or []:
        if event.get("event") == return_event:
            returned = event
        elif returned and event.get("event") in execution_events:
            returned = None
    return returned


def _active_pending(history):
    """Return the current WO pending event, cleared by a later start/resume."""
    pending = None
    for event in history or []:
        name = event.get("event")
        if name in ("JOB_PENDING", "WO_MATERIALS_UNAVAILABLE"):
            if pending is None:
                pending = event
        elif name in ("JOB_STARTED", "JOB_REOPENED"):
            pending = None
    return pending


def _display_doc_status(kind, item, history, today):
    """Translate internal document state into the small Production-facing vocabulary."""
    returned = _latest_unresolved_return(
        history,
        "JOB_RETURNED" if kind in ("WO", "JC") else "SR_RETURNED",
        (
            {"JOB_COMPLETED", "JOB_STATUS", "JOB_PROGRESS", "JOB_STARTED",
             "JOB_REOPENED", "LABOR_RECORDED", "LABOR_UPDATED"}
            if kind in ("WO", "JC")
            else {"SR_COMPLETED", "SR_STATUS", "SR_PROGRESS"}
        ),
    )
    if returned:
        return "Returned", returned.get("ts")

    status = item.get("status")
    if kind == "WO":
        pending = _active_pending(history)
        if status == "O":
            return "In Progress", None
        if status == "P":
            if pending or item.get("stock_checked"):
                return "Suspended", pending.get("ts") if pending else item.get("updated_at") or item.get("doc_date")
            return "Not Started", None
        if status == "C":
            completed = item.get("completed_at") or item.get("end_date") or item.get("doc_date")
            return ("Completed Today", completed) if _as_day(completed) == today else (None, completed)

    elif kind == "JC":
        if status == "C":
            if item.get("close_reason"):
                return None, item.get("completed_at") or item.get("doc_date")
            completed = item.get("completed_at") or item.get("end_date") or item.get("doc_date")
            return ("Completed Today", completed) if _as_day(completed) == today else (None, completed)
        if status == "O":
            return "In Progress", None
        if status == "P":
            return "Not Started", None

    elif kind == "SR":
        if status == "C":
            completed = next(
                (event.get("ts") for event in reversed(history or [])
                 if event.get("event") == "SR_COMPLETED"),
                item.get("doc_date"),
            )
            return ("Completed Today", completed) if _as_day(completed) == today else (None, completed)
        if status == "O":
            return "In Progress", None
        if status == "P":
            suspended = next(
                (event for event in reversed(history or [])
                 if event.get("event") == "SR_PENDING"),
                None,
            )
            return ("Suspended", suspended.get("ts")) if suspended else ("Not Started", None)

    elif kind == "TIR":
        if status == "O":
            return "In Progress", None
        if status == "P":
            return "Not Started", None
        if status == "C":
            completed = item.get("sent_at")
            return ("Completed Today", completed) if _as_day(completed) == today else (None, completed)

    return None, None


def render_production_home(*, st, db, date, dept, show_df, table_height):
    """Render a read-only daily Production overview of requests and plant activities."""
    today = date_type.today()
    st.header(f"{db.dept_en(dept)} — Home")
    st.caption(f"Daily maintenance overview · {today.strftime('%d %b %Y')}")

    # Production's own requests: show their Planning journey, not internal maintenance steps.
    wrs = db.query(
        "SELECT * FROM work_requests WHERE requesting_dept=? "
        "ORDER BY doc_date DESC,doc_no DESC",
        (dept,),
    )
    wr_numbers = [row.get("doc_no") for row in wrs if row.get("doc_no")]
    wr_children = {}
    if wr_numbers:
        marks = ",".join("?" for _ in wr_numbers)
        args = tuple(wr_numbers)
        for kind, sql in (
            ("WO", f"SELECT * FROM jobs WHERE doc_type='WO' AND wr_no IN ({marks})"),
            ("JC", f"SELECT * FROM jobs WHERE doc_type='JC' AND wr_no IN ({marks})"),
            ("SR", f"SELECT * FROM service_requests WHERE wr_no IN ({marks})"),
            ("TIR", f"SELECT * FROM inspection_reports WHERE wr_no IN ({marks})"),
        ):
            for item in db.query(sql, args):
                wr_children.setdefault(item.get("wr_no"), []).append((kind, item))

    request_rows = []
    for wr in wrs:
        status_code = wr.get("status")
        linked = wr_children.get(wr.get("doc_no"), [])
        if status_code == "REJECTED":
            status = "Returned"
        elif status_code == "NEW":
            status = "New"
        elif status_code == "STUDY":
            status = "Under Review"
        elif status_code in ("CONVERTED", "SERVICE") or linked:
            status = "Issued for Execution"
        elif status_code == "CLOSED":
            if _as_day(wr.get("accepted_date")) != today:
                continue
            status = "Completed Today"
        else:
            status = "Under Review"
        request_rows.append({"wr_no": wr.get("doc_no") or "—", "status": status})

    # Plant activities are not restricted to requests submitted by Production.
    # External-paper requests are excluded because they are not internal plant requests.
    maintenance_depts = tuple(db.dept_codes("MAINTENANCE") or [])
    activity_items = []
    if maintenance_depts:
        marks = ",".join("?" for _ in maintenance_depts)
        activity_items.extend(
            ("WO" if row.get("doc_type") == "WO" else "JC", row)
            for row in db.query(
                f"SELECT * FROM jobs WHERE exec_dept IN ({marks}) "
                "AND (requesting_dept IS NULL OR requesting_dept<>'OTH') "
                "ORDER BY doc_date DESC,doc_no DESC",
                maintenance_depts,
            )
        )
    activity_items.extend(
        ("SR", row) for row in db.query(
            "SELECT * FROM service_requests "
            "WHERE (requesting_dept IS NULL OR requesting_dept<>'OTH') "
            "ORDER BY doc_date DESC,doc_no DESC"
        )
    )
    activity_items.extend(
        ("TIR", row) for row in db.query(
            "SELECT * FROM inspection_reports "
            "WHERE (wr_no IS NULL OR wr_no NOT IN "
            "(SELECT doc_no FROM work_requests WHERE requesting_dept='OTH')) "
            "ORDER BY doc_date DESC,doc_no DESC"
        )
    )

    activity_docnos = [item.get("doc_no") for _, item in activity_items if item.get("doc_no")]
    events_by_doc = {}
    if activity_docnos:
        marks = ",".join("?" for _ in activity_docnos)
        for event in db.query(
            f"SELECT doc_no,ts,event,note FROM events WHERE doc_no IN ({marks}) ORDER BY ts,id",
            tuple(activity_docnos),
        ):
            events_by_doc.setdefault(event.get("doc_no"), []).append(dict(event))

    threshold = db.get_setting("suspension_alert_days")
    try:
        threshold_days = max(1, float(threshold))
    except (TypeError, ValueError):
        threshold_days = 14.0

    activity_rows = []
    attention_by_doc = {}
    counts = {
        "not_started": 0, "in_progress": 0, "suspended": 0,
        "completed_today": 0, "returned": 0,
    }

    for kind, item in activity_items:
        doc_no = item.get("doc_no")
        history = events_by_doc.get(doc_no, [])

        # Acceptance remains an outstanding requester action after the one-day
        # completion entry has disappeared from Maintenance Activities.
        if kind in ("WO", "SR") and item.get("status") == "C" and not item.get("accepted_date"):
            if kind == "WO" and item.get("auto_closed_at"):
                pass
            else:
                completion_event = (
                    next((event.get("ts") for event in reversed(history)
                          if event.get("event") in ("JOB_COMPLETED", "SR_COMPLETED")), None)
                )
                completion_date = (
                    item.get("completed_at") or item.get("end_date")
                    or completion_event or item.get("doc_date")
                )
                attention_by_doc[(kind, doc_no)] = {
                    "doc_no": doc_no or "—",
                    "status": "Awaiting Acceptance",
                    "age_days": _age(completion_date, today),
                }

        status, status_date = _display_doc_status(kind, item, history, today)
        if not status:
            continue

        counts[{
            "Not Started": "not_started",
            "In Progress": "in_progress",
            "Suspended": "suspended",
            "Completed Today": "completed_today",
            "Returned": "returned",
        }[status]] += 1

        activity_rows.append({"doc_no": doc_no or "—", "status": status})

        if status == "Returned":
            attention_by_doc[(kind, doc_no)] = {
                "doc_no": doc_no or "—", "status": "Returned",
                "age_days": _age(status_date, today),
            }
        elif status == "Suspended" and kind == "WO":
            pending = _active_pending(history)
            pending_start = pending.get("ts") if pending else status_date
            pending_days = _age(pending_start, today)
            if pending_days >= threshold_days:
                attention_by_doc[(kind, doc_no)] = {
                    "doc_no": doc_no or "—", "status": "Suspended — Long Duration",
                    "age_days": pending_days,
                }
    for wr in wrs:
        if wr.get("status") == "REJECTED":
            attention_by_doc[("WR", wr.get("doc_no"))] = {
                "doc_no": wr.get("doc_no") or "—", "status": "Returned",
                "age_days": _age(wr.get("reviewed_at") or wr.get("doc_date"), today),
            }

    attention_rows = sorted(
        attention_by_doc.values(), key=lambda row: (-row["age_days"], row["doc_no"])
    )
    activity_rows.sort(key=lambda row: row["doc_no"], reverse=True)
    request_rows.sort(key=lambda row: row["wr_no"], reverse=True)

    metric_cols = st.columns(5)
    metrics = (
        ("Not Started", counts["not_started"]),
        ("In Progress", counts["in_progress"]),
        ("Suspended", counts["suspended"]),
        ("Completed Today", counts["completed_today"]),
        ("Returned", counts["returned"]),
    )
    for column, (label, value) in zip(metric_cols, metrics):
        with column:
            st.metric(label, value)

    left, right = st.columns(2)
    with left:
        st.subheader("Needs Attention")
        if attention_rows:
            columns = {"doc_no": "Document No.", "status": "Status", "age_days": "Age (Days)"}
            show_df(
                attention_rows, columns,
                height=table_height(min(len(attention_rows), 8), 300),
                filter_rows=False, auto_fit=tuple(columns.values()),
            )
        else:
            st.info("No items currently require Production attention.")

    with right:
        st.subheader("Work Requests Follow-up")
        if request_rows:
            columns = {"wr_no": "WR No.", "status": "Status"}
            show_df(
                request_rows, columns,
                height=table_height(min(len(request_rows), 8), 300),
                filter_rows=False, auto_fit=tuple(columns.values()),
            )
        else:
            st.info("No Work Requests are currently available.")

    st.subheader("Maintenance Activities")
    if activity_rows:
        columns = {"doc_no": "Document No.", "status": "Status"}
        show_df(
            activity_rows, columns,
            height=table_height(min(len(activity_rows), 10), 400),
            filter_rows=False, auto_fit=tuple(columns.values()),
        )
    else:
        st.info("No maintenance activities are currently listed.")
