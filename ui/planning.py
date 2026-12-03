"""Maintenance Planning page renderer.

This module owns presentation for the Planning home page. It receives a
presentation-ready view model and does not access the database.
"""
from ui.theme import apply_planning_theme
from ui.footer import render_dashboard_footer
from ui.kpi import render_kpi_cards


def render_planning_home(*, st, pd, view_model, render_details=None):
    """Render Planning dashboard and optional read-only document details."""
    new_count = view_model["new_work_requests"]
    study_count = view_model["under_study"]
    pending_sr_acceptance = view_model["awaiting_acceptance"]
    open_wo_count = view_model["open_work_orders"]
    queue = list(view_model["queue"])

    apply_planning_theme(st)

    st.markdown('<div class="planning-section-label">Operational Overview</div>', unsafe_allow_html=True)
    cards = [
        ("NEW WORK REQUESTS", new_count, "Awaiting initial review", "", "request"),
        ("UNDER STUDY", study_count, "Planning assessment in progress", "gold", "clock"),
        ("OPEN WORK ORDERS", open_wo_count, "Execution in progress", "blue", "work"),
        ("AWAITING ACCEPTANCE", pending_sr_acceptance, "Completed service requests", "olive", "check"),
    ]
    render_kpi_cards(st, cards, columns=4)

    # Priority order is retained for sorting; priority filtering has been removed.
    priority_order = {"Emergency": 0, "Urgent": 1, "Shutdown": 2, "Normal": 3, "—": 4}

    st.markdown(
        '<div class="planning-queue-header-frame">'
        '<div class="planning-queue-heading">▤ &nbsp; Work Queue</div>'
        '<div class="planning-queue-note">Unified live register for active Work Requests, Work Orders, and Service Requests, including completed service requests awaiting acceptance.</div>'
        '</div>',
        unsafe_allow_html=True
    )

    # Filter strip: priority remains visible in the table but is no longer a filter.
    filter_cols = st.columns([1.0, 1.0, 3.0, 1.15], gap="small")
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
        placeholder="Search reference, description, notes..."
    )
    sort_choice = filter_cols[3].selectbox(
        "Sort by", ["Date (newest first)", "Date (oldest first)",
                    "Priority (highest first)", "Type", "Reference"],
        key="planning_queue_sort"
    )

    filtered = list(queue)
    if selected_type != "All":
        filtered = [row for row in filtered if row["type"] == selected_type]
    if selected_status != "All":
        filtered = [row for row in filtered if row["status"] == selected_status]
    terms = (search_text or "").strip().lower().split()
    if terms:
        filtered = [
            row for row in filtered
            if all(term in " ".join(str(row.get(k, "")) for k in
                                    ("reference", "description", "notes", "department_company",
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
        def _short_text(value, limit):
            value = str(value or "").strip()
            return value if len(value) <= limit else value[:limit - 1].rstrip() + "…"

        table_rows = []
        for idx, row in enumerate(filtered, 1):
            full_description = str(row.get("description") or "")
            full_notes = str(row.get("notes") or "")
            table_rows.append({
                "#": idx,
                "Type": row["type"],
                "Request / Order No.": row["reference"],
                "Description": _short_text(full_description, 72),
                "Department / Company": row["department_company"],
                "Status": row["status"],
                "Priority": row["priority"],
                "Date": row["date"],
                "Notes": _short_text(full_notes, 48),
            })
        df = pd.DataFrame(table_rows)

        def _row_priority_style(row):
            priority = str(row.get("Priority", "")).strip()
            row_styles = {
                "Emergency": ("background-color:#FFE3E3;color:#542126;",
                              "background-color:#FF4C4C;color:#FFFFFF;"),
                "Urgent": ("background-color:#FFFFD6;color:#594600;",
                           "background-color:#FFFF4C;color:#493800;"),
                "Shutdown": ("background-color:#FFF0D9;color:#65401F;",
                             "background-color:#FDBA55;color:#56300B;"),
            }
            if priority not in row_styles:
                return [""] * len(row)
            row_style, priority_style = row_styles[priority]
            return [
                (priority_style if column == "Priority" else row_style)
                + ("font-weight:800;text-align:center;" if column == "Priority"
                   else "font-weight:600;")
                for column in row.index
            ]

        # Apply priority colour to the complete row. Do not inject HTML tooltips
        # into Styler: some Streamlit versions display their generated spans as cell text.
        styled_df = df.style.apply(_row_priority_style, axis=1)

        # Fit ordinary columns to their displayed content. Description and Notes
        # deliberately keep wider fixed widths for readable truncated previews.
        fixed_widths = {"Description": 280, "Notes": 230}
        column_widths = {}
        for column in df.columns:
            if column in fixed_widths:
                column_widths[column] = fixed_widths[column]
            else:
                longest = max([len(str(column))] + [len(str(v)) for v in df[column].fillna("")])
                column_widths[column] = max(72, min(230, 24 + longest * 7))

        import hashlib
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
            if selected_rows and 0 <= selected_rows[0] < len(filtered)
            else None
        )

        def render_queue_table():
            st.dataframe(
                styled_df, hide_index=True, width="stretch",
                height=440,
                column_config={
                    column: st.column_config.TextColumn(width=column_widths[column])
                    for column in df.columns if column != "#"
                } | {"#": st.column_config.NumberColumn(width=column_widths["#"])},
                on_select="rerun",
                selection_mode="single-row",
                key=table_key,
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
                    head, close = st.columns([5, 2])
                    head.markdown(f"### {selected_record.get('type', 'Record')} Details")
                    if close.button("↩ Hide Details", key="planning_work_queue_hide_button",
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
    else:
        st.info("No active work items match the selected filters.")

    render_dashboard_footer(st)
