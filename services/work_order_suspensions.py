"""Work Order execution suspension history reconstructed from the event log."""
from datetime import datetime, date, time, timedelta


def _dt(value):
    if not value:
        return None
    raw = str(value).strip()
    try:
        return datetime.fromisoformat(raw)
    except ValueError:
        return None


def suspension_periods(db, start_date, end_date, dept=None):
    """Return post-start suspension periods overlapping a reporting date range."""
    start = start_date if isinstance(start_date, date) else date.fromisoformat(str(start_date)[:10])
    end = end_date if isinstance(end_date, date) else date.fromisoformat(str(end_date)[:10])
    range_start = datetime.combine(start, time.min)
    range_end = datetime.combine(end, time.max)
    params = [end.isoformat()]
    sql = ("SELECT * FROM jobs WHERE doc_type='WO' AND doc_date<=? ")
    if dept:
        sql += "AND exec_dept=? "
        params.append(dept)
    jobs = db.query(sql + "ORDER BY doc_no", tuple(params))
    if not jobs:
        return []
    numbers = [j["doc_no"] for j in jobs]
    marks = ",".join("?" for _ in numbers)
    events = db.query(
        "SELECT doc_no,ts,event,note,actor,id FROM events WHERE doc_no IN (" + marks + ") "
        "AND event IN ('JOB_STARTED','JOB_REOPENED','JOB_PENDING','JOB_COMPLETED') ORDER BY ts,id",
        tuple(numbers),
    )
    by_doc = {}
    for event in events:
        by_doc.setdefault(event["doc_no"], []).append(event)
    results = []
    for job in jobs:
        history = by_doc.get(job["doc_no"], [])
        started = bool(job.get("start_date"))
        active = None
        periods = []
        for event in history:
            when = _dt(event.get("ts"))
            if not when:
                continue
            name = event.get("event")
            if name in ("JOB_STARTED", "JOB_REOPENED"):
                started = True
                if active:
                    periods.append((active, when, active_event))
                    active = None
            elif name == "JOB_PENDING" and started and active is None:
                active, active_event = when, event
            elif name == "JOB_COMPLETED" and active:
                periods.append((active, when, active_event))
                active = None
        if active:
            periods.append((active, range_end if range_end < datetime.now() else datetime.now(), active_event))
        for began, ended, event in periods:
            if began > range_end or ended < range_start:
                continue
            clipped_end = min(ended, range_end)
            duration = max(0, int((clipped_end - began).total_seconds() // 86400))
            threshold = float(db.get_setting("suspension_alert_days") or 14)
            results.append({
                "doc_no": job["doc_no"],
                "exec_dept": job.get("exec_dept"),
                "wr_no": job.get("wr_no"),
                "description": job.get("description") or "",
                "start_date": job.get("start_date") or "",
                "suspension_start": began.strftime("%Y-%m-%d %H:%M"),
                "suspension_end": None if ended >= datetime.now() else ended.strftime("%Y-%m-%d %H:%M"),
                "duration_days": duration,
                "long_suspended": duration >= threshold,
                "reason": event.get("note") or job.get("remarks") or "No suspension reason recorded",
                "actor": event.get("actor") or "",
                "status": job.get("status"),
            })
    return results
