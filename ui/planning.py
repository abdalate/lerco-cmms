"""Planning Home: current operational follow-up tables."""
from datetime import date

import pandas as pd

from ui.theme import apply_planning_theme
from services.work_order_state import active_pending_event, display_work_order_event_note, display_work_order_note

_PRIORITY_CELL = {
    "Emergency": ("#FF4C4C", "#FFFFFF", "#8F1D1D"),
    "Urgent": ("#FFFF4C", "#493800", "#B89B28"),
    "Shutdown": ("#FDBA55", "#56300B", "#C8873B"),
    "Normal": ("#FFFFFF", "#354A39", "#C8D8B8"),
}


def _next_metric_filter(current, clicked_filter, default_filter):
    return default_filter if current == clicked_filter else clicked_filter


def _planning_document_status_display(row):
    """Keep inspection assistance distinct from requester acceptance."""
    row = row or {}
    status = str(row.get("status") or row.get("reason") or "")
    if row.get("type") == "Inspection" and (
        status == "Awaiting Planning documents"
        or status.startswith("Assistance Requested")
    ):
        return "Planning Action Required"
    if status in ("Awaiting Requester Acceptance", "Completed — Awaiting Requester Acceptance"):
        return "Awaiting Acceptance"
    if row.get("type") == "Work Order" and (
        status == "New" or status == "New Work Order"
        or status.startswith("New Work Order — awaiting execution readiness confirmation")
    ):
        return "New"
    if "Long Suspended" in status:
        return "Long Suspended"
    if "Suspended" in status:
        return "Suspended"
    if "Pending" in status:
        return "Pending"
    if status == "Not Started":
        return "Not Started"
    if "Progress" in status:
        return "In Progress"
    return status or "Open"


def _planning_home_attention_sort_key(row):
    """Prioritize newly issued Work Orders and other key actions in Planning's attention table."""
    status_rank = {
        "Awaiting Acceptance": 0,
        "New": 1,
        "New Work Request": 2,
        "Under Review": 3,
    }
    priority_rank = {"Emergency": 0, "Urgent": 1, "Shutdown": 2, "Normal": 3}
    return (
        status_rank.get(row.get("status_display"), 4),
        priority_rank.get(row.get("priority"), 4),
        -(row.get("duration_days") or 0),
        row.get("reference") or "",
    )


def _planning_home_document_sort_key(row):
    """Keep newly issued Work Orders near the top of execution follow-up."""
    priority_rank = {"Emergency": 0, "Urgent": 1, "Shutdown": 2, "Normal": 3}
    status_rank = {
        "New": 0,
        "Pending": 1,
        "In Progress": 2,
        "Suspended": 3,
        "Long Suspended": 4,
        "Awaiting Acceptance": 5,
    }
    return (
        priority_rank.get(row.get("priority"), 4),
        status_rank.get(row.get("status_display"), 4),
        -(row.get("age_days") or 0),
        row.get("reference") or "",
    )


def _filter_status_rows(rows, active_filter, predicates):
    if active_filter == "all":
        return rows
    predicate = predicates.get(active_filter)
    return [row for row in rows if predicate and predicate(row)]


def _priority_style(value):
    bg, fg, border = _PRIORITY_CELL.get(
        str(value or "").strip(), ("#FFFFFF", "#354A39", "#C8D8B8")
    )
    return f"background-color:{bg};color:{fg};font-weight:700;border-left:4px solid {border};"


def _today_cancelled_work_requests(db, today):
    """Load same-day Work Request cancellations directly for the Planning Home."""
    if db is None:
        return []
    rows = db.query(
        "SELECT doc_no,ts,event,note FROM events "
        "WHERE event='WR_CANCELLED' AND substr(ts,1,10)=? ORDER BY ts,id",
        (today.isoformat(),),
    )
    return [
        {
            "reference": row.get("doc_no") or "",
            "type": "Work Request",
            "reason": "Cancelled by Requester",
            "duration_days": 0,
            "priority": "—",
            "notes": row.get("note") or "No cancellation reason recorded",
            "date": row.get("ts") or "",
            "kind": "WR",
            "status_display": "Cancelled by Requester",
        }
        for row in rows if row.get("doc_no")
    ]


