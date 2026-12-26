"""Home page for a Production requesting department."""

from datetime import date as date_type, datetime

from services.work_order_state import (
    active_pending_event, active_pending_since, work_order_state,
)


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


def _work_request_cancel_attention(event, today):
    """Show a requester-cancelled Work Request on its cancellation day only."""
    if not event:
        return None
    cancelled_at = event.get("ts")
    if _as_day(cancelled_at) != today:
        return None
    return {
        "status": "Cancelled by Requester",
        "cancelled_at": cancelled_at,
        "reason": event.get("note") or "No cancellation reason recorded",
        "age_days": 0,
    }


def _work_request_home_status(status_code, has_linked_documents, accepted_date, today):
    """Translate a Work Request's stored lifecycle state for its requesting department."""
    if status_code == "CANCELLED":
        return None
    if status_code == "RETURNED":
        return "Returned for Correction"
    if status_code == "REJECTED":
        return "Returned"
    if status_code == "NEW":
        return "New"
    if status_code == "STUDY":
        return "Under Review"
    if status_code in ("CONVERTED", "SERVICE") or has_linked_documents:
        return "Issued for Execution"
    if status_code == "CLOSED":
        return "Completed Today" if _as_day(accepted_date) == today else None
    return "Under Review"


def _active_pending(history):
    """Return the active Pending event, including legacy status-to-In-Progress resumes."""
    return active_pending_event(history)


