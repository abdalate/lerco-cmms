"""Source-backed data engine for the Planning & Programming Maintenance Activities Report.

This module is read-only: it does not alter operational records or the database schema.
The UI and both export formats should consume the same payload returned by build_report().
"""
from datetime import date, datetime

import database as db
from services.work_order_suspensions import suspension_periods


MAINTENANCE_DEPARTMENTS = ("M", "E", "I")
WO_STATUSES = (
    "New", "Pending", "In Progress", "Suspended",
    "Awaiting Requester Acceptance", "Complete", "Cancelled",
)
CATEGORY_LABELS = {
    "PM": "Preventive Maintenance",
    "CM": "Corrective Maintenance",
    "PD": "Predictive Maintenance",
}


def _as_date(value, field_name):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        raise ValueError(f"Enter a valid {field_name}") from None


def _round(value):
    return round(float(value or 0), 1)


def _in_period(value, start, end):
    return bool(value and start <= str(value)[:10] <= end)


def _is_plan_linked(job):
    return bool(job.get("plan_code") or job.get("wr_plan_code") or job.get("wr_plan_ref"))


def _status_at_cutoff(job, history, cutoff):
    """Reconstruct the WO state at the reporting cutoff from timeline events."""
    state = "P"
    started = False
    accepted = False
    pending_at = None
    pending_reason = ""
    relevant_events = [
        event for event in history
        if event.get("event") != "PLANNING_REPORT_SIGNIFICANT"
        and str(event.get("ts") or "")[:10] <= cutoff
    ]
    for event in relevant_events:
        name = event.get("event")
        new_value = str(event.get("new_value") or "").upper()
        stamp = event.get("ts") or ""
        if name in ("JOB_STARTED", "JOB_REOPENED"):
            state, started, pending_at = "O", True, None
        elif name in ("JOB_PENDING", "WO_MATERIALS_UNAVAILABLE"):
            state = "P"
            pending_at = stamp or pending_at
            pending_reason = event.get("note") or pending_reason
        elif name == "JOB_STATUS" and new_value in ("P", "O", "C"):
            state = new_value
            if new_value == "O":
                started, pending_at = True, None
            elif new_value == "P":
                pending_at = stamp or pending_at
        elif name == "JOB_COMPLETED":
            state = "C"
        elif name == "JOB_ACCEPTED":
            state, accepted = "C", True
        elif name == "JOB_RETURNED":
            state, started, accepted, pending_at = "O", True, False, None

    # Legacy records may predate timeline events. Use their stored fields only
    # when no relevant state transition is available before the cutoff.
    if not relevant_events:
        state = job.get("status") or "P"
        started = bool(job.get("start_date") and str(job.get("start_date"))[:10] <= cutoff)
        accepted = bool(job.get("accepted_date")
                        and str(job.get("accepted_date"))[:10] <= cutoff)
        if state == "C" and not accepted and job.get("auto_closed_at"):
            accepted = str(job["auto_closed_at"])[:10] <= cutoff

    if state == "O":
        label = "In Progress"
    elif state == "C":
        label = "Complete" if accepted else "Awaiting Requester Acceptance"
    elif started:
        label = "Suspended"
    elif pending_at:
        label = "Pending"
    else:
        label = "New"
    return {
        "status": label,
        "started": started,
        "pending_at": pending_at,
        "reason": pending_reason or job.get("remarks") or "",
    }


def _load_jobs(end):
    jobs = db.query(
        "SELECT j.*, w.plan_code AS wr_plan_code, w.plan_ref AS wr_plan_ref "
        "FROM jobs j LEFT JOIN work_requests w ON w.doc_no=j.wr_no "
        "WHERE j.doc_date<=? ORDER BY j.doc_date,j.doc_no",
        (end,),
    )
    if not jobs:
        return [], {}
    numbers = [row["doc_no"] for row in jobs]
    events_by_doc = {}
    event_names = (
        "JOB_STATUS", "JOB_STARTED", "JOB_REOPENED", "JOB_PENDING",
        "WO_MATERIALS_UNAVAILABLE", "JOB_COMPLETED", "JOB_ACCEPTED", "JOB_RETURNED",
        "PLANNING_REPORT_SIGNIFICANT",
    )
    for offset in range(0, len(numbers), 350):
        chunk = numbers[offset:offset + 350]
        marks = ",".join("?" for _ in chunk)
        events = db.query(
            "SELECT doc_no,ts,event,note,new_value,id FROM events "
            f"WHERE doc_no IN ({marks}) AND event IN ({','.join('?' for _ in event_names)}) "
            "ORDER BY ts,id",
            tuple(chunk) + event_names,
        )
        for event in events:
            events_by_doc.setdefault(event["doc_no"], []).append(event)
    return jobs, events_by_doc