def _render_selectable_table(st, rows, columns, *, key, height=250, priority_field=None):
    if not rows:
        st.caption("No records.")
        return None, None
    display_rows = []
    for row in rows:
        item = {label: row.get(field) if row.get(field) not in (None, "") else "—"
                for field, label in columns.items()}
        display_rows.append(item)
    frame = pd.DataFrame(display_rows)
    styled = frame.style
    if priority_field and columns:
        first_column = next(iter(columns.values()))
        priorities = [row.get(priority_field) for row in rows]
        styled = styled.apply(
            lambda series: [
                _priority_style(priorities[series.name]) if value != "—" else ""
                for value in series
            ],
            axis=1,
            subset=[first_column],
        )
    event = st.dataframe(
        styled, hide_index=True, width="stretch",
        height=min(height, max(90, 38 * min(len(rows), 8) + 42)),
        on_select="rerun", selection_mode="single-row", key=key,
        column_config={"_priority": None} if "_priority" in frame.columns else None,
    )
    selected = list(event.selection.rows)
    return (rows[selected[0]], selected[0]) if selected and selected[0] < len(rows) else (None, None)


def _render_selected_details(st, db, selected):
    st.divider()
    st.subheader("Selected Document Details")
    if not selected:
        st.info("Select a row from any table to view its document information, current status, timeline, and linked documents.")
        return
    kind = selected.get("kind")
    doc_no = selected.get("reference") or selected.get("doc_no") or selected.get("wr_no")
    if not doc_no:
        st.info("Document number is unavailable.")
        return
    queries = {
        "WR": "SELECT * FROM work_requests WHERE doc_no=?",
        "WO": "SELECT * FROM jobs WHERE doc_no=? AND doc_type='WO'",
        "SR": "SELECT * FROM service_requests WHERE doc_no=?",
        "TIR": "SELECT * FROM inspection_reports WHERE doc_no=?",
    }
    if kind not in queries:
        kind = "WR" if selected.get("source") == "requests" else None
    candidates = [kind] if kind in queries else ["WR", "WO", "SR", "TIR"]
    record_rows = []
    for candidate in candidates:
        record_rows = db.query(queries[candidate], (doc_no,))
        if record_rows:
            kind = candidate
            break
    if not record_rows:
        st.warning("The selected document could not be loaded.")
        return
    record = dict(record_rows[0])
    history = db.timeline(doc_no) if kind in ("WO", "SR", "TIR") else db.query(
        "SELECT ts,event,note,actor,field,new_value FROM events WHERE doc_no=? ORDER BY ts,id", (doc_no,)
    )
    left, right = st.columns(2, gap="large")

    def field(label, value):
        st.caption(label)
        st.write(value if value not in (None, "") else "—")

    with left:
        st.markdown("**Document Information**")
        field("Document No.", record.get("doc_no"))
        field("Document Type", {"WR": "Work Request", "WO": "Work Order",
                                "SR": "Service Request", "TIR": "Technical Inspection"}.get(kind))
        field("Issue Date", record.get("doc_date"))
        field("Equipment", db.equipment_label(
            record.get("tag_no"), record.get("equipment_name"), record.get("location")
        ) if hasattr(db, "equipment_label") else record.get("equip"))
        field("Requesting Entity", record.get("requesting_entity"))
        field("Requesting Department", db.dept_en(record.get("requesting_dept"))
              if record.get("requesting_dept") else None)
        field("Executing Department", db.dept_en(record.get("exec_dept"))
              if record.get("exec_dept") else None)
        field("Description", record.get("description") or display_work_order_note(record.get("notes")) or record.get("need"))

    with right:
        st.markdown("**Current Status**")
        field("Status", selected.get("status_display") or selected.get("status") or record.get("status"))
        field("Priority", selected.get("priority") or record.get("priority"))
        field("Last Update", record.get("updated_at") or record.get("completed_at") or record.get("doc_date"))
        if kind == "WO" and record.get("status") == "P":
            pending_event = active_pending_event(history)
            if pending_event:
                pending_field = str(pending_event.get("field") or "")
                pending_category = (
                    pending_field.split(":", 1)[1].strip()
                    if ":" in pending_field else None
                )
                if pending_category:
                    field("Pending Reason Category", pending_category)
                field("Current Pending Reason", display_work_order_event_note(pending_event.get("note")) if pending_event.get("actor") == "SYSTEM" else pending_event.get("note"))
                field("Pending Since", pending_event.get("ts"))
        st.markdown("**Timeline**")
        if history:
            for event in history[-12:]:
                label = str(event.get("event") or "Update").replace("_", " ").title()
                note = display_work_order_event_note(event.get("note")) if event.get("actor") == "SYSTEM" else (event.get("note") or "").strip()
                actor = (event.get("actor") or "").strip()
                st.markdown(f"- **{event.get('ts') or '—'}** — {label}" + (f": {note}" if note else ""))
                if actor:
                    st.caption(f"Recorded by: {actor}")
        else:
            st.caption("No timeline entries recorded.")
        st.markdown("**Linked Documents**")
        wr_no = record.get("wr_no") if kind != "WR" else record.get("doc_no")
        links = []
        if kind != "WR" and wr_no:
            links.append(("Work Request", wr_no))
        if kind == "WR":
            for sql in (
                "SELECT doc_no FROM jobs WHERE wr_no=? AND doc_type='WO' ORDER BY doc_no",
                "SELECT doc_no FROM service_requests WHERE wr_no=? ORDER BY doc_no",
                "SELECT doc_no FROM inspection_reports WHERE wr_no=? ORDER BY doc_no",
            ):
                links.extend(("Execution Document", item.get("doc_no")) for item in db.query(sql, (doc_no,)))
        elif kind == "WO":
            links.extend(("Service Request", item.get("doc_no")) for item in db.query(
                "SELECT doc_no FROM service_requests WHERE job_no=? OR (? IS NOT NULL AND wr_no=?) ORDER BY doc_no",
                (doc_no, wr_no, wr_no),
            ))
            if hasattr(db, "tir_for_job"):
                links.extend(("Inspection Report", item.get("doc_no")) for item in db.tir_for_job(record))
        elif kind == "SR" and record.get("job_no"):
            links.append(("Work Order", record.get("job_no")))
        if links:
            for label, value in links:
                if value:
                    st.write(f"**{label}:** {value}")
        else:
            st.caption("No linked documents recorded.")


