"""Home page for Mechanical, Electrical, and Instrumentation departments."""


def render_maintenance_home(
    *, st, db, date, dept, render_kpi_cards, job_rows,
    apply_table_controls, record_browser, table_height, job_readonly,
    render_home_daily_workday_settings=None,
):
    """Render maintenance work-order KPIs and the open work register."""
    st.header(f"{db.dept_en(dept)} — Home")
    st.caption(f"Current operational status · {date.today().strftime('%d %b %Y')}")
    if render_home_daily_workday_settings:
        render_home_daily_workday_settings()
    g = db.maint_overview(dept)
    all_open = sum(len(g[k]) for k in ("new", "ready", "waiting_sr", "in_progress", "awaiting"))
    today_capacity = db.get_daily_labor_capacity(date.today(), dept)
    if not today_capacity["has_manpower"]:
        st.warning("Daily manpower has not been entered. Save technician attendance before recording regular TECH hours.")
    else:
        render_kpi_cards(st, [
            ("Available Technician Hours", f'{today_capacity["capacity"]:g} h', "Daily capacity: technicians present × standard hours", "", "hours"),
            ("Consumed Technician Hours", f'{today_capacity["used"]:g} h', "Regular technician hours already recorded", "", "hours"),
            ("Remaining Technician Hours", f'{today_capacity["remaining"]:g} h', "Available capacity not yet used", "", "hours"),
            ("Hours Utilization", f'{(today_capacity["used"] / today_capacity["capacity"] * 100):.1f}%' if today_capacity["capacity"] else "0.0%", "Consumed hours as a share of available capacity", "", "hours"),
        ])
    render_kpi_cards(st, [
        ("Supervisor Hours Limit", f'{today_capacity["supervisor_limit"]:g} h',
         f'{today_capacity["supervisors"]} supervisors × {today_capacity["supervisor_hours_per_day"]:g} h/day', "", "people"),
        ("Consumed Supervisor Hours", f'{today_capacity["supervisor_used"]:g} h',
         "Regular supervisor hours recorded today", "", "hours"),
        ("Remaining Supervisor Hours", f'{today_capacity["supervisor_remaining"]:g} h',
         "Supervisor allowance not yet used", "", "hours"),
    ])
    render_kpi_cards(st, [
        ("Open Work Orders", all_open, "Work orders currently in the maintenance workflow", "", "work"),
        ("Awaiting Inspection / Stock Check", len(g["new"]), "New orders awaiting inspection or material check", "", "clock"),
        ("Ready / In Progress", len(g["ready"]) + len(g["in_progress"]), "Orders ready for or undergoing execution", "blue", "work"),
        ("Awaiting Requester Acceptance", len(g["awaiting"]), "Completed work awaiting requester acceptance", "", "check"),
    ])
    with st.container():
        names = {
            "new": "New (Awaiting Inspection)",
            "ready": "Ready for Execution",
            "waiting_sr": "Awaiting Service",
            "in_progress": "In Progress",
            "awaiting": "Awaiting Requester Acceptance",
        }
        allj = [j for k in names for j in g[k]]
        if not allj:
            st.success("No open Work Orders.")
            return

        rows = []
        for status_key, status_jobs in g.items():
            if status_key not in names:
                continue
            for job in status_jobs:
                row = dict(job)
                row["_home_status"] = status_key
                rows.append(row)
        rows = job_rows(rows)
        for row in rows:
            if row.get("doc_type") == "JC":
                row["progress"] = None

        status_counts = {key: len(g[key]) for key in names}
        maintenance_columns = {
            "doc_no": "No.", "doc_type": "Type", "equip": "Equipment",
            "description": "Description", "stage": "Stage",
        }
        if any(j.get("doc_type") == "WO" for j in rows):
            maintenance_columns["progress"] = "Progress %"
        maintenance_columns["age"] = "Age"
        maintenance_columns["notes"] = "Notes"
        maintenance_columns["priority"] = "Priority"

        filtered_rows = apply_table_controls(
            st, rows, maintenance_columns, key="maintenance_home_work_orders",
            filters=[
                {
                    "key": "status", "label": "Status", "field": "_home_status",
                    "inline": True, "width": 1.8,
                    "options": list(names),
                    "default": "new" if status_counts["new"] else "All",
                    "format_func": lambda value: (
                        f"{names[value]} ({status_counts[value]})" if value in names
                        else f"All ({len(rows)})" if value == "All" else value
                    ),
                },
                {
                    "key": "priority", "label": "Priority", "field": "priority",
                },
                {
                    "key": "doc_type", "label": "Document Type", "field": "doc_type",
                    "options": ["WO", "JC"],
                    "format_func": lambda value: "Work Order" if value == "WO"
                    else "Job Card" if value == "JC" else value,
                },
            ],
            sort_options=["date_desc", "date_asc", "priority", "age_desc",
                          "progress_asc", "doc_asc"],
            default_sort="date_desc",
            date_key="doc_date" if "doc_date" in rows[0] else None,
            search_placeholder="Search number, equipment, description...",
            show_sort=True,
        )
        sel, detail = record_browser(
            filtered_rows, maintenance_columns, "maintenance_home_work_orders",
            title="Work Order List", height=table_height(len(filtered_rows), 430),
            progress="Progress %" if "progress" in maintenance_columns else None,
            filter_rows=False, details_expanded=True,
            panel_height=900, table_height=800,
        )
        if sel:
            with detail:
                job = db.get_job(sel["doc_no"])
                if not job:
                    st.warning("The selected record could not be loaded.")
                else:
                    job_readonly(job)