def _hours_by_job(start, end):
    rows = db.query(
        "SELECT l.job_no, "
        "SUM(COALESCE(l.spv_hours,0)+COALESCE(l.tech_hours,0)+"
        "COALESCE(l.ot_hours,0)+COALESCE(l.cont_hours,0)) AS total_hours, "
        "SUM(COALESCE(l.tech_hours,0)) AS tech_hours, "
        "SUM(COALESCE(l.spv_hours,0)) AS supervisor_hours, "
        "SUM(COALESCE(l.ot_hours,0)) AS overtime_hours, "
        "SUM(COALESCE(l.cont_hours,0)) AS contractor_hours "
        "FROM labor_log l WHERE l.work_date BETWEEN ? AND ? GROUP BY l.job_no",
        (start, end),
    )
    return {row["job_no"]: row for row in rows}


def _manpower_hours(start, end):
    shift = float(db.get_setting("shift_hours"))
    out = []
    notes = []
    for dept in MAINTENANCE_DEPARTMENTS:
        days = db.query(
            "SELECT d.work_date,m.technicians,m.rent "
            "FROM daily_workday_types d LEFT JOIN manpower_daily m "
            "ON m.report_date=d.work_date AND m.dept=? "
            "WHERE d.day_type='NORMAL' AND d.work_date BETWEEN ? AND ? "
            "ORDER BY d.work_date",
            (dept, start, end),
        )
        missing = [row["work_date"] for row in days if row["technicians"] is None]
        available = None if missing else sum(
            (int(row["technicians"] or 0) + int(row["rent"] or 0)) * shift
            for row in days
        )
        actual = db.query(
            "SELECT COALESCE(SUM(l.tech_hours),0) AS hours "
            "FROM labor_log l JOIN jobs j ON j.doc_no=l.job_no "
            "WHERE j.exec_dept=? AND l.work_date BETWEEN ? AND ?",
            (dept, start, end),
        )[0]["hours"]
        overtime = db.query(
            "SELECT COALESCE(SUM(l.ot_hours),0) AS hours "
            "FROM labor_log l JOIN jobs j ON j.doc_no=l.job_no "
            "WHERE j.exec_dept=? AND l.work_date BETWEEN ? AND ?",
            (dept, start, end),
        )[0]["hours"]
        contractor = db.query(
            "SELECT COALESCE(SUM(l.cont_hours),0) AS hours "
            "FROM labor_log l JOIN jobs j ON j.doc_no=l.job_no "
            "WHERE j.exec_dept=? AND l.work_date BETWEEN ? AND ?",
            (dept, start, end),
        )[0]["hours"]
        if missing:
            notes.append(
                f"{db.dept_en(dept)}: manpower is missing for {len(missing)} "
                "Normal day(s); Available Hours are shown as unavailable."
            )
        out.append({
            "department": dept,
            "department_name": db.dept_en(dept),
            "actual_hours": _round(actual),
            "available_hours": None if available is None else _round(available),
            "overtime_hours": _round(overtime),
            "wo_contractor_hours": _round(contractor),
            "normal_days": len(days),
            "missing_manpower_days": len(missing),
        })
    total = {
        "department": "TOTAL",
        "department_name": "Total",
        "actual_hours": _round(sum(row["actual_hours"] for row in out)),
        "available_hours": (
            None if any(row["available_hours"] is None for row in out)
            else _round(sum(row["available_hours"] for row in out))
        ),
        "overtime_hours": _round(sum(row["overtime_hours"] for row in out)),
        "wo_contractor_hours": _round(sum(row["wo_contractor_hours"] for row in out)),
        "normal_days": None,
        "missing_manpower_days": sum(row["missing_manpower_days"] for row in out),
    }
    return out, total, notes


