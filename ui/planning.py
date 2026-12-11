"""Planning home: four transaction tabs with clickable status indicators."""
import pandas as pd

from ui.filters import apply_table_controls
from ui.kpi import render_kpi_cards
from ui.theme import apply_planning_theme

_PRIORITY_CELL = {
    "Emergency": ("#FF4C4C", "#FFFFFF", "#8F1D1D"),
    "Urgent": ("#FFFF4C", "#493800", "#B89B28"),
    "Shutdown": ("#FDBA55", "#56300B", "#C8873B"),
    "Normal": ("#FFFFFF", "#354A39", "#C8D8B8"),
}


def _next_metric_filter(current, clicked_filter, default_filter):
    """Return the next selected filter, toggling a selected metric back to default."""
    return default_filter if current == clicked_filter else clicked_filter


def _set_metric_filter(state_key, clicked_filter, default_filter):
    """Update filter state in the widget callback, before the rerun renders controls."""
    import streamlit as st

    current = st.session_state.get(state_key, default_filter)
    st.session_state[state_key] = _next_metric_filter(
        current, clicked_filter, default_filter
    )


def _mini_filter_metrics(st, items, key, default_filter="all"):
    """Render compact indicators and recover safely from obsolete saved filters."""
    state_key = f"{key}_active_filter"
    valid_filters = {item[0] for item in items}
    active = st.session_state.get(state_key, default_filter)
    if active not in valid_filters:
        active = default_filter
        st.session_state[state_key] = active

    cols = st.columns(len(items), gap="small")
    for col, (filter_key, label, value) in zip(cols, items):
        with col:
            selected = active == filter_key
            st.button(
                f"{label}\n{value}",
                key=f"{key}_metric_{filter_key}",
                type="primary" if selected else "secondary",
                use_container_width=True,
                on_click=_set_metric_filter,
                args=(state_key, filter_key, default_filter),
            )
    return st.session_state.get(state_key, default_filter)


def _filter_status_rows(rows, active_filter, predicates):
    if active_filter == "all":
        return rows
    predicate = predicates.get(active_filter)
    return [row for row in rows if predicate and predicate(row)]


def _render_records_table(st, pd, rows, labels, key, search, active_filter="all",
                          predicates=None):
    rows = _filter_status_rows(rows, active_filter, predicates or {})
    if not rows:
        st.info("No open records match this status.")
        return
    filtered = apply_table_controls(
        st, rows, labels, key=key, filters=[],
        sort_options=["date_desc", "date_asc", "priority", "doc_asc"],
        default_sort="date_desc", date_key="", search_placeholder=search,
    )
    if not filtered:
        st.info("No records match the current search.")
        return
    display_rows = [
        {label: (row.get(field) if row.get(field) not in (None, "") else "—")
         for field, label in labels.items()}
        for row in filtered
    ]
    frame = pd.DataFrame(display_rows)

    def priority_style(value):
        bg, fg, border = _PRIORITY_CELL.get(
            str(value or "").strip(),
            ("#FFFFFF", "#354A39", "#C8D8B8"))
        return (
            f"background-color:{bg};color:{fg};font-weight:800;"
            f"text-align:center;border-left:4px solid {border};"
        )

    # Style only the Priority column instead of evaluating every cell in each row.
    styled = frame.style.map(priority_style, subset=["Priority"])
    width_map = {
        "Description": 300, "Work Description": 300, "Notes": 220,
        "Blocker / Notes": 220, "Equipment / Location": 180,
        "Requesting Department / Entity": 170,
        "Executing Department / Company": 170,
    }
    config = {
        column: st.column_config.TextColumn(
            width=width_map.get(column, 115)
        )
        for column in frame.columns
    }
    st.caption(f"{len(filtered)} records shown.")
    st.dataframe(
        styled, hide_index=True, width="stretch", height=470,
        column_config=config,
    )


