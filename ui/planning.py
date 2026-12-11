"""Planning home: four transaction tabs with compact type-specific indicators."""
import hashlib

from ui.filters import apply_table_controls
from ui.kpi import render_kpi_cards
from ui.theme import apply_planning_theme

_PRIORITY_CELL = {
    "Emergency": ("#FF4C4C", "#FFFFFF", "#8F1D1D"),
    "Urgent": ("#FFFF4C", "#493800", "#B89B28"),
    "Shutdown": ("#FDBA55", "#56300B", "#C8873B"),
    "Normal": ("#FFFFFF", "#354A39", "#C8D8B8"),
}


def _render_records_table(st, pd, rows, columns, labels, key, search, details=None):
    if not rows:
        st.info("No open records in this category.")
        return
    filtered = apply_table_controls(
        st, rows, columns, key=key, filters=[],
        sort_options=["date_desc", "date_asc", "priority", "doc_asc"],
        default_sort="date_desc", date_key="", search_placeholder=search,
    )
    if not filtered:
        st.info("No records match the current search.")
        return
    display_rows = [{label: row.get(field) or "—" for field, label in labels.items()}
                    for row in filtered]
    frame = pd.DataFrame(display_rows)

    def priority_style(row):
        bg, fg, border = _PRIORITY_CELL.get(
            str(row.get("Priority", "")).strip(),
            ("#FFFFFF", "#354A39", "#C8D8B8"))
        styles = [""] * len(row)
        if "Priority" in row.index:
            styles[list(row.index).index("Priority")] = (
                f"background-color:{bg};color:{fg};font-weight:800;"
                f"text-align:center;border-left:4px solid {border};")
        return styles

    styled = frame.style.apply(priority_style, axis=1)
    widths = {column: 130 for column in frame.columns}
    identity = [str(row.get("reference", "")) for row in filtered]
    signature = hashlib.md5("|".join(identity).encode("utf-8")).hexdigest()[:10]
    table_key = f"{key}_{signature}"
    state = st.session_state.get(table_key, {})
    selected_rows = []
    try:
        selected_rows = list(state["selection"]["rows"])
    except (KeyError, TypeError, AttributeError):
        try:
            selected_rows = list(state.selection.rows)
        except (AttributeError, TypeError):
            pass
    selected = filtered[selected_rows[0]] if selected_rows and 0 <= selected_rows[0] < len(filtered) else None

    if selected is not None and st.button("Clear selection", key=f"{key}_clear"):
        st.session_state[table_key] = {"selection": {"rows": []}}
        st.rerun()

    if selected is None:
        st.caption(f"{len(filtered)} open records. Select a row for additional details.")
        st.dataframe(
            styled, hide_index=True, width="stretch", height=390,
            column_config={c: st.column_config.TextColumn(width=widths[c]) for c in frame.columns},
            on_select="rerun", selection_mode="single-row", key=table_key,
        )
    else:
        left, right = st.columns([1, 1], gap="medium")
        with left:
            st.dataframe(
                styled, hide_index=True, width="stretch", height=430,
                column_config={c: st.column_config.TextColumn(width=widths[c]) for c in frame.columns},
                on_select="rerun", selection_mode="single-row", key=table_key,
            )
        with right:
            with st.container(border=True, height=430):
                st.markdown("### Additional Details")
                if details:
                    details(selected)
                else:
                    for label, value in (
                        ("Description", selected.get("description")),
                        ("Equipment / Location", selected.get("equipment")),
                        ("Notes", selected.get("notes")),
                    ):
                        st.caption(label)
                        st.write(value or "—")


def _mini_metrics(st, items):
    cols = st.columns(len(items), gap="small")
    for col, label, value in zip(cols, [x[0] for x in items], [x[1] for x in items]):
        with col:
            st.metric(label, value)