def _service_data(start, end):
    rows = db.query(
        "SELECT s.*, COALESCE(j.exec_dept,w.exec_dept,s.requesting_dept) AS beneficiary_dept, "
        "COALESCE(j.plan_code,w.plan_code,s.plan_code) AS linked_plan_code "
        "FROM service_requests s "
        "LEFT JOIN jobs j ON j.doc_no=s.job_no "
        "LEFT JOIN work_requests w ON w.doc_no=s.wr_no "
        "WHERE s.doc_date<=? ORDER BY s.doc_date,s.doc_no",
        (end,),
    )
    period_rows = [row for row in rows if _in_period(row.get("doc_date"), start, end)]
    hours = db.query(
        "SELECT s.service_type,s.requesting_dept,"
        "COALESCE(j.exec_dept,w.exec_dept,s.requesting_dept) AS beneficiary_dept,"
        "COALESCE(j.plan_code,w.plan_code,s.plan_code) AS linked_plan_code,"
        "SUM(l.hours) AS hours "
        "FROM sr_labor_log l JOIN service_requests s ON s.doc_no=l.sr_no "
        "LEFT JOIN jobs j ON j.doc_no=s.job_no "
        "LEFT JOIN work_requests w ON w.doc_no=s.wr_no "
        "WHERE l.work_date BETWEEN ? AND ? "
        "GROUP BY s.service_type,s.requesting_dept,beneficiary_dept,linked_plan_code",
        (start, end),
    )
    by_type = {}
    contractor_rows = []
    for row in hours:
        service_label = db.SERVICE_TYPES.get(row["service_type"], row["service_type"] or "Other")
        dept = row.get("beneficiary_dept")
        item = by_type.setdefault(service_label, {"service_type": service_label, "hours": 0.0})
        item["hours"] += float(row["hours"] or 0)
        contractor_rows.append({
            "service_type": service_label,
            "beneficiary_department": db.dept_en(dept) if dept else "Not recorded",
            "beneficiary_dept": dept,
            "hours": _round(row["hours"]),
            "plan_linked": bool(row.get("linked_plan_code")),
        })

    statuses = {
        "Total Requests": len(period_rows),
        "Completed": sum(1 for row in period_rows if row.get("status") == "C"),
        "In Progress": sum(1 for row in period_rows if row.get("status") == "O"),
        "Pending": sum(1 for row in period_rows if row.get("status") == "P"),
        # The current SR workflow has no independent Cancelled state.
        "Cancelled": 0,
        "Open Requests": sum(1 for row in period_rows if row.get("status") != "C"),
    }
    delivery_by_request = {}
    for row in rows:
        events = db.query(
            "SELECT ts,new_value,note FROM events WHERE doc_no=? "
            "AND event='SR_DELAY_EVALUATION' ORDER BY id",
            (row["doc_no"],),
        )
        for event in events:
            if _in_period(event.get("ts"), start, end):
                delivery_by_request[row["doc_no"]] = {
                    "service_request": row["doc_no"],
                    "service_type": db.SERVICE_TYPES.get(
                        row.get("service_type"), row.get("service_type") or "Other"
                    ),
                    "evaluation": event.get("new_value") or event.get("note"),
                    "date": event.get("ts"),
                }
    delivery_events = list(delivery_by_request.values())
    on_time = sum(1 for item in delivery_events
                  if item["evaluation"] == "Service Delivered on Time")
    delayed = sum(1 for item in delivery_events
                  if item["evaluation"] == "Service Delayed")
    delay_by_type = {}
    for item in delivery_events:
        bucket = delay_by_type.setdefault(item["service_type"], {
            "service_type": item["service_type"], "on_time": 0, "delayed": 0
        })
        if item["evaluation"] == "Service Delivered on Time":
            bucket["on_time"] += 1
        elif item["evaluation"] == "Service Delayed":
            bucket["delayed"] += 1
    otif = {
        "eligible_requests": len(delivery_events),
        "achieved": on_time,
        "delayed": delayed,
        "percentage": round(100 * on_time / len(delivery_events), 1)
        if delivery_events else None,
    }
    return {
        "requests": period_rows,
        "hours_by_type": [
            {"service_type": row["service_type"], "hours": _round(row["hours"])}
            for row in sorted(by_type.values(), key=lambda item: item["service_type"])
        ],
        "contractor_hours": contractor_rows,
        "statuses": statuses,
        "otif": otif,
        "delivery_evaluation": {
            "on_time": on_time,
            "delayed": delayed,
            "total_evaluated": len(delivery_events),
            "by_service_type": list(delay_by_type.values()),
            "records": delivery_events,
        },
    }



