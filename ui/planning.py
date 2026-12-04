"""Maintenance Planning page renderer with unified table controls."""
import hashlib

from ui.filters import apply_table_controls
from ui.kpi import render_kpi_cards
from ui.theme import apply_planning_theme

_PRIORITY_CELL = {
    # Subtle row tint; priority-cell colors match Work Request Review.
    "Emergency": ("#FFD6D6", "#FF4C4C", "#FFFFFF", "#8F1D1D"),
    "Urgent": ("#FFF7B8", "#FFFF4C", "#493800", "#B89B28"),
    "Shutdown": ("#FFE2B5", "#FDBA55", "#56300B", "#C8873B"),
    "Normal": ("#FFFFFF", "#FFFFFF", "#354A39", "#C8D8B8"),
}


def render_planning_home(*, st, pd, view_model, render_details=None):
    """Render Planning overview, searchable work queue and selected-record details."""
    new_count = view_model["new_work_requests"]
    study_count = view_model["under_study"]
    pending_sr_acceptance = view_model["awaiting_acceptance"]
    open_wo_count = view_model["open_work_orders"]
    queue = list(view_model["queue"])

    apply_planning_theme(st)
    st.markdown(
        '<style>.planning-kpi.compact{min-height:78px!important;height:78px!important;'
        'padding:7px 9px!important;gap:7px!important;}'
        '.planning-kpi.compact .planning-kpi-icon{width:28px!important;height:28px!important;'
        'min-width:28px!important;flex-basis:28px!important;}'
        '.planning-kpi.compact .planning-kpi-icon svg{width:15px!important;height:15px!important;}'
        '.planning-kpi.compact .planning-kpi-value{font-size:1.35rem!important;line-height:1.05!important;}'
        '.planning-kpi.compact .planning-kpi-label{font-size:.72rem!important;line-height:1.15!important;}'
        '.planning-kpi.compact .planning-kpi-note{font-size:.65rem!important;line-height:1.15!important;}'
        '.planning-kpi.compact .priority-chip{display:inline-block;padding:2px 4px;border-radius:4px;'
        'font-size:10px;font-weight:800;line-height:1.4;margin-right:2px;white-space:nowrap;}'
        '.planning-kpi.compact .planning-kpi-content{min-width:0;}'
        '</style>', unsafe_allow_html=True)
    st.markdown('<div class="planning-section-label">Operational Overview</div>', unsafe_allow_html=True)
    # Compact five-card overview: four operational KPIs plus the priority distribution.
    priority_counts = {"Emergency": 0, "Urgent": 0, "Shutdown": 0, "Normal": 0}
    for item in queue:
        priority = str(item.get("priority") or "").strip()
        if priority in priority_counts:
            priority_counts[priority] += 1
        elif priority.lower().replace(" ", "").replace("-", "") == "shutdown":
            priority_counts["Shutdown"] += 1

    priority_value = {
        "Emergency": priority_counts["Emergency"],
        "Urgent": priority_counts["Urgent"],
        "Shutdown": priority_counts["Shutdown"],
        "Normal": priority_counts["Normal"],
    }
    cards = [
        ("NEW WORK REQUESTS", new_count, "Awaiting initial review", "compact", "request"),
        ("UNDER STUDY", study_count, "Planning assessment in progress", "compact gold", "clock"),
        ("OPEN WORK ORDERS", open_wo_count, "Execution in progress", "compact blue", "work"),
        ("AWAITING ACCEPTANCE", pending_sr_acceptance, "Completed service requests", "compact olive", "check"),
        ("PRIORITY SUMMARY", priority_value, "Active Work Queue", "compact", "priority"),
    ]
    render_kpi_cards(st, cards, columns=5)

    st.markdown(
        '<div class="planning-queue-header-frame">'
        '<div class="planning-queue-heading">▤ &nbsp; Work Queue</div>'
        '<div class="planning-queue-note">Unified live register for active Work Requests, Work Orders, and Service Requests, including completed service requests awaiting acceptance.</div>'
        '</div>',
        unsafe_allow_html=True,
    )

    filtered = apply_table_controls(
        st, queue,
        {
            "type": "Type", "reference": "Request / Order No.",
            "description": "Description", "department_company": "Department / Company",
            "status": "Status", "priority": "Priority", "date": "Date", "notes": "Notes",
        },
        key="planning_queue",
        filters=[
            {"key": "type", "label": "Type", "field": "type", "inline": True, "width": 1.0},
            {"key": "status", "label": "Status", "field": "status", "inline": True, "width": 1.1},
            {"key": "priority", "label": "Priority", "field": "priority"},
            {"key": "dept", "label": "Department / Company", "field": "department_company"},
        ],
        sort_options=["date_desc", "date_asc", "priority", "type", "doc_asc"],
        default_sort="date_desc", date_key="date",
        search_placeholder="Search reference, description, notes...",
    )

    if not filtered:
        st.info("No active work items match the selected filters.")
        return

    def short_text(value, limit):
        value = str(value or "").strip()
        return value if len(value) <= limit else value[:limit - 1].rstrip() + "…"

    table_rows = [{
        "#": index, "Type": row.get("type", "—"),
        "Request / Order No.": row.get("reference", "—"),
        "Description": short_text(row.get("description"), 72),
        "Department / Company": row.get("department_company", "—"),
        "Status": row.get("status", "—"), "Priority": row.get("priority", "—"),
        "Date": row.get("date", "—"), "Notes": short_text(row.get("notes"), 48),
    } for index, row in enumerate(filtered, 1)]
    dataframe = pd.DataFrame(table_rows)

    # Apply a subtle priority tint across each Work Queue row only.
    def priority_row_style(row):
        row_background, cell_background, cell_foreground, border = _PRIORITY_CELL.get(
            str(row.get("Priority", "")).strip(),
            ("#FFFFFF", "#FFFFFF", "#354A39", "#C8D8B8")
        )
        styles = [f"background-color:{row_background};color:#26352A;"] * len(row)
        if "Priority" in row.index:
            styles[list(row.index).index("Priority")] = (
                f"background-color:{cell_background};color:{cell_foreground};"
                f"border-left:4px solid {border};font-weight:800;text-align:center;"
            )
        return styles

    styled_df = dataframe.style.apply(priority_row_style, axis=1)
    fixed_widths = {"Description": 280, "Notes": 230}
    column_widths = {}
    for column in dataframe.columns:
        if column in fixed_widths:
            column_widths[column] = fixed_widths[column]
        else:
            longest = max([len(str(column))] + [len(str(value)) for value in dataframe[column].fillna("")])
            column_widths[column] = max(72, min(230, 24 + longest * 7))

    identity = [str(row.get("reference", "")) for row in filtered]
    signature = hashlib.md5("|".join(identity).encode("utf-8")).hexdigest()[:10]
    table_key = f"planning_work_queue_table_{signature}"
    hide_key = "planning_work_queue_hide_details"
    if st.session_state.pop(hide_key, False):
        st.session_state.pop(table_key, None)

    selection_state = st.session_state.get(table_key, {})
    selected_rows = []
    try:
        selected_rows = list(selection_state["selection"]["rows"])
    except (KeyError, TypeError, AttributeError):
        try:
            selected_rows = list(selection_state.selection.rows)
        except (AttributeError, TypeError):
            selected_rows = []
    selected_record = (
        filtered[selected_rows[0]]
        if selected_rows and 0 <= selected_rows[0] < len(filtered) else None
    )

    def render_queue_table():
        st.dataframe(
            styled_df, hide_index=True, width="stretch", height=440,
            column_config={
                column: st.column_config.TextColumn(width=column_widths[column])
                for column in dataframe.columns if column != "#"
            } | {"#": st.column_config.NumberColumn(width=column_widths["#"])},
            on_select="rerun", selection_mode="single-row", key=table_key,
        )

    if selected_record is None:
        with st.container(border=True, height=560):
            st.caption(f"Showing {len(filtered)} of {len(queue)} active records. Select a row to view its details.")
            render_queue_table()
    else:
        table_col, detail_col = st.columns([1, 1], gap="medium")
        with table_col:
            with st.container(border=True, height=560):
                st.caption(f"{len(filtered)} records — Select another row to change the details.")
                render_queue_table()
        with detail_col:
            with st.container(border=True, height=560):
                header_col, close_col = st.columns([5, 2])
                header_col.markdown(f"### {selected_record.get('type', 'Record')} Details")
                if close_col.button("↩ Hide Details", key="planning_work_queue_hide_button",
                                    use_container_width=True):
                    st.session_state[hide_key] = True
                    st.rerun()
                st.caption(selected_record.get("reference", "—"))
                if render_details:
                    render_details(selected_record)
                else:
                    st.markdown("**Description**")
                    st.write(selected_record.get("description") or "—")
                    st.markdown("**Notes**")
                    st.write(selected_record.get("notes") or "—")
