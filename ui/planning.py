"""Maintenance Planning page renderer.

This module owns presentation for the Planning home page. Database operations
and shared business helpers are injected by app.py, keeping business logic
outside the UI package.
"""
from datetime import date

from ui.theme import apply_planning_theme
from ui.footer import render_dashboard_footer


def render_planning_home(*, st, pd, db, cdb, job_rows, fmt_prio, fmt_status):
    """Maintenance Planning workspace with a single unified live work queue."""
    ov = cdb("planning_overview")
    today = date.today()
    new_count = sum(1 for w in ov["new_wr"] if w["status"] == "NEW")
    study_count = sum(1 for w in ov["new_wr"] if w["status"] == "STUDY")
    pending_sr_acceptance = sum(
        1 for x in ov["open_sr"]
        if x["status"] == "C" and not x.get("accepted_date")
    )
    open_wo_count = len(ov["open_wo"])

    apply_planning_theme(st)

    st.markdown('<div class="planning-section-label">Operational Overview</div>', unsafe_allow_html=True)
    cards = [
        ("NEW WORK REQUESTS", new_count, "Awaiting initial review", "",
         '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M7 3.8h8l3 3V20H7z"/><path d="M15 3.8v3.5h3"/><path d="M10 11h5M10 14.5h5M10 18h3"/></svg>'),
        ("UNDER STUDY", study_count, "Planning assessment in progress", "gold",
         '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/></svg>'),
        ("OPEN WORK ORDERS", open_wo_count, "Execution in progress", "blue",
         '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19 13.5a7 7 0 0 0 0-3l2-1.5-2-3.4-2.4 1a7 7 0 0 0-2.6-1.5L13.6 2h-3.2L10 5.1a7 7 0 0 0-2.6 1.5l-2.4-1L3 9l2 1.5a7 7 0 0 0 0 3L3 15l2 3.4 2.4-1a7 7 0 0 0 2.6 1.5l.4 3.1h3.2l.4-3.1a7 7 0 0 0 2.6-1.5l2.4 1 2-3.4z"/></svg>'),
        ("AWAITING ACCEPTANCE", pending_sr_acceptance, "Completed service requests", "olive",
         '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="m7.5 12.2 3 3 6-6.3"/></svg>'),
    ]
    cols = st.columns(4, gap="medium")
    for col, (label, value, note, tone, icon_svg) in zip(cols, cards):
        col.markdown(
            f'<div class="planning-kpi {tone}">'
            f'<div class="planning-kpi-icon">{icon_svg}</div>'
            f'<div class="planning-kpi-content">'
            f'<div class="planning-kpi-value">{value:,}</div>'
            f'<div class="planning-kpi-label">{label}</div>'
            f'<div class="planning-kpi-note">{note}</div>'
            f'</div></div>',
            unsafe_allow_html=True
        )

    # Build one operational register from the existing WR, WO and SR overview data.
    queue = []
    for w in ov["new_wr"]:
        queue.append({
            "type": "Work Request",
            "reference": w.get("doc_no", ""),
            "description": w.get("description", ""),
            "department_company": w.get("exec_dept") or w.get("requesting_dept") or "—",
            "status": db.WR_STATUS.get(w.get("status"), w.get("status", "—")),
            "priority": fmt_prio(w.get("priority")) or "—",
            "date": w.get("doc_date", ""),
        })
    for j in job_rows(ov["open_wo"]):
        queue.append({
            "type": "Work Order",
            "reference": j.get("doc_no", ""),
            "description": j.get("description", ""),
            "department_company": db.dept_en(j.get("exec_dept")) or "—",
            "status": fmt_status(j.get("status") or j.get("stage") or "Open"),
            "priority": j.get("priority") or "—",
            "date": j.get("doc_date", ""),
        })
    for x in ov["open_sr"]:
        sr_status = ("Awaiting Requester Acceptance"
                     if x.get("status") == "C" and not x.get("accepted_date")
                     else fmt_status(x.get("status")))
        queue.append({
            "type": "Service Request",
            "reference": x.get("doc_no", ""),
            "description": x.get("description", ""),
            "department_company": x.get("executor") or "—",
            "status": sr_status,
            "priority": fmt_prio(x.get("priority")) if x.get("priority") else "—",
            "date": x.get("doc_date", ""),
        })

    # Priority order is consistent across the quick filters and sorting.
    priority_order = {"Emergency": 0, "Urgent": 1, "Shutdown": 2, "Normal": 3, "—": 4}
    priority_counts = {
        p: sum(1 for row in queue if row.get("priority") == p)
        for p in ("Emergency", "Urgent", "Shutdown", "Normal")
    }
    priority_options = [
        f"All ({len(queue)})",
        f"Emergency ({priority_counts['Emergency']})",
        f"Urgent ({priority_counts['Urgent']})",
        f"Shutdown ({priority_counts['Shutdown']})",
        f"Normal ({priority_counts['Normal']})",
    ]

    st.markdown(
        '<div class="planning-queue-heading">▤ &nbsp; Work Queue</div>'
        '<div class="planning-queue-note">Unified live register for active Work Requests, Work Orders, and Service Requests, including completed service requests awaiting acceptance.</div>',
        unsafe_allow_html=True
    )

    # Quick priority tabs use the exact LERCO-approved meaning and color convention.
    priority_choice = st.segmented_control(
        "Priority filter", priority_options, default=priority_options[0],
        key="planning_priority_filter", label_visibility="collapsed"
    ) or priority_options[0]
    selected_priority = priority_choice.split(" (", 1)[0]

    filter_cols = st.columns([1.35, 1.35, 2.7, 1.75], gap="small")
    type_options = ["All"] + sorted({row["type"] for row in queue})
    status_options = ["All"] + sorted({row["status"] for row in queue})
    selected_type = filter_cols[0].selectbox(
        "Type", type_options, key="planning_queue_type"
    )
    selected_status = filter_cols[1].selectbox(
        "Status", status_options, key="planning_queue_status"
    )
    search_text = filter_cols[2].text_input(
        "Search", key="planning_queue_search",
        placeholder="Search by reference or description..."
    )
    sort_choice = filter_cols[3].selectbox(
        "Sort by",
        ["Priority (highest first)", "Date (newest first)", "Date (oldest first)",
         "Type", "Reference"],
        key="planning_queue_sort"
    )

    filtered = list(queue)
    if selected_priority != "All":
        filtered = [row for row in filtered if row.get("priority") == selected_priority]
    if selected_type != "All":
        filtered = [row for row in filtered if row["type"] == selected_type]
    if selected_status != "All":
        filtered = [row for row in filtered if row["status"] == selected_status]
    terms = (search_text or "").strip().lower().split()
    if terms:
        filtered = [
            row for row in filtered
            if all(term in " ".join(str(row.get(k, "")) for k in
                                    ("reference", "description", "department_company",
                                     "type", "status", "priority")).lower()
                   for term in terms)
        ]

    if sort_choice == "Priority (highest first)":
        filtered.sort(key=lambda row: (
            priority_order.get(row.get("priority"), 5), row.get("date") or "", row.get("reference") or ""
        ))
    elif sort_choice == "Date (newest first)":
        filtered.sort(key=lambda row: (row.get("date") or "", row.get("reference") or ""), reverse=True)
    elif sort_choice == "Date (oldest first)":
        filtered.sort(key=lambda row: (row.get("date") or "", row.get("reference") or ""))
    elif sort_choice == "Type":
        filtered.sort(key=lambda row: (row.get("type") or "", row.get("date") or ""), reverse=False)
    else:
        filtered.sort(key=lambda row: row.get("reference") or "", reverse=False)

    if filtered:
        table_rows = []
        for idx, row in enumerate(filtered, 1):
            table_rows.append({
                "#": idx,
                "Type": row["type"],
                "Request / Order No.": row["reference"],
                "Description": row["description"],
                "Department / Company": row["department_company"],
                "Status": row["status"],
                "Priority": row["priority"],
                "Date": row["date"],
            })
        df = pd.DataFrame(table_rows)

        def _priority_cell_style(value):
            styles = {
                "Emergency": "background-color:#F8D7DA;color:#8F1D28;font-weight:850;text-align:center;border-radius:10px;",
                "Urgent": "background-color:#FFF0A6;color:#6F5500;font-weight:850;text-align:center;border-radius:10px;",
                "Shutdown": "background-color:#F9DFC5;color:#8A4B16;font-weight:800;text-align:center;border-radius:10px;",
                "Normal": "background-color:#F7F8F4;color:#455338;font-weight:700;text-align:center;border-radius:10px;",
                "—": "background-color:#F7F8F4;color:#65705D;text-align:center;",
            }
            return styles.get(str(value), "text-align:center;")

        styled_df = df.style.apply(
            lambda column: [_priority_cell_style(value) for value in column],
            subset=["Priority"]
        )
        st.caption(f"Showing {len(filtered)} of {len(queue)} active records.")
        st.dataframe(
            styled_df, hide_index=True, width="stretch",
            height=min(430, max(230, 38 * min(len(filtered), 10) + 45)),
            column_config={
                "#": st.column_config.NumberColumn(width="small"),
                "Type": st.column_config.TextColumn(width="medium"),
                "Request / Order No.": st.column_config.TextColumn(width="medium"),
                "Description": st.column_config.TextColumn(width="large"),
                "Department / Company": st.column_config.TextColumn(width="medium"),
                "Status": st.column_config.TextColumn(width="medium"),
                "Priority": st.column_config.TextColumn(width="small"),
                "Date": st.column_config.TextColumn(width="small"),
            },
        )
    else:
        st.info("No active work items match the selected filters.")

    render_dashboard_footer(st)