def _material_data(start, end):
    """Recorded material issues for Work Orders and Service Requests."""
    rows = db.query(
        "SELECT 'Work Order' AS source_type,p.job_no AS document_no,j.exec_dept AS department,"
        "p.stock_no,p.description,p.unit,p.qty,p.returned,j.doc_date "
        "FROM spare_parts p JOIN jobs j ON j.doc_no=p.job_no "
        "WHERE j.doc_date BETWEEN ? AND ? "
        "UNION ALL "
        "SELECT 'Service Request' AS source_type,s.doc_no AS document_no,"
        "COALESCE(j.exec_dept,w.exec_dept,s.requesting_dept) AS department,"
        "m.stock_no,m.description,m.unit,m.qty,m.returned,s.doc_date "
        "FROM sr_materials m JOIN service_requests s ON s.doc_no=m.sr_no "
        "LEFT JOIN jobs j ON j.doc_no=s.job_no "
        "LEFT JOIN work_requests w ON w.doc_no=s.wr_no "
        "WHERE s.doc_date BETWEEN ? AND ? "
        "ORDER BY doc_date,document_no",
        (start, end, start, end),
    )
    issues = []
    by_department = {}
    for row in rows:
        qty = float(row.get("qty") or 0)
        returned = float(row.get("returned") or 0)
        net = max(0.0, qty - returned)
        dept = row.get("department") or "Unassigned"
        item = {
            "source_type": row["source_type"],
            "document_no": row["document_no"],
            "department": dept,
            "department_name": (
                db.dept_en(dept) if dept in MAINTENANCE_DEPARTMENTS else dept
            ),
            "stock_no": row.get("stock_no") or "",
            "description": row.get("description") or "",
            "unit": row.get("unit") or "",
            "issued_quantity": _round(qty),
            "returned_quantity": _round(returned),
            "net_quantity": _round(net),
            "date": row.get("doc_date"),
        }
        issues.append(item)
        unit_key = row.get("unit") or "Unit not recorded"
        bucket = by_department.setdefault((dept, unit_key), {
            "department": dept,
            "department_name": item["department_name"],
            "unit": unit_key,
            "issue_lines": 0,
            "net_quantity": 0.0,
        })
        bucket["issue_lines"] += 1
        bucket["net_quantity"] += net

    unavailable_rows = db.query(
        "SELECT e.doc_no,e.ts,e.note,j.exec_dept "
        "FROM events e JOIN jobs j ON j.doc_no=e.doc_no "
        "WHERE e.event='JOB_PENDING' "
        "AND e.field='Execution readiness: Materials / Spare Parts' "
        "AND substr(e.ts,1,10) BETWEEN ? AND ? "
        "ORDER BY e.ts,e.id",
        (start, end),
    )
    unavailable = [{
        "document_no": row["doc_no"],
        "department": row.get("exec_dept") or "Unassigned",
        "department_name": (
            db.dept_en(row["exec_dept"])
            if row.get("exec_dept") in MAINTENANCE_DEPARTMENTS
            else row.get("exec_dept") or "Unassigned"
        ),
        "date": row.get("ts"),
        "reason": row.get("note") or "",
    } for row in unavailable_rows]

    supported_documents = len({
        (item["source_type"], item["document_no"]) for item in issues
    })
    return {
        "total_issue_lines": len(issues),
        "supported_documents": supported_documents,
        "by_department": [
            dict(item, net_quantity=_round(item["net_quantity"]))
            for _, item in sorted(by_department.items())
        ],
        "issues": issues,
        "recorded_unavailability": unavailable,
        "unavailability_count": len(unavailable),
    }