def render_planning_home(*, st, pd=None, db=None, view_model, render_details=None,
                         render_home_daily_workday_settings=None):
    """Render Planning's compact operational follow-up home."""
    apply_planning_theme(st)
    st.markdown('<div class="planning-section-label">MAINTENANCE PLANNING — HOME</div>',
                unsafe_allow_html=True)
    st.caption(f"Current operational status · {date.today().strftime('%d %b %Y')}")
    if render_home_daily_workday_settings:
        render_home_daily_workday_settings()

    requests = list(view_model.get("work_requests_follow_up") or [])
    documents = list(view_model.get("open_execution_documents") or [])
    attention = list(view_model.get("needs_attention") or [])

    # Keep same-day cancellations visible even if the cached view model is stale.
    # The event log is queried at render time and is the authoritative source.
    cancellation_rows = _today_cancelled_work_requests(db, date.today())
    attention_keys = {
        (row.get("type"), row.get("reference")) for row in attention
    }
    for row in cancellation_rows:
        key = (row.get("type"), row.get("reference"))
        if key not in attention_keys:
            attention.append(row)
            attention_keys.add(key)

    # Convert the request lifecycle to the agreed short Planning vocabulary.
    request_status = {
        "new": "New", "under_review": "Under Review", "in_progress": "Issued for Execution",
        "awaiting_acceptance": "Awaiting Acceptance", "returned": "Returned for Correction",
    }
    for row in requests:
        row["status_display"] = request_status.get(row.get("status_key"), row.get("status") or "Under Review")
        row["kind"] = "WR"
    for row in documents:
        row["kind"] = {"Work Order": "WO", "Service Request": "SR", "Inspection": "TIR"}.get(row.get("type"), "WO")
        row["status_display"] = _planning_document_status_display(row)
    documents.sort(key=_planning_home_document_sort_key)

    # Add the two WR states that require immediate Planning review to the attention queue.
    existing = {(r.get("type"), r.get("reference")) for r in attention}
    for row in requests:
        if row.get("status_key") in ("new", "under_review", "awaiting_acceptance"):
            reason = {
                "new": "New Work Request",
                "under_review": "Under Review",
                "awaiting_acceptance": "Awaiting Acceptance",
            }[row["status_key"]]
            key = ("Work Request", row.get("reference"))
            if key not in existing:
                attention.append({
                    "reference": row.get("reference"), "type": "Work Request",
                    "reason": reason, "duration_days": row.get("age_days") or 0,
                    "priority": row.get("priority"), "kind": "WR",
                })
                existing.add(key)
    for row in attention:
        row["kind"] = {"Work Request": "WR", "Work Order": "WO",
                       "Service Request": "SR", "Inspection": "TIR"}.get(row.get("type"), row.get("kind"))
        row["status_display"] = _planning_document_status_display({
            **row, "status": row.get("reason") or row.get("status") or "Follow-up"
        })
    attention.sort(key=_planning_home_attention_sort_key)

    counts = view_model.get("work_request_counts") or {}
    exec_count = len(documents)
    suspended_count = sum(1 for r in documents if r.get("status_display") == "Suspended")
    long_suspended_count = sum(1 for r in documents if r.get("status_display") == "Long Suspended")
    metric_values = [
        ("New Work Requests", counts.get("new", 0)),
        ("Under Review", counts.get("under_review", 0)),
        ("Open Execution Documents", exec_count),
        ("Suspended", suspended_count),
        ("Long Suspended", long_suspended_count),
        ("Awaiting Acceptance", counts.get("awaiting_acceptance", 0)),
        ("Returned", counts.get("returned", 0)),
    ]
    metric_cols = st.columns(7, gap="small")
    for col, (label, value) in zip(metric_cols, metric_values):
        with col:
            st.metric(label, value)

    # Keep all three compact follow-up queues in one horizontal row.
    # Needs Attention receives the extra width because it includes the age column.
    table_columns = st.columns([4, 3, 3], gap="medium")
    table_specs = [
        ("attention", attention, {"reference": "Document No.", "status_display": "Status",
                                  "duration_days": "Age (Days)"}, "planning_home_attention",
         f"Needs Attention ({len(attention)})", 260),
        ("requests", requests, {"reference": "WR No.", "status_display": "Status"},
         "planning_home_requests", f"Work Requests ({len(requests)})", 230),
        ("documents", documents, {"reference": "Document No.", "status_display": "Status"},
         "planning_home_documents", f"Execution Documents ({len(documents)})", 230),
    ]
    results = []
    for container, (source, rows, columns, key, heading, height) in zip(table_columns, table_specs):
        with container:
            st.subheader(heading)
            row, selected_index = _render_selectable_table(
                st, rows, columns, key=key, height=height, priority_field="priority"
            )
            results.append((source, row, selected_index, key))

    changed = []
    for source, row, selected_index, key in results:
        previous_key = f"{key}_last_selection"
        previous = st.session_state.get(previous_key)
        current = selected_index
        if current != previous:
            changed.append((source, row, current))
            st.session_state[previous_key] = current
    selected = None
    if changed:
        source, row, selected_index = changed[-1]
        if row is not None:
            selected = dict(row)
            selected["source"] = source

    # Keep the two lower queues adjacent while Needs Attention spans the page.
    # Streamlit table widgets above remain independent; details are shared below.
    selection_key = "planning_home_selected_document"
    if selected:
        st.session_state[selection_key] = selected
    # Dedicated follow-up for preparation requirements assigned to Planning.
    requirement_rows = list(view_model.get("inspection_requirements_follow_up") or [])
    st.divider()
    st.subheader(f"Inspection Requirements Follow-up ({len(requirement_rows)})")
    if requirement_rows:
        requirement_frame = pd.DataFrame([
            {
                "Inspection No.": row.get("inspection") or "—",
                "Requirement": row.get("requirement") or "—",
                "Planning Document": row.get("planning_document") or "—",
                "Status": row.get("status") or "—",
                "Age (Days)": row.get("age_days") if row.get("age_days") is not None else "—",
            }
            for row in requirement_rows
        ])
        st.dataframe(
            requirement_frame, hide_index=True, width="stretch",
            height=min(280, max(90, 38 * min(len(requirement_rows), 8) + 42)),
        )
    else:
        st.caption("No inspection preparation requirements require Planning follow-up.")

    _render_selected_details(st, db, st.session_state.get(selection_key) if db else None)
