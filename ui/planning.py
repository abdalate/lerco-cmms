"""Planning Home: current operational follow-up tables.

Analytical indicators remain on Dashboard. This page only lists records
that currently require Planning follow-up.
"""
from datetime import date
import unicodedata

import pandas as pd

from ui.theme import apply_planning_theme

_PRIORITY_CELL = {
    "Emergency": ("#FF4C4C", "#FFFFFF", "#8F1D1D"),
    "Urgent": ("#FFFF4C", "#493800", "#B89B28"),
    "Shutdown": ("#FDBA55", "#56300B", "#C8873B"),
    "Normal": ("#FFFFFF", "#354A39", "#C8D8B8"),
}


def _next_metric_filter(current, clicked_filter, default_filter):
    """Retained for compatibility with existing focused tests."""
    return default_filter if current == clicked_filter else clicked_filter


def _filter_status_rows(rows, active_filter, predicates):
    """Retained for compatibility with existing focused tests."""
    if active_filter == "all":
        return rows
    predicate = predicates.get(active_filter)
    return [row for row in rows if predicate and predicate(row)]


def _render_home_table(st, rows, columns, *, key, empty_message, auto_fit=()):
    """Render a compact table and omit it when there is no data."""
    if not rows:
        return
    display_rows = [
        {
            label: (
                row.get(field)
                if row.get(field) not in (None, "")
                else "—"
            )
            for field, label in columns.items()
        }
        for row in rows
    ]
    frame = pd.DataFrame(display_rows)

    def priority_style(value):
        bg, fg, border = _PRIORITY_CELL.get(
            str(value or "").strip(),
            ("#FFFFFF", "#354A39", "#C8D8B8"),
        )
        return (
            f"background-color:{bg};color:{fg};font-weight:800;"
            f"text-align:center;border-left:4px solid {border};"
        )

    styled = (
        frame.style.map(priority_style, subset=["Priority"])
        if "Priority" in frame.columns
        else frame.style
    )
    width_map = {
        "Description": 260,
        "Equipment / Location": 180,
        "Required Action": 190,
        "Reason": 220,
        "Notes": 220,
        "Executor": 120,
    }
    fit_columns = set(auto_fit)
    config = {}
    for column in frame.columns:
        if column in fit_columns:
            values = [str(value) for value in frame[column].dropna().tolist()]

            def visual_chars(value):
                # Count wide glyphs (including Arabic presentation widths)
                # more accurately than a simple character count.
                return sum(
                    2 if unicodedata.east_asian_width(char) in ("W", "F")
                    else 1
                    for char in value
                )

            longest = max(
                [visual_chars(str(column))] +
                [visual_chars(value) for value in values]
            )
            # Fit the selected column to its longest displayed value/header.
            # Do not cap the width: clipping defeats the requested Auto Fit.
            width = max(96, longest * 8 + 40)
        else:
            width = width_map.get(column, 115)
        config[column] = st.column_config.Column(width=width)
    st.caption(f"{len(rows)} records require follow-up.")
    st.dataframe(
        styled,
        hide_index=True,
        width="stretch",
        # Fit short queues to their content; cap the viewport at 10 rows.
        height=min(422, max(80, 38 * min(len(rows), 10) + 42)),
        column_config=config,
        key=key,
    )


def render_planning_home(*, st, pd=None, view_model, render_details=None, render_home_daily_workday_settings=None):
    """Render the agreed three-table Planning operational home."""
    apply_planning_theme(st)

    st.markdown(
        '<div class="planning-section-label">MAINTENANCE PLANNING — HOME</div>',
        unsafe_allow_html=True,
    )
    st.caption(f"Current operational status · {date.today().strftime('%d %b %Y')}")

    if render_home_daily_workday_settings:
        render_home_daily_workday_settings()

    work_requests = view_model.get("work_requests_follow_up") or []
    execution_documents = view_model.get("open_execution_documents") or []
    attention = view_model.get("needs_attention") or []

    # Keep each operational queue full-width and prioritize exceptional items.
    if attention:
        st.subheader(f"Needs Attention ({len(attention)})")
        _render_home_table(
            st,
            attention,
            {
                "reference": "Document No.",
                "reason": "Reason",
                "duration_days": "Duration (Days)",
                "priority": "Priority",
                "notes": "Notes",
            },
            key="planning_home_needs_attention",
            empty_message="No exceptional items require attention.",
            auto_fit=("Document No.", "Duration (Days)", "Priority"),
        )

    def render_work_requests():
        st.subheader(f"Work Requests Follow-up ({len(work_requests)})")
        _render_home_table(
            st,
            work_requests,
            {
                "reference": "Work Request",
                "equipment_description": "Equipment / Description",
                "status": "Current Status",
                "action_required": "Required Action",
                "priority": "Priority",
                "age_days": "Age (Days)",
                "notes": "Notes",
            },
            key="planning_home_work_requests",
            empty_message="No work requests require follow-up.",
            auto_fit=("Work Request", "Current Status", "Required Action", "Priority", "Age (Days)"),
        )

    def render_execution_documents():
        st.subheader(f"Open Execution Documents ({len(execution_documents)})")
        _render_home_table(
            st,
            execution_documents,
            {
                "reference": "Document No.",
                "work_equipment": "Equipment / Description",
                "status": "Current Status",
                "priority": "Priority",
                "age_days": "Age (Days)",
            },
            key="planning_home_execution_documents",
            empty_message="No open execution documents.",
            auto_fit=("Document No.", "Current Status", "Priority", "Age (Days)"),
        )

    # Place the two routine queues side by side on desktop. If only one queue
    # has records, let it use the full available width.
    if work_requests and execution_documents:
        left, right = st.columns(2, gap="medium")
        with left:
            render_work_requests()
        with right:
            render_execution_documents()
    elif work_requests:
        render_work_requests()
    elif execution_documents:
        render_execution_documents()