def _work_groups(start, end, job_statuses):
    groups = db.query(
        "SELECT * FROM work_groups WHERE doc_date BETWEEN ? AND ? ORDER BY doc_date,group_no",
        (start, end),
    )
    out = []
    for group in groups:
        children = db.query(
            "SELECT doc_no,exec_dept,doc_type FROM jobs WHERE group_no=? AND doc_type='WO' "
            "ORDER BY doc_no",
            (group["group_no"],),
        )
        departments = sorted({row["exec_dept"] for row in children if row.get("exec_dept")})
        completed = sum(
            1 for row in children
            if job_statuses.get(row["doc_no"], {}).get("status") == "Complete"
        )
        out.append({
            "group_no": group["group_no"],
            "title": group["title"],
            "departments": departments,
            "department_names": [db.dept_en(code) for code in departments],
            "status": group.get("status"),
            "wo_count": len(children),
            "completion_percentage": (
                round(100 * completed / len(children), 1) if children else 0.0
            ),
        })
    return out


def _significant_activity_data(jobs, events_by_doc, job_statuses, hours_by_job, start, end):
    candidates = []
    selected = []
    for job in jobs:
        if job.get("doc_type") not in ("WO", "JC"):
            continue
        hours = float(hours_by_job.get(job["doc_no"], {}).get("total_hours") or 0)
        period_activity = any(
            event.get("event") in (
                "JOB_STARTED", "JOB_REOPENED", "JOB_COMPLETED", "JOB_ACCEPTED"
            )
            and _in_period(event.get("ts"), start, end)
            for event in events_by_doc.get(job["doc_no"], [])
        )
        in_scope = (
            _in_period(job.get("doc_date"), start, end)
            or hours > 0 or period_activity
        )
        current_status = (
            job_statuses.get(job["doc_no"], {}).get("status")
            if job.get("doc_type") == "WO"
            else ("Complete" if job.get("status") == "C" else "Not Completed")
        )
        work_performed = (
            hours > 0
            or current_status in (
                "In Progress", "Suspended", "Awaiting Requester Acceptance", "Complete"
            )
        )
        if not in_scope or not work_performed:
            continue
        history = [
            event for event in events_by_doc.get(job["doc_no"], [])
            if event.get("event") == "PLANNING_REPORT_SIGNIFICANT"
            and str(event.get("ts") or "")[:10] <= end
        ]
        state = history[-1].get("new_value") if history else ""
        item = {
            "document_no": job["doc_no"],
            "document_type": job.get("doc_type"),
            "date": job.get("doc_date"),
            "description": job.get("description") or job.get("remarks") or "",
            "department_name": (
                db.dept_en(job.get("exec_dept"))
                if job.get("exec_dept") in MAINTENANCE_DEPARTMENTS
                else job.get("exec_dept") or "Unassigned"
            ),
            "status": current_status,
            "actual_hours": _round(hours),
            "selected": state == "SELECTED",
        }
        candidates.append(item)
        if item["selected"]:
            selected.append(item)
    return candidates, selected


def _planning_notes(start, end):
    rows = db.query(
        "SELECT doc_no,ts,actor,note FROM events "
        "WHERE event IN ('PLAN_NOTE','PLAN_KEPT') AND substr(ts,1,10) BETWEEN ? AND ? "
        "AND COALESCE(note,'')<>'' ORDER BY ts,id",
        (start, end),
    )
    return [{
        "plan_code": row.get("doc_no") or "",
        "date": row.get("ts") or "",
        "actor": row.get("actor") or "",
        "note": row.get("note") or "",
    } for row in rows]


def _inspection_findings(start, end):
    rows = db.query(
        "SELECT doc_no,doc_date,tag_no,equipment_name,scope,findings,recommendations,"
        "status,submitted_at,sent_at,plan_code "
        "FROM inspection_reports WHERE doc_date<=? ORDER BY doc_date,doc_no",
        (end,),
    )
    return [
        {
            "report_no": row["doc_no"],
            "date": row.get("sent_at") or row.get("submitted_at") or row["doc_date"],
            "equipment": row.get("tag_no") or row.get("equipment_name") or "—",
            "scope": row.get("scope") or "—",
            "findings": row.get("findings") or "",
            "recommendations": row.get("recommendations") or "",
            "status": row.get("status"),
            "plan_linked": bool(row.get("plan_code")),
        }
        for row in rows
        if (row.get("findings") or row.get("recommendations"))
        and (
            _in_period(row.get("sent_at"), start, end)
            or _in_period(row.get("submitted_at"), start, end)
            or _in_period(row.get("doc_date"), start, end)
        )
    ]


