"""Planning home: daily action queue, selected-record summary, and department WO counts."""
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


def render_planning_home(*, st, pd, view_model, render_details=None):
    """Render the daily Planning page around records that require Planning attention."""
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
        ("NEW WORK REQUESTS", view_model["new_work_requests"],
         "Awaiting Planning review", "compact", "request"),
        ("UNDER REVIEW", view_model["under_study"],
         "Planning assessment in progress", "compact gold", "clock"),
        ("AWAITING STOCK CHECK", view_model["awaiting_stock_check"],
         "Issued to maintenance departments", "compact blue", "work"),
        ("IN PROGRESS", view_model["in_progress"],
         "Execution started", "compact olive", "check"),
        ("SUSPENDED ≥ 14 DAYS", view_model["long_suspended"],
         "Requires Planning follow-up", "compact gold", "alert"),
    ]
    render_kpi_cards(st, cards, columns=5)

    st.markdown(
        '<div class="planning-queue-header-frame">'
        '<div class="planning-queue-heading">▤ &nbsp; Transactions Requiring Planning Action</div>'
        '<div class="planning-queue-note">Work Requests awaiting Planning review and Work Orders suspended continuously '
        'for the configured alert period. Other maintenance execution records remain in the department workspaces.</div>'
        '</div>', unsafe_allow_html=True)

    queue = list(view_model.get("queue") or [])
    if not queue:
        st.info("There are no transactions requiring Planning action today.")
    else:
        filtered = apply_table_controls(
            st, queue,
            {
                "type": "Type", "reference": "Document No.", "date": "Date",
                "requester": "Requesting Department / Entity",
                "executing_department": "Executing Department",
                "priority": "Priority", "action_required": "Action Required",
                "notes": "Notes",
            },
            key="planning_daily_actions",
            filters=[],
            sort_options=["date_desc", "date_asc", "priority", "doc_asc"],
            default_sort="date_desc",
            date_key="",
            search_placeholder="Search document number, requester, department, notes...",
        )
        if filtered:
            table_rows = [{
                "Type": row.get("type") or "—",
                "Document No.": row.get("reference") or "—",
                "Date": row.get("date") or "—",
                "Requesting Department / Entity": row.get("requester") or "—",
                "Executing Department": row.get("executing_department") or "—",
                "Priority": row.get("priority") or "—",
                "Action Required": row.get("action_required") or "—",
                "Notes": row.get("notes") or "—",
            } for row in filtered]
            dataframe = pd.DataFrame(table_rows)

            def priority_cell_style(row):
                background, foreground, border = _PRIORITY_CELL.get(
                    str(row.get("Priority", "")).strip(),
                    ("#FFFFFF", "#354A39", "#C8D8B8"))
                styles = [""] * len(row)
                if "Priority" in row.index:
                    styles[list(row.index).index("Priority")] = (
                        f"background-color:{background};color:{foreground};"
                        f"font-weight:800;text-align:center;border-left:4px solid {border};")
                return styles

            styled_df = dataframe.style.apply(priority_cell_style, axis=1)
            widths = {
                "Type": 105, "Document No.": 145, "Date": 95,
                "Requesting Department / Entity": 175, "Executing Department": 135,
                "Priority": 95, "Action Required": 160, "Notes": 190,
            }
            identity = [str(row.get("reference", "")) for row in filtered]
            signature = hashlib.md5("|".join(identity).encode("utf-8")).hexdigest()[:10]
            table_key = f"planning_daily_actions_{signature}"
            selection_state = st.session_state.get(table_key, {})
            selected_rows = []
            try:
                selected_rows = list(selection_state["selection"]["rows"])
            except (KeyError, TypeError, AttributeError):
                try:
                    selected_rows = list(selection_state.selection.rows)
                except (AttributeError, TypeError):
                    selected_rows = []
            selected = (
                filtered[selected_rows[0]]
                if selected_rows and 0 <= selected_rows[0] < len(filtered) else None
            )

            table_col, detail_col = st.columns([1, 1], gap="medium")
            with table_col:
                with st.container(border=True, height=560):
                    st.caption(f"{len(filtered)} transactions — Select a row to view its summary.")
                    st.dataframe(
                        styled_df, hide_index=True, width="stretch", height=490,
                        column_config={
                            column: st.column_config.TextColumn(width=widths[column])
                            for column in dataframe.columns
                        },
                        on_select="rerun", selection_mode="single-row", key=table_key,
                    )
            with detail_col:
                with st.container(border=True, height=560):
                    st.markdown("### Transaction Details")
                    if selected is None:
                        st.info("Select a transaction from the table. The summary is read-only; operational actions remain in their dedicated workspaces.")
                    elif render_details:
                        render_details(selected)
                    else:
                        st.caption(selected.get("reference") or "—")
                        st.write(selected.get("description") or "—")

    st.markdown('<div class="planning-section-label">Work Order Status by Maintenance Department</div>',
                unsafe_allow_html=True)
    departments = view_model.get("maintenance_departments") or []
    if departments:
        selected_dept = st.segmented_control(
            "Maintenance Department", departments,
            default=departments[0],
            format_func=lambda code: view_model.get("department_labels", {}).get(code, code),
            key="planning_home_department",
            label_visibility="collapsed",
        ) or departments[0]
        counts = view_model["department_work_orders"].get(selected_dept, {})
        metric_cols = st.columns(5, gap="small")
        for col, label, key in zip(
            metric_cols,
            ("Awaiting Stock Check", "In Progress", "Suspended", "Completed", "Open Total"),
            ("awaiting_stock_check", "in_progress", "suspended", "completed", "open_total"),
        ):
            col.metric(label, counts.get(key, 0))
        st.caption("Summary counts only. Detailed execution records and technical follow-up remain in each maintenance department workspace.")
    else:
        st.info("No maintenance departments are configured.")
