"""Shared daily workday-type controls for Maintenance and Planning users."""


def render_daily_workday_type_control(*, st, db, role, actor_name, work_date, key_prefix):
    """Let the first of M/E/I/Planning classify the date; corrections go to Admin."""
    if role not in ("M", "E", "I", "PLN"):
        return

    day = work_date.isoformat()
    current = db.get_daily_workday_type(work_date)
    labels = db.DAILY_WORKDAY_TYPE_LABELS
    st.subheader("Daily Workday Type")

    if not current:
        st.warning(
            "No shared day type has been selected for today. "
            "The first department to select it will set the classification for "
            "Mechanical, Electrical, Instrumentation and Planning."
        )
        with st.form(f"{key_prefix}_initial_day_type_form"):
            selected = st.selectbox(
                "Select the shared day type",
                options=["", "NORMAL", "NON_WORKING"],
                format_func=lambda value: "Select day type..." if not value else labels[value],
                key=f"{key_prefix}_initial_day_type",
            )
            confirmed = st.checkbox(
                "I confirm that this classification is correct for all four departments.",
                key=f"{key_prefix}_confirm_initial_day_type",
            )
            submit = st.form_submit_button("Confirm Day Type", type="primary")
        if submit:
            if not selected:
                st.error("Select a day type before confirming.")
            elif not confirmed:
                st.error("Confirm the selected day type before saving.")
            else:
                try:
                    db.set_daily_workday_type(
                        work_date, selected, actor_name or role, role
                    )
                    st.success("The shared day type has been saved for all four departments.")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
        return

    current_type = current["day_type"]
    st.info(
        f"**{labels[current_type]}** — {day}. "
        f"Set by {current.get('created_by') or '—'} "
        f"({db.dept_en(current.get('created_dept')) if current.get('created_dept') else '—'})."
    )
    if current_type == "NON_WORKING":
        st.caption("Attendance and planned daily capacity are not required. Actual emergency work hours may still be recorded.")

    pending = [
        row for row in db.list_daily_workday_type_change_requests("PENDING")
        if row["work_date"] == day
    ]
    if pending:
        request = pending[0]
        st.warning(
            f"A correction request is awaiting Admin review: "
            f"{labels[request['current_type']]} → {labels[request['requested_type']]}. "
            f"Submitted by {request['requested_by']} ({db.dept_en(request['requested_dept'])})."
        )
        return

    with st.expander("Request a correction to the day type"):
        st.caption(
            "Departments cannot change an approved day type. Submit a request; "
            "Admin will review it and apply the correction for all four departments."
        )
        alternative = "NON_WORKING" if current_type == "NORMAL" else "NORMAL"
        with st.form(f"{key_prefix}_day_type_correction_form"):
            requested = st.selectbox(
                "Requested day type",
                options=[alternative],
                format_func=labels.get,
                key=f"{key_prefix}_requested_day_type",
            )
            reason = st.text_area(
                "Reason for correction",
                key=f"{key_prefix}_day_type_correction_reason",
            )
            confirmed = st.checkbox(
                "I confirm this correction request is necessary.",
                key=f"{key_prefix}_confirm_day_type_correction",
            )
            submit = st.form_submit_button("Send Correction Request")
        if submit:
            if not confirmed:
                st.error("Confirm the correction request before submitting.")
            else:
                try:
                    db.request_daily_workday_type_change(
                        work_date, requested, reason, actor_name or role, role
                    )
                    st.success("Correction request sent to Admin.")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