def _annual_maintenance_plan(start, end):
    items = []
    for production in db.dept_codes("PRODUCTION"):
        due = db.plan_due_items(production, on_date=_as_date(end, "end date"))
        for item in due:
            scheduled = f"{int(item['year']):04d}-{int(item['month']):02d}-01"
            if start <= scheduled <= end:
                items.append(dict(item, prod_dept=production))
    # plan_due_items already groups rows belonging to the same plan item.
    completed = sum(1 for item in items if item.get("status") == "C")
    in_progress = sum(1 for item in items if item.get("status") == "O")
    return {
        "available": True,
        "total_items": len(items),
        "completed": completed,
        "in_progress": in_progress,
        "not_completed": len(items) - completed,
        "completion_percentage": (
            round(100 * completed / len(items), 1) if items else 0.0
        ),
        "overdue_items": sum(1 for item in items if item.get("unexec")),
        "items": items,
    }


def _annual_inspection_plan(start, end):
    """Report independent inspection-plan items; linked reports determine progress."""
    start_day = _as_date(start, "start date")
    end_day = _as_date(end, "end date")
    rows = db.query(
        "SELECT i.*,e.tag_no,e.name AS equipment_name,e.location "
        "FROM plan_items i JOIN equipment e ON e.id=i.equipment_id "
        "WHERE i.plan_type LIKE 'INSPECTION:%' AND i.dept='INSP' "
        "AND i.year*12+i.month BETWEEN ? AND ? "
        "ORDER BY i.year,i.month,i.eq_type,e.tag_no",
        (start_day.year * 12 + start_day.month,
         end_day.year * 12 + end_day.month),
    )
    items = []
    for row in rows:
        reports = db.query(
            "SELECT doc_no,status,submitted_at,sent_at FROM inspection_reports "
            "WHERE plan_code=? ORDER BY doc_date,doc_no",
            (row.get("plan_code"),),
        ) if row.get("plan_code") else []
        if reports and all(report.get("status") == "C" for report in reports):
            state = "Completed"
        elif reports:
            state = "In Progress"
        else:
            state = "Not Completed"
        due_date = f"{int(row['year']):04d}-{int(row['month']):02d}-01"
        overdue = (int(row["year"]), int(row["month"])) < (end_day.year, end_day.month) and state != "Completed"
        items.append({
            "plan_code": row.get("plan_code"),
            "year": row.get("year"),
            "month": row.get("month"),
            "required_execution_month": due_date,
            "inspection_type": row.get("eq_type") or "—",
            "equipment_number": row.get("tag_no") or row.get("equipment_name") or "—",
            "location": row.get("location") or "—",
            "executing_department": row.get("dept"),
            "status": state,
            "linked_reports": [report["doc_no"] for report in reports],
            "overdue": overdue,
        })
    completed = sum(1 for item in items if item["status"] == "Completed")
    in_progress = sum(1 for item in items if item["status"] == "In Progress")
    return {
        "available": True,
        "total_items": len(items),
        "completed": completed,
        "in_progress": in_progress,
        "not_completed": len(items) - completed,
        "completion_percentage": round(100 * completed / len(items), 1) if items else 0.0,
        "overdue_items": sum(1 for item in items if item["overdue"]),
        "items": items,
    }


