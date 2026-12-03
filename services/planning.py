"""Planning dashboard data preparation.

This module gathers existing database records and returns a presentation-ready
view model. It does not import Streamlit and does not change database records.
"""


def build_planning_view_model(*, cdb, db, job_rows, fmt_prio, fmt_status):
    """Build all live Planning dashboard counts and Work Queue rows."""
    overview = cdb("planning_overview")

    new_count = sum(1 for row in overview["new_wr"] if row["status"] == "NEW")
    study_count = sum(1 for row in overview["new_wr"] if row["status"] == "STUDY")
    awaiting_acceptance = sum(
        1 for row in overview["open_sr"]
        if row["status"] == "C" and not row.get("accepted_date")
    )
    open_work_orders = len(overview["open_wo"])

    queue = []
    for row in overview["new_wr"]:
        queue.append({
            "type": "Work Request",
            "reference": row.get("doc_no", ""),
            "description": row.get("description", ""),
            "notes": row.get("notes") or row.get("need") or row.get("planning_note") or row.get("remarks") or "",
            "department_company": row.get("exec_dept") or row.get("requesting_dept") or "—",
            "status": db.WR_STATUS.get(row.get("status"), row.get("status", "—")),
            "priority": fmt_prio(row.get("priority")) or "—",
            "date": row.get("doc_date", ""),
        })

    for row in job_rows(overview["open_wo"]):
        queue.append({
            "type": "Work Order",
            "reference": row.get("doc_no", ""),
            "description": row.get("description", ""),
            "notes": row.get("notes") or row.get("planning_note") or row.get("remarks") or "",
            "department_company": db.dept_en(row.get("exec_dept")) or "—",
            "status": fmt_status(row.get("status") or row.get("stage") or "Open"),
            "priority": row.get("priority") or "—",
            "date": row.get("doc_date", ""),
        })

    for row in overview["open_sr"]:
        status = (
            "Awaiting Requester Acceptance"
            if row.get("status") == "C" and not row.get("accepted_date")
            else fmt_status(row.get("status"))
        )
        queue.append({
            "type": "Service Request",
            "reference": row.get("doc_no", ""),
            "description": row.get("description", ""),
            "notes": row.get("notes") or row.get("planning_note") or row.get("remarks") or "",
            "department_company": row.get("executor") or "—",
            "status": status,
            "priority": fmt_prio(row.get("priority")) if row.get("priority") else "—",
            "date": row.get("doc_date", ""),
        })

    return {
        "new_work_requests": new_count,
        "under_study": study_count,
        "awaiting_acceptance": awaiting_acceptance,
        "open_work_orders": open_work_orders,
        "queue": queue,
    }
