"""Shared daily workday-type controls for Maintenance and Planning users."""


def render_daily_workday_type_control(*, st, db, role, actor_name, work_date, key_prefix):
    """Allow the first of M/E/I/Planning to classify a date; other departments may object."""
    if role not in ("M", "E", "I", "PLN"):
        return

    day = work_date.isoformat()
    current = db.get_daily_workday_type(work_date)
    labels = db.DAILY_WORKDAY_TYPE_LABELS
    st.subheader("Shared Daily Workday Type")

    if not current:
        st.warning(
            "No day type has been selected yet. The first of Mechanical, Electrical, "
            "Instrumentation or Planning to take action must classify the day for all four departments."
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
    creator_dept = current.get("created_dept")
    creator_label = (
        "Administrator" if creator_dept == "ADMIN"
        else "System" if creator_dept == "SYSTEM"
        else db.dept_en(creator_dept) if creator_dept in ("M", "E", "I", "PLN")
        else (creator_dept or "—")
    )
    st.info(
        f"**{labels[current_type]}** — {day}. "
        f"Initially selected by {current.get('created_by') or '—'} ({creator_label})."
    )
    if current_type == "NON_WORKING":
        st.caption(
            "Attendance and planned daily capacity are not required. "
            "Actual emergency work hours may still be recorded by any of the four departments."
        )

    pending = [
        row for row in db.list_daily_workday_type_change_requests("PENDING")
        if row["work_date"] == day
    ]
    if pending:
        st.warning(
            f"ADMIN REVIEW PENDING: {len(pending)} department objection(s) are awaiting review. "
            "The current day type remains active until Admin decides."
        )
        for request in pending:
            st.caption(
                f"{db.dept_en(request['requested_dept'])} — "
                f"{labels[request['current_type']]} → {labels[request['requested_type']]}; "
                f"{request['requested_by']}: {request['reason']}"
            )
        if any(request["requested_dept"] == role for request in pending):
            st.info("Your department's objection is already awaiting Admin review.")
            return

    if creator_dept == role:
        st.caption(
            "Your department selected this classification. Only another department "
            "may submit an objection; the current classification remains in force until Admin decides."
        )
        return

    with st.expander("Object to the shared day type"):
        st.caption(
            "Use this when your department disagrees with the classification selected by another "
            "department. The request alerts Admin; the current classification remains active "
            "until Admin reviews it after coordination outside the system."
        )
        alternative = "NON_WORKING" if current_type == "NORMAL" else "NORMAL"
        with st.form(f"{key_prefix}_day_type_objection_form"):
            requested = st.selectbox(
                "Day type requested by your department",
                options=[alternative],
                format_func=labels.get,
                key=f"{key_prefix}_requested_day_type",
            )
            reason = st.text_area(
                "Reason for objection",
                key=f"{key_prefix}_day_type_objection_reason",
            )
            confirmed = st.checkbox(
                "I confirm that this objection represents my department's position.",
                key=f"{key_prefix}_confirm_day_type_objection",
            )
            submit = st.form_submit_button("Send Objection to Admin")
        if submit:
            if not reason.strip():
                st.error("Enter the reason for objection.")
            elif not confirmed:
                st.error("Confirm the objection before submitting.")
            else:
                try:
                    db.request_daily_workday_type_change(
                        work_date, requested, reason, actor_name or role, role
                    )
                    st.success("Objection sent to Admin. The current day type remains in force pending review.")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