def build_report(start_date, end_date):
    """Return the Planning report data for an inclusive date range.

    The result is the single data source for the on-screen report and Word/Excel
    exports. No operational data is written or inferred where the source is absent.
    """
    start = _as_date(start_date, "start date").isoformat()
    end = _as_date(end_date, "end date").isoformat()
    if start > end:
        raise ValueError("The start date must not be later than the end date")

    jobs, events_by_doc = _load_jobs(end)
    job_statuses = {
        job["doc_no"]: _status_at_cutoff(
            job, events_by_doc.get(job["doc_no"], []), end
        )
        for job in jobs if job["doc_type"] == "WO"
    }
    hours_by_job = _hours_by_job(start, end)

    work_orders = [
        job for job in jobs
        if job["doc_type"] == "WO" and _in_period(job.get("doc_date"), start, end)
    ]
    job_cards = [
        job for job in jobs
        if job["doc_type"] == "JC" and _in_period(job.get("doc_date"), start, end)
    ]

    wo_groups = {}
    for job in work_orders:
        category = CATEGORY_LABELS.get(job.get("category"), "Unclassified")
        department = job.get("exec_dept") or "Unassigned"
        plan_group = "Annual Maintenance Plan Works" if _is_plan_linked(job) else "Regular Maintenance Works"
        key = (plan_group, category, department)
        row = wo_groups.setdefault(key, {"count": 0, "actual_hours": 0.0})
        row["count"] += 1
        row["actual_hours"] += float(hours_by_job.get(job["doc_no"], {}).get("total_hours") or 0)

    wo_breakdown = [
        {
            "plan_group": plan_group,
            "maintenance_type": category,
            "department": department,
            "department_name": db.dept_en(department) if department in MAINTENANCE_DEPARTMENTS else department,
            "wo_count": row["count"],
            "actual_hours": _round(row["actual_hours"]),
        }
        for (plan_group, category, department), row in sorted(wo_groups.items())
    ]

    jc_hours = {
        row["doc_no"]: float(hours_by_job.get(row["doc_no"], {}).get("tech_hours") or 0)
        + float(hours_by_job.get(row["doc_no"], {}).get("supervisor_hours") or 0)
        + float(hours_by_job.get(row["doc_no"], {}).get("overtime_hours") or 0)
        for row in job_cards
    }
    jc_total = len(job_cards)
    jc_completed = sum(
        1 for row in job_cards
        if row.get("status") == "C"
        and str(row.get("completed_at") or row.get("end_date") or "")[:10]
        and str(row.get("completed_at") or row.get("end_date") or "")[:10] <= end
    )
    jc_data = {
        "total": jc_total,
        "successfully_completed": jc_completed,
        "unsuccessful_or_not_completed": jc_total - jc_completed,
        "actual_man_hours": _round(sum(jc_hours.values())),
    }

    manpower, manpower_total, manpower_notes = _manpower_hours(start, end)
    services = _service_data(start, end)
    materials = _material_data(start, end)

    status_counts = {label: 0 for label in WO_STATUSES}
    status_hours = {label: 0.0 for label in WO_STATUSES}
    carryover_counts = {label: 0 for label in WO_STATUSES}
    status_dept = {}
    follow_up = []
    active_statuses = {
        "New", "Pending", "In Progress", "Suspended",
        "Awaiting Requester Acceptance",
    }
    for job in jobs:
        if job["doc_type"] != "WO":
            continue
        snapshot = job_statuses[job["doc_no"]]
        label = snapshot["status"]
        hours = float(hours_by_job.get(job["doc_no"], {}).get("total_hours") or 0)
        completed_in_period = any(
            event.get("event") in ("JOB_COMPLETED", "JOB_ACCEPTED")
            and _in_period(event.get("ts"), start, end)
            for event in events_by_doc.get(job["doc_no"], [])
        )
        issued_in_period = _in_period(job.get("doc_date"), start, end)
        carryover_open = not issued_in_period and label in active_statuses
        dept = job.get("exec_dept") or "Unassigned"
        if issued_in_period or completed_in_period:
            status_counts[label] += 1
            status_hours[label] += hours
            row = status_dept.setdefault(dept, {status: 0 for status in WO_STATUSES})
            row[label] += 1
        elif carryover_open:
            carryover_counts[label] += 1
        if not issued_in_period and not carryover_open and not completed_in_period:
            continue
        if label in ("Pending", "Suspended"):
            pending_at = snapshot.get("pending_at")
            duration = None
            if pending_at:
                try:
                    duration = max(0, (_as_date(end, "end date") - _as_date(pending_at, "pending date")).days)
                except ValueError:
                    duration = None
            follow_up.append({
                "wo_number": job["doc_no"],
                "department": db.dept_en(dept) if dept in MAINTENANCE_DEPARTMENTS else dept,
                "status": label,
                "reason": snapshot.get("reason") or "Reason not recorded",
                "duration_days": duration,
                "plan_linked": _is_plan_linked(job),
            })

    total_status_count = sum(status_counts.values())
    status_overview = [
        {
            "status": label,
            "wo_count": status_counts[label],
            "actual_hours": _round(status_hours[label]),
            "percentage": round(100 * status_counts[label] / total_status_count, 1)
            if total_status_count else 0.0,
        }
        for label in WO_STATUSES
    ]
    status_by_department = [
        {
            "department": dept,
            "department_name": db.dept_en(dept) if dept in MAINTENANCE_DEPARTMENTS else dept,
            **counts,
        }
        for dept, counts in sorted(status_dept.items())
    ]

    significant_groups = _work_groups(start, end, job_statuses)
    activity_candidates, individual_works = _significant_activity_data(
        jobs, events_by_doc, job_statuses, hours_by_job, start, end
    )
    planning_notes = _planning_notes(start, end)
    inspection_findings = _inspection_findings(start, end)
    annual_maintenance = _annual_maintenance_plan(start, end)
    annual_inspection = _annual_inspection_plan(start, end)

    return {
        "title": "Maintenance Activities Report",
        "department": "Planning & Programming Department",
        "start_date": start,
        "end_date": end,
        "work_orders": {
            "total": len(work_orders),
            "breakdown": wo_breakdown,
            "annual_plan_count": sum(1 for row in work_orders if _is_plan_linked(row)),
            "regular_count": sum(1 for row in work_orders if not _is_plan_linked(row)),
        },
        "job_cards": jc_data,
        "man_hours": {
            "departments": manpower,
            "total": manpower_total,
            "notes": manpower_notes,
            "contractor_hours_by_service_and_beneficiary": services["contractor_hours"],
        },
        "execution_status": {
            "overview": status_overview,
            "by_department": status_by_department,
            "pending_suspended": follow_up,
            "carryover_open": [
                {"status": label, "wo_count": carryover_counts[label]}
                for label in WO_STATUSES if carryover_counts[label]
            ],
            "period_work_order_count": len(work_orders),
        },
        "materials": materials,
        "service_requests": {
            "total": services["statuses"]["Total Requests"],
            "statuses": services["statuses"],
            "hours_by_type": services["hours_by_type"],
            "contractor_hours_by_service_and_beneficiary": services["contractor_hours"],
            "otif": services["otif"],
            "delivery_evaluation": services["delivery_evaluation"],
            "requests": [{
                "document_no": row.get("doc_no"),
                "date": row.get("doc_date"),
                "service_type": db.SERVICE_TYPES.get(
                    row.get("service_type"), row.get("service_type") or "Other"
                ),
                "status": {"C": "Completed", "O": "In Progress", "P": "Pending"}.get(
                    row.get("status"), row.get("status") or "Unknown"
                ),
                "requesting_department": row.get("requesting_dept") or "Not recorded",
                "beneficiary_department": (
                    db.dept_en(row.get("beneficiary_dept"))
                    if row.get("beneficiary_dept") in MAINTENANCE_DEPARTMENTS
                    else row.get("beneficiary_dept") or "Not recorded"
                ),
                "plan_linked": bool(row.get("linked_plan_code")),
                "delivery_evaluation": next((
                    item["evaluation"] for item in services["delivery_evaluation"]["records"]
                    if item["service_request"] == row.get("doc_no")
                ), "Not Evaluated"),
            } for row in services["requests"]],
        },
        "significant_activities": {
            "work_groups": significant_groups,
            "individual_works": individual_works,
            "candidates": activity_candidates,
            "individual_works_configuration_available": True,
            "inspection_findings": inspection_findings,
        },
        "planning_notes": planning_notes,
        "annual_plans": {
            "maintenance": annual_maintenance,
            "inspection": annual_inspection,
        },
        "notes": manpower_notes + (
            [annual_inspection["reason"]] if not annual_inspection["available"] else []
        ),
        "source_metadata": {
            "read_only": True,
            "status_as_of": end,
            "man_hours_source": "manpower_daily + daily_workday_types + labor_log",
            "service_hours_source": "sr_labor_log",
        },
    }