def render_planning_home(*, st, pd, view_model, render_details=None):
    """Render Planning's daily indicators and four open-transaction work tabs."""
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

    tabs = st.tabs(["Work Requests", "Work Orders", "Service Requests", "Inspection"])

    with tabs[0]:
        counts = view_model["work_request_counts"]
        _mini_metrics(st, [("New", counts["new"]), ("Under Review", counts["under_review"]), ("Open Total", counts["open_total"])])
        rows = view_model.get("work_requests") or []
        _render_records_table(
            st, pd, rows,
            {"reference":"Work Request", "date":"Date", "requester":"Requesting Department / Entity",
             "executing_department":"Executing Department", "priority":"Priority", "status":"Status"},
            {"reference":"Work Request", "date":"Date", "requester":"Requesting Department / Entity",
             "executing_department":"Executing Department", "priority":"Priority", "status":"Status"},
            "planning_tab_wr", "Search request number, department, status...",
            details=render_details,
        )

    with tabs[1]:
        counts = view_model["work_order_counts"]
        _mini_metrics(st, [("Awaiting Stock Check", counts["awaiting_stock_check"]),
                           ("In Progress", counts["in_progress"]), ("Suspended", counts["suspended"]),
                           ("Open Total", counts["open_total"])])
        departments = view_model.get("maintenance_departments") or []
        if departments:
            dept = st.segmented_control(
                "Maintenance Department", departments, default=departments[0],
                format_func=lambda code: view_model.get("department_labels", {}).get(code, code),
                key="planning_home_wo_department", label_visibility="collapsed",
            ) or departments[0]
            st.caption(f"Selected department: {view_model.get('department_labels', {}).get(dept, dept)}")
            dept_rows = [r for r in (view_model.get("open_work_orders") or [])
                         if r.get("executing_dept") == dept]
        else:
            dept_rows = view_model.get("open_work_orders") or []
        _render_records_table(
            st, pd, dept_rows,
            {"reference":"Work Order", "date":"Issue Date", "requester":"Requesting Department / Entity",
             "priority":"Priority", "status":"Current Status", "pending_days_label":"Suspended Days",
             "pending_reason":"Blocker / Notes"},
            {"reference":"Work Order", "date":"Issue Date", "requester":"Requesting Department / Entity",
             "priority":"Priority", "status":"Current Status", "pending_days_label":"Suspended Days",
             "pending_reason":"Blocker / Notes"},
            "planning_tab_wo", "Search work order, department, status or blocker...",
            details=render_details,
        )

    with tabs[2]:
        counts = view_model["service_request_counts"]
        _mini_metrics(st, [("Pending", counts["pending"]), ("In Progress", counts["in_progress"]),
                           ("Awaiting Acceptance", counts["awaiting_acceptance"]), ("Open Total", counts["open_total"])])
        _render_records_table(
            st, pd, view_model.get("open_service_requests") or [],
            {"reference":"Service Request", "date":"Date", "requester":"Requesting Department",
             "executor":"Executing Company / Contractor", "service_type":"Service Type",
             "priority":"Priority", "status":"Status"},
            {"reference":"Service Request", "date":"Date", "requester":"Requesting Department",
             "executor":"Executing Company / Contractor", "service_type":"Service Type",
             "priority":"Priority", "status":"Status"},
            "planning_tab_sr", "Search service request, company, type or status...",
        )

    with tabs[3]:
        counts = view_model["inspection_counts"]
        _mini_metrics(st, [("Awaiting Study", counts["awaiting_study"]),
                           ("Planning / Preparation", counts["planning_preparation"]),
                           ("Ready / In Progress", counts["ready_in_progress"]),
                           ("Awaiting Dispatch", counts["awaiting_dispatch"]),
                           ("Open Total", counts["open_total"])])
        _render_records_table(
            st, pd, view_model.get("open_inspections") or [],
            {"reference":"Inspection", "date":"Date", "work_request":"Work Request",
             "work_order":"Work Order", "equipment":"Equipment / Location",
             "inspection_type":"Inspection Type", "priority":"Priority", "status":"Current Stage"},
            {"reference":"Inspection", "date":"Date", "work_request":"Work Request",
             "work_order":"Work Order", "equipment":"Equipment / Location",
             "inspection_type":"Inspection Type", "priority":"Priority", "status":"Current Stage"},
            "planning_tab_inspection", "Search inspection, equipment, document or stage...",
        )
