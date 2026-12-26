"""Work order and job card tracking page."""

from services.work_order_state import (
    active_pending_event, display_work_order_event_note, display_work_order_note,
)


def render_work_order_tracking(
    *, st, db, role, maintenance_departments, fmt_status, fmt_category,
    with_equipment, apply_table_controls, record_browser, table_height,
    job_readonly, job_editable,
):
    """Render the tracking table and the selected work order/job card details."""
    params = []
    sql = "SELECT * FROM jobs WHERE 1=1"
    if role in maintenance_departments:
        sql += " AND exec_dept=?"
        params.append(role)
    jobs = db.query(sql + " ORDER BY doc_date DESC, doc_no DESC", params)

    # A newly issued WO has the internal Pending code only to enforce the readiness
    # gate. Use its event history to distinguish it from an actual Pending decision.
    pending_doc_nos = [
        job["doc_no"] for job in jobs
        if job.get("doc_type") == "WO" and job.get("status") == "P"
    ]
    events_by_doc = {}
    for offset in range(0, len(pending_doc_nos), 400):
        chunk = pending_doc_nos[offset:offset + 400]
        marks = ",".join("?" for _ in chunk)
        rows = db.query(
            f"SELECT doc_no, ts, event, field, note, actor, new_value FROM events "
            f"WHERE doc_no IN ({marks}) AND event IN "
            "('JOB_PENDING','WO_MATERIALS_UNAVAILABLE','JOB_STARTED','JOB_REOPENED','JOB_STATUS') "
            "ORDER BY ts,id",
            tuple(chunk),
        )
        for event in rows:
            events_by_doc.setdefault(event.get("doc_no"), []).append(event)
    active_pending_by_doc = {
        doc_no: active_pending_event(history)
        for doc_no, history in events_by_doc.items()
    }
    new_work_order_numbers = {
        job["doc_no"] for job in jobs
        if job.get("doc_type") == "WO" and job.get("status") == "P"
        and not job.get("start_date")
        and not active_pending_by_doc.get(job["doc_no"])
    }

    view = [dict(
        job,
        status=(("Closed" if job["status"] == "C" else "Open")
                if job["doc_type"] == "JC" else
                "New" if job["doc_no"] in new_work_order_numbers else fmt_status(job["status"])),
        status_code=("N" if job["doc_no"] in new_work_order_numbers else job["status"]),
        doc_type_code=job["doc_type"],
        progress=None if job["doc_type"] == "JC" else job["progress"],
        category=fmt_category(job["category"] if job["cat_set"] else None),
        exec_dept=db.dept_en(job["exec_dept"]),
        notes=display_work_order_note(
            job.get("remarks") or job.get("notes") or "", job.get("status")
        ),
    ) for job in with_equipment(jobs)]

    # Keep the tracking table focused on the fields needed for daily review.
    # Department is shown to Planning; maintenance departments already know their own scope.
    tracking_columns = {
        "doc_no": "No.",
        "doc_date": "Issue Date",
        "equip": "Equipment",
        "description": "Description",
        "status": "Status",
    }
    if any(job["doc_type"] == "WO" for job in jobs):
        tracking_columns["progress"] = "Progress %"
    if role == "PLN":
        tracking_columns["exec_dept"] = "Department"
    tracking_columns["notes"] = "Notes"
    tracking_columns["priority"] = "Priority"

    filters = [
        {"key": "status", "label": "Status", "field": "status_code", "inline": True,
         "width": 1.2, "options": ["N", "P", "O", "C"],
         "format_func": lambda value: "New" if value == "N" else fmt_status(value)},
        {"key": "type", "label": "Document Type", "field": "doc_type_code",
         "options": ["WO", "JC"],
         "format_func": lambda value: {"All": "All", "WO": "Work Orders", "JC": "Job Card"}.get(value, str(value)),
         "default": "All"},
        {"key": "priority", "label": "Priority", "field": "priority"},
    ]
    if role not in maintenance_departments:
        filters.insert(1, {
            "key": "department", "label": "Executing Department", "field": "exec_dept",
        })

    view = apply_table_controls(
        st, view, tracking_columns, key="work_order_tracking",
        filters=filters,
        sort_options=["date_desc", "date_asc", "priority", "progress_asc", "doc_asc"],
        default_sort="date_desc",
        date_key="doc_date",
        search_placeholder="Search number, description, or equipment...",
        show_sort=True,
    )
    st.caption(f"{len(view)} records")

    selected, detail = record_browser(
        view, tracking_columns, "work_order_tracking", title="Work Order & Job Card List",
        height=table_height(len(view), 520),
        progress="Progress %" if "progress" in tracking_columns else None,
        filter_rows=False,
        panel_height=900,
        table_height=800,
    )
    if selected:
        with detail:
            job = db.get_job(selected["doc_no"])
            if not job:
                st.warning("The selected record could not be loaded.")
            elif job.get("doc_type") == "WO":
                if job.get("status") == "P":
                    pending_event = active_pending_event(db.timeline(job["doc_no"]))
                    if pending_event:
                        pending_field = str(pending_event.get("field") or "")
                        pending_category = (
                            pending_field.split(":", 1)[1].strip()
                            if pending_field.startswith("Execution readiness:") else None
                        )
                        st.warning(
                            "**Current Pending / Suspension Reason**\n\n"
                            + (f"**Category:** {pending_category}\n\n" if pending_category else "")
                            + (display_work_order_event_note(pending_event.get("note")) or "No reason was recorded.")
                        )
                        if pending_event.get("ts"):
                            st.caption(f"Pending since: {pending_event['ts']}")
                if role == "PLN":
                    job_readonly(job)
                else:
                    job_editable(job)
            else:
                if role == "PLN":
                    job_readonly(job)
                else:
                    job_editable(job)