def _display_doc_status(kind, item, history, today, threshold_days=14, as_of=None):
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
        pending_since = active_pending_since(history)
        pending = active_pending_event(history)
        state_label, state_key = work_order_state(
            item, pending_since, pending,
            long_suspended_after_days=threshold_days,
            as_of=as_of or datetime.now(),
        )
        if state_key in ("awaiting_readiness", "readiness_blocked"):
            return "Not Started", None
        if state_key == "in_progress":
            return "In Progress", None
        if state_key == "suspended":
            return state_label, pending.get("ts") if pending else pending_since
        if state_key == "needs_planning_review":
            return "Needs Planning Review", item.get("completed_at") or item.get("end_date")
        if state_key in ("awaiting_acceptance", "closed"):
            completed = (
                item.get("completed_at") or item.get("end_date")
                or next((event.get("ts") for event in reversed(history or [])
                         if event.get("event") in ("JOB_COMPLETED", "JOB_STATUS")
                         and (event.get("event") != "JOB_STATUS" or event.get("new_value") == "C")),
                        None)
                or item.get("doc_date")
            )
            return ("Completed Today", completed) if _as_day(completed) == today else (None, completed)

    elif kind == "JC":
        if status == "C":
            if item.get("close_reason"):
                return None, item.get("completed_at") or item.get("doc_date")
            completed = item.get("completed_at") or item.get("end_date") or item.get("doc_date")
            return ("Completed Today", completed) if _as_day(completed) == today else (None, completed)
        if status in ("P", "O"):
            return "Open", None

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
        status = _work_request_home_status(
            status_code, bool(linked), wr.get("accepted_date"), today
        )
        if status is None:
            continue
        request_rows.append({"wr_no": wr.get("doc_no") or "—", "status": status})

    # Show only activities arising from this department's own Work Requests.
    # A direct Job Card is also visible when this department requested it explicitly.
    # The executing department alone does not make an activity relevant to this requester.
    activity_items = []
    if wr_numbers:
        marks = ",".join("?" for _ in wr_numbers)
        args = tuple(wr_numbers)
        for kind, sql in (
            ("WO", f"SELECT * FROM jobs WHERE doc_type='WO' AND wr_no IN ({marks}) "
                   "ORDER BY doc_date DESC,doc_no DESC"),
            ("JC", f"SELECT * FROM jobs WHERE doc_type='JC' AND wr_no IN ({marks}) "
                   "ORDER BY doc_date DESC,doc_no DESC"),
            ("SR", f"SELECT * FROM service_requests WHERE wr_no IN ({marks}) "
                   "ORDER BY doc_date DESC,doc_no DESC"),
            ("TIR", f"SELECT * FROM inspection_reports WHERE wr_no IN ({marks}) "
                    "ORDER BY doc_date DESC,doc_no DESC"),
        ):
            activity_items.extend((kind, row) for row in db.query(sql, args))

    # Job Cards can be initiated directly by the requesting department without a WR.
    direct_job_cards = db.query(
        "SELECT * FROM jobs WHERE doc_type='JC' AND requesting_dept=? "
        "ORDER BY doc_date DESC,doc_no DESC",
        (dept,),
    )
    known_activity_keys = {
        (kind, row.get("doc_no")) for kind, row in activity_items
    }
    activity_items.extend(
        ("JC", row) for row in direct_job_cards
        if ("JC", row.get("doc_no")) not in known_activity_keys
    )

    activity_docnos = [item.get("doc_no") for _, item in activity_items if item.get("doc_no")]
    events_by_doc = {}
    if activity_docnos:
        marks = ",".join("?" for _ in activity_docnos)
        for offset in range(0, len(activity_docnos), 400):
            chunk = activity_docnos[offset:offset + 400]
            marks = ",".join("?" for _ in chunk)
            for event in db.query(
                f"SELECT doc_no,ts,event,note,new_value FROM events "
                f"WHERE doc_no IN ({marks}) ORDER BY ts,id",
                tuple(chunk),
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
        "long_suspended": 0, "completed_today": 0, "returned": 0,
    }

    for kind, item in activity_items:
        doc_no = item.get("doc_no")
        history = events_by_doc.get(doc_no, [])

        # Completed WOs remain in requester follow-up until accepted; Planning-review
        # closure reasons are kept distinct from ordinary requester acceptance.
        if kind == "WO":
            _, wo_state_key = work_order_state(
                item, active_pending_since(history), active_pending_event(history),
                long_suspended_after_days=threshold_days,
                as_of=datetime.combine(today, datetime.max.time()),
            )
            if wo_state_key in ("awaiting_acceptance", "needs_planning_review"):
                completion_event = (
                    next((event.get("ts") for event in reversed(history)
                          if event.get("event") in ("JOB_COMPLETED", "JOB_STATUS")
                          and (event.get("event") != "JOB_STATUS" or event.get("new_value") == "C")),
                         None)
                )
                completion_date = (
                    item.get("completed_at") or item.get("end_date")
                    or completion_event or item.get("doc_date")
                )
                attention_by_doc[("WO", doc_no)] = {
                    "doc_no": doc_no or "—",
                    "status": (
                        "Needs Planning Review" if wo_state_key == "needs_planning_review"
                        else "Awaiting Acceptance"
                    ),
                    "age_days": _age(completion_date, today),
                }
        elif kind == "SR" and item.get("status") == "C" and not item.get("accepted_date"):
            completion_event = next(
                (event.get("ts") for event in reversed(history)
                 if event.get("event") == "SR_COMPLETED"), None
            )
            completion_date = (
                item.get("completed_at") or item.get("end_date")
                or completion_event or item.get("doc_date")
            )
            attention_by_doc[("SR", doc_no)] = {
                "doc_no": doc_no or "—",
                "status": "Awaiting Acceptance",
                "age_days": _age(completion_date, today),
            }

        status, status_date = _display_doc_status(
            kind, item, history, today, threshold_days=threshold_days,
            as_of=datetime.combine(today, datetime.max.time()),
        )
        if not status:
            continue

        counts[{
            "Open": "not_started",
            "Not Started": "not_started",
            "In Progress": "in_progress",
            "Suspended": "suspended",
            "Long Suspended": "long_suspended",
            "Needs Planning Review": "returned",
            "Completed Today": "completed_today",
            "Returned": "returned",
        }[status]] += 1

        activity_rows.append({"doc_no": doc_no or "—", "status": status})

        if status == "Returned":
            attention_by_doc[(kind, doc_no)] = {
                "doc_no": doc_no or "—", "status": "Returned",
                "age_days": _age(status_date, today),
            }
        elif status == "Long Suspended" and kind == "WO":
            pending = _active_pending(history)
            pending_start = pending.get("ts") if pending else status_date
            attention_by_doc[(kind, doc_no)] = {
                "doc_no": doc_no or "—", "status": "Long Suspended",
                "age_days": _age(pending_start, today),
            }
        elif status == "Needs Planning Review" and kind == "WO":
            attention_by_doc[(kind, doc_no)] = {
                "doc_no": doc_no or "—", "status": "Needs Planning Review",
                "age_days": _age(status_date, today),
            }
    cancelled_wr_numbers = [
        wr.get("doc_no") for wr in wrs
        if wr.get("status") == "CANCELLED" and wr.get("doc_no")
    ]
    cancellation_events = {}
    if cancelled_wr_numbers:
        marks = ",".join("?" for _ in cancelled_wr_numbers)
        for event in db.query(
            f"SELECT doc_no,ts,event,note FROM events "
            f"WHERE event='WR_CANCELLED' AND doc_no IN ({marks}) ORDER BY ts,id",
            tuple(cancelled_wr_numbers),
        ):
            cancellation_events[event.get("doc_no")] = dict(event)

    for wr in wrs:
        if wr.get("status") in ("RETURNED", "REJECTED"):
            attention_by_doc[("WR", wr.get("doc_no"))] = {
                "doc_no": wr.get("doc_no") or "—",
                "status": "Returned for Correction" if wr.get("status") == "RETURNED" else "Returned",
                "age_days": _age(wr.get("reviewed_at") or wr.get("doc_date"), today),
                "reason": wr.get("reject_reason") or "No return reason recorded",
            }
        elif wr.get("status") == "CANCELLED":
            cancellation = _work_request_cancel_attention(
                cancellation_events.get(wr.get("doc_no")), today
            )
            if cancellation:
                attention_by_doc[("WR", wr.get("doc_no"))] = {
                    "doc_no": wr.get("doc_no") or "—",
                    **cancellation,
                }

    attention_rows = sorted(
        attention_by_doc.values(), key=lambda row: (-row["age_days"], row["doc_no"])
    )
    activity_rows.sort(key=lambda row: row["doc_no"], reverse=True)
    request_rows.sort(key=lambda row: row["wr_no"], reverse=True)

    metric_cols = st.columns(6)
    metrics = (
        ("Not Started", counts["not_started"]),
        ("In Progress", counts["in_progress"]),
        ("Suspended", counts["suspended"]),
        ("Long Suspended", counts["long_suspended"]),
        ("Completed Today", counts["completed_today"]),
        ("Returned / Review", counts["returned"]),
    )
    for column, (label, value) in zip(metric_cols, metrics):
        with column:
            st.metric(label, value)

    # Three compact, independently selectable queues share one detail area below.
    table_specs = (
        ("attention", "Needs Attention", attention_rows,
         {"doc_no": "Document No.", "status": "Status", "cancelled_at": "Event Date", "age_days": "Age (Days)", "reason": "Reason"}),
        ("requests", "Work Requests Follow-up", request_rows,
         {"wr_no": "WR No.", "status": "Status"}),
        ("activities", "Maintenance Activities", activity_rows,
         {"doc_no": "Document No.", "status": "Status"}),
    )
    table_cols = st.columns(3, gap="small")
    selected_record = None
    selected_source = None
    for col, (key, heading, rows, columns) in zip(table_cols, table_specs):
        with col:
            st.subheader(heading)
            if not rows:
                st.caption("No records.")
                continue
            import pandas as pd
            frame = pd.DataFrame(rows)
            display = frame[[name for name in columns if name in frame.columns]].rename(columns=columns)
            event = st.dataframe(
                display, hide_index=True, width="stretch",
                height=table_height(min(len(rows), 8), 280),
                on_select="rerun", selection_mode="single-row",
                key=f"production_home_{key}_selection",
            )
            indexes = list(event.selection.rows)
            if indexes and indexes[0] < len(rows):
                selected_record = rows[indexes[0]]
                selected_source = key

    st.divider()
    st.subheader("Selected Document Details")
    if not selected_record:
        st.info("Select a row from any table to view its document information, current status, timeline, and linked documents.")
        return

    doc_no = selected_record.get("doc_no") or selected_record.get("wr_no")
    kind = selected_record.get("kind")
    if selected_source == "requests":
        record_rows = db.query("SELECT * FROM work_requests WHERE doc_no=?", (doc_no,))
        kind = "WR"
    elif kind is None:
        # Resolve the document against the source tables. Document numbers are unique
        # within each document family; use the row's hidden kind when available.
        record_rows = []
        for candidate, sql in (
            ("WO", "SELECT * FROM jobs WHERE doc_no=? AND doc_type='WO'"),
            ("JC", "SELECT * FROM jobs WHERE doc_no=? AND doc_type='JC'"),
            ("SR", "SELECT * FROM service_requests WHERE doc_no=?"),
            ("TIR", "SELECT * FROM inspection_reports WHERE doc_no=?"),
            ("WR", "SELECT * FROM work_requests WHERE doc_no=?"),
        ):
            found = db.query(sql, (doc_no,))
            if found:
                kind, record_rows = candidate, found
                break
    else:
        sql = {
            "WO": "SELECT * FROM jobs WHERE doc_no=? AND doc_type='WO'",
            "JC": "SELECT * FROM jobs WHERE doc_no=? AND doc_type='JC'",
            "SR": "SELECT * FROM service_requests WHERE doc_no=?",
            "TIR": "SELECT * FROM inspection_reports WHERE doc_no=?",
            "WR": "SELECT * FROM work_requests WHERE doc_no=?",
        }.get(kind)
        record_rows = db.query(sql, (doc_no,)) if sql else []

    if not record_rows:
        st.warning("The selected document could not be loaded.")
        return
    record = dict(record_rows[0])
    info_col, status_col = st.columns([1, 1], gap="large")

    def _field(label, value):
        st.caption(label)
        st.write(value if value not in (None, "") else "—")

    with info_col:
        st.markdown("**Document Information**")
        head = st.columns(2)
        with head[0]:
            _field("Document No.", record.get("doc_no"))
            _field("Document Type", {"WO": "Work Order", "JC": "Job Card",
                                     "SR": "Service Request", "TIR": "Technical Inspection",
                                     "WR": "Work Request"}.get(kind, kind))
            _field("Issue Date", record.get("doc_date"))
        with head[1]:
            _field("Equipment", db.equipment_label(
                record.get("tag_no"), record.get("equipment_name"), record.get("location")
            ) if hasattr(db, "equipment_label") else record.get("equip"))
            _field("Executing Department", db.dept_en(record.get("exec_dept")) if record.get("exec_dept") else None)
            _field("Requesting Department", db.dept_en(record.get("requesting_dept")) if record.get("requesting_dept") else None)
        _field("Description", record.get("description") or record.get("notes"))

    with status_col:
        st.markdown("**Current Status & Activity**")
        history = db.timeline(doc_no) if kind in ("WO", "JC", "SR", "TIR") else db.query(
            "SELECT ts,event,note,actor FROM events WHERE doc_no=? ORDER BY ts,id", (doc_no,)
        )
        if selected_record.get("status"):
            _field("Recorded Status", selected_record.get("status"))
        else:
            _field("Recorded Status", record.get("status"))
        _field("Last Update", record.get("updated_at") or record.get("completed_at") or record.get("doc_date"))
        st.markdown("**Timeline**")
        if history:
            for event in history[-12:]:
                stamp = event.get("ts") or "—"
                label = str(event.get("event") or "Update").replace("_", " ").title()
                note = (event.get("note") or "").strip()
                actor = (event.get("actor") or "").strip()
                st.markdown(f"- **{stamp}** — {label}" + (f": {note}" if note else ""))
                if actor:
                    st.caption(f"Recorded by: {actor}")
        else:
            st.caption("No timeline entries recorded.")

        st.markdown("**Linked Documents**")
        links = []
        wr_no = record.get("wr_no")
        if kind == "WR":
            links.append(("Work Request", record.get("doc_no")))
            children = (
                db.query("SELECT doc_no FROM jobs WHERE wr_no=? ORDER BY doc_no", (doc_no,))
                + db.query("SELECT doc_no FROM service_requests WHERE wr_no=? ORDER BY doc_no", (doc_no,))
                + db.query("SELECT doc_no FROM inspection_reports WHERE wr_no=? ORDER BY doc_no", (doc_no,))
            )
            links.extend(("Execution Document", row.get("doc_no")) for row in children)
        else:
            if wr_no:
                links.append(("Work Request", wr_no))
            if kind in ("WO", "JC"):
                links.extend(("Service Request", row.get("doc_no")) for row in db.query(
                    "SELECT doc_no FROM service_requests WHERE job_no=? OR (? IS NOT NULL AND wr_no=?) ORDER BY doc_no",
                    (doc_no, wr_no, wr_no),
                ))
                links.extend(("Inspection Report", row.get("doc_no")) for row in db.tir_for_job(record))
            elif kind == "SR" and record.get("job_no"):
                links.append(("Work Order", record.get("job_no")))
        if links:
            for label, value in links:
                if value:
                    st.write(f"**{label}:** {value}")
        else:
            st.caption("No linked documents recorded.")