def render_planning_home(*, st, pd, view_model, render_details=None):
    """Render daily Planning indicators and four full-width filtered tables."""
    apply_planning_theme(st)
    st.markdown(
        '<style>'
        '.planning-kpi.compact{min-height:78px!important;height:78px!important;'
        'padding:7px 9px!important;gap:7px!important;}'
        '.planning-kpi.compact .planning-kpi-icon{width:28px!important;height:28px!important;'
        'min-width:28px!important;flex-basis:28px!important;}'
        '.planning-kpi.compact .planning-kpi-icon svg{width:15px!important;height:15px!important;}'
        '.planning-kpi.compact .planning-kpi-value{font-size:1.35rem!important;line-height:1.05!important;}'
        '.planning-kpi.compact .planning-kpi-label{font-size:.72rem!important;line-height:1.15!important;}'
        '.planning-kpi.compact .planning-kpi-note{font-size:.65rem!important;line-height:1.15!important;}'
        '</style>', unsafe_allow_html=True)

    st.markdown('<div class="planning-section-label">Daily Planning Status</div>', unsafe_allow_html=True)
    cards = [
        ("NEW WORK REQUESTS", view_model["new_work_requests"], "Awaiting Planning review", "compact", "request"),
        ("UNDER REVIEW", view_model["under_study"], "Planning assessment in progress", "compact gold", "clock"),
        ("AWAITING STOCK CHECK", view_model["awaiting_stock_check"], "Issued to maintenance departments", "compact blue", "work"),
        ("IN PROGRESS", view_model["in_progress"], "Execution started", "compact olive", "check"),
        ("SUSPENDED ≥ 14 DAYS", view_model["long_suspended"], "Requires Planning follow-up", "compact gold", "alert"),
    ]
    render_kpi_cards(st, cards, columns=5)

    st.markdown(
        """
        <style>
        .st-key-planning_home_tab [data-testid="stSegmentedControl"] {
            gap:5px!important;
            padding:0!important;
            background:transparent!important;
            border:0!important;
            box-shadow:none!important;
        }
        .st-key-planning_home_tab [data-testid="stSegmentedControl"] button {
            flex:1 1 0!important;
            min-height:36px!important;
            border:1px solid transparent!important;
            border-bottom:1px solid #C8D8B8!important;
            border-radius:9px 9px 0 0!important;
            background:transparent!important;
            color:#53664B!important;
            font-weight:750!important;
            box-shadow:none!important;
            outline:none!important;
        }
        .st-key-planning_home_tab [data-testid="stSegmentedControl"] button[aria-pressed="true"] {
            color:#24452B!important;
            background:#EDF5DF!important;
            border-color:#C8D8B8!important;
            border-bottom:3px solid #8AB851!important;
        }
        .st-key-planning_home_tab [data-testid="stSegmentedControl"] button:focus,
        .st-key-planning_home_tab [data-testid="stSegmentedControl"] button:focus-visible {
            outline:none!important;
            box-shadow:none!important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    active_tab = st.segmented_control(
        "Document Type",
        ["Work Requests", "Work Orders", "Service Requests", "Inspection"],
        default="Work Requests",
        key="planning_home_tab",
        label_visibility="collapsed",
    ) or "Work Requests"

    if active_tab == "Work Requests":
        counts = view_model["work_request_counts"]
        active = _mini_filter_metrics(st, [
            ("new", "New", counts["new"]),
            ("under_review", "Under Review", counts["under_review"]),
            ("in_progress", "In Progress", counts["in_progress"]),
            ("awaiting_acceptance", "Awaiting Acceptance", counts["awaiting_acceptance"]),
            ("returned", "Returned", counts["returned"]),
            ("open_total", "Open Total", counts["open_total"]),
        ], "planning_wr", default_filter="open_total")
        rows = view_model.get("work_requests") or []
        predicates = {
            "new": lambda row: row.get("status_key") == "new",
            "under_review": lambda row: row.get("status_key") == "under_review",
            "in_progress": lambda row: row.get("status_key") == "in_progress",
            "awaiting_acceptance": lambda row: row.get("status_key") == "awaiting_acceptance",
            "returned": lambda row: row.get("status_key") == "returned",
            "open_total": lambda row: row.get("status_key") not in (
                "rejected", "accepted", "administratively_closed"
            ),
        }
        _render_records_table(
            st, pd, rows,
            {"reference":"Work Request", "date":"Date",
             "requester":"Requesting Department / Entity",
             "executing_department":"Executing Department",
             "equipment":"Equipment / Location", "description":"Work Description",
             "priority":"Priority", "status":"Status", "notes":"Notes"},
            "planning_tab_wr", "Search request number, department, description or status...",
            active, predicates,
        )


    elif active_tab == "Work Orders":
        counts = view_model["work_order_counts"]
        active = _mini_filter_metrics(st, [
            ("awaiting_stock_check", "Awaiting Stock Check", counts["awaiting_stock_check"]),
            ("in_progress", "In Progress", counts["in_progress"]),
            ("suspended", "Suspended", counts["suspended"]),
            ("needs_status_review", "Needs Status Review", counts["needs_status_review"]),
            ("suspended_14_days", "Suspended ≥ 14 Days", counts["suspended_14_days"]),
            ("all", "Open Total", counts["open_total"]),
        ], "planning_wo")
        departments = view_model.get("maintenance_departments") or []
        if departments:
            dept = st.segmented_control(
                "Maintenance Department", departments, default=departments[0],
                format_func=lambda code: view_model.get("department_labels", {}).get(code, code),
                key="planning_home_wo_department", label_visibility="collapsed",
            ) or departments[0]
            st.caption(f"Selected department: {view_model.get('department_labels', {}).get(dept, dept)}")
            dept_rows = [
                row for row in (view_model.get("open_work_orders") or [])
                if row.get("exec_dept") == dept
            ]
        else:
            dept_rows = view_model.get("open_work_orders") or []
        predicates = {
            "awaiting_stock_check": lambda row: row.get("status_key") == "awaiting_stock_check",
            "in_progress": lambda row: row.get("status_key") == "in_progress",
            "suspended": lambda row: row.get("status_key") == "suspended",
            "needs_status_review": lambda row: row.get("status_key") == "needs_status_review",
            "suspended_14_days": lambda row: (
                row.get("status_key") == "suspended"
                and isinstance(row.get("pending_days"), int)
                and row.get("pending_days") >= view_model.get("suspension_threshold_days", 14)
            ),
        }
        _render_records_table(
            st, pd, dept_rows,
            {"reference":"Work Order", "date":"Issue Date",
             "requester":"Requesting Department / Entity",
             "equipment":"Equipment / Location", "description":"Work Description",
             "priority":"Priority", "status":"Current Status",
             "pending_days_label":"Suspended Days", "pending_reason":"Blocker / Notes"},
            "planning_tab_wo", "Search work order, requester, equipment, description or blocker...",
            active, predicates,
        )


    elif active_tab == "Service Requests":
        counts = view_model["service_request_counts"]
        active = _mini_filter_metrics(st, [
            ("pending", "Pending", counts["pending"]),
            ("in_progress", "In Progress", counts["in_progress"]),
            ("awaiting_acceptance", "Awaiting Acceptance", counts["awaiting_acceptance"]),
            ("all", "Open Total", counts["open_total"]),
        ], "planning_sr")
        predicates = {
            "pending": lambda row: row.get("status_key") == "pending",
            "in_progress": lambda row: row.get("status_key") == "in_progress",
            "awaiting_acceptance": lambda row: row.get("status_key") == "awaiting_acceptance",
        }
        _render_records_table(
            st, pd, view_model.get("open_service_requests") or [],
            {"reference":"Service Request", "date":"Date",
             "requester":"Requesting Department", "executor":"Executing Company / Contractor",
             "service_type":"Service Type", "equipment":"Equipment / Location",
             "description":"Work Description", "priority":"Priority", "status":"Status",
             "notes":"Notes"},
            "planning_tab_sr", "Search service request, company, type, equipment or status...",
            active, predicates,
        )


    elif active_tab == "Inspection":
        counts = view_model["inspection_counts"]
        active = _mini_filter_metrics(st, [
            ("awaiting_study", "Awaiting Study", counts["awaiting_study"]),
            ("planning_preparation", "Planning / Preparation", counts["planning_preparation"]),
            ("ready_in_progress", "Ready / In Progress", counts["ready_in_progress"]),
            ("awaiting_dispatch", "Awaiting Dispatch", counts["awaiting_dispatch"]),
            ("all", "Open Total", counts["open_total"]),
        ], "planning_inspection")
        predicates = {
            "awaiting_study": lambda row: row.get("stage") == "STUDY",
            "planning_preparation": lambda row: row.get("stage") in ("ISSUE", "PREP"),
            "ready_in_progress": lambda row: row.get("stage") in ("READY", "INSP"),
            "awaiting_dispatch": lambda row: row.get("stage") == "SEND",
        }
        _render_records_table(
            st, pd, view_model.get("open_inspections") or [],
            {"reference":"Inspection", "date":"Date", "work_request":"Work Request",
             "work_order":"Work Order", "equipment":"Equipment / Location",
             "inspection_type":"Inspection Type", "description":"Description",
             "priority":"Priority", "status":"Current Stage", "notes":"Notes"},
            "planning_tab_inspection",
            "Search inspection, equipment, document, description or stage...",
            active, predicates,
        )
