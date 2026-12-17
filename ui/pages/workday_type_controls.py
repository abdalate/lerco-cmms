"""Shared daily workday-type controls for Maintenance and Planning users."""


def render_daily_workday_type_control(*, st, db, role, actor_name, work_date, key_prefix):
    """Render the shared day-type workflow inside a compact, collapsible Home section."""
    current = db.get_daily_workday_type(work_date)
    if not current:
        st.warning(
            "Action required: Daily workday type has not been selected for today. "
            "Please select it in Daily Workday Settings before proceeding."
        )
    with st.expander("Daily Workday Settings", expanded=not bool(current)):
        _render_daily_workday_type_control_content(
            st=st, db=db, role=role, actor_name=actor_name,
            work_date=work_date, key_prefix=key_prefix,
        )


"""Shared daily workday-type controls for Maintenance and Planning users."""


def _render_daily_workday_type_control_content(*, st, db, role, actor_name, work_date, key_prefix):
    """Allow the first of M/E/I/Planning to classify a date; other departments may object."""
    if role not in ("M", "E", "I", "PLN"):
        return

    day = work_date.isoformat()
    current = db.get_daily_workday_type(work_date)
    labels = db.DAILY_WORKDAY_TYPE_LABELS

    if not current:
        st.caption(
            "The first of Mechanical, Electrical, Instrumentation or Planning to take action "
            "must classify the day for all four departments."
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
            f"ADMIN REVIEW PENDING: {len(pending)} day-type request(s) are awaiting review. "
            "The current day type remains active until Admin decides."
        )
        for request in pending:
            request_kind = (
                "Correction request" if request.get("creator_dept") == request["requested_dept"]
                else "Department objection"
            )
            st.caption(
                f"{request_kind} — {db.dept_en(request['requested_dept'])}: "
                f"{labels[request['current_type']]} → {labels[request['requested_type']]}; "
                f"{request['requested_by']}: {request['reason']}"
            )
        own_pending = next(
            (request for request in pending if request["requested_dept"] == role), None
        )
        if own_pending:
            own_kind = (
                "correction request" if own_pending.get("creator_dept") == role
                else "objection"
            )
            st.info(f"Your department's {own_kind} is already awaiting Admin review.")
            return

    is_creator = creator_dept == role
    if is_creator:
        panel_title = "Request a correction to the shared day type"
        panel_caption = (
            "Your department initially selected this classification. Use this request if "
            "you later discover that the selected day type was incorrect. Admin will review it; "
            "the current classification remains active until a decision is recorded."
        )
        reason_label = "Reason for correction request"
        confirm_label = "I confirm that this correction request represents my department's position."
        submit_label = "Send Correction Request to Admin"
        success_label = "Correction request sent to Admin. The current day type remains in force pending review."
    else:
        panel_title = "Object to the shared day type"
        panel_caption = (
            "Use this when your department disagrees with the classification selected by another "
            "department. The request alerts Admin; the current classification remains active "
            "until Admin reviews it after coordination outside the system."
        )
        reason_label = "Reason for objection"
        confirm_label = "I confirm that this objection represents my department's position."
        submit_label = "Send Objection to Admin"
        success_label = "Objection sent to Admin. The current day type remains in force pending review."

    alternative = "NON_WORKING" if current_type == "NORMAL" else "NORMAL"
    request_suffix = "correction" if is_creator else "objection"
    with st.expander(panel_title):
        st.caption(panel_caption)
        with st.form(f"{key_prefix}_day_type_{request_suffix}_form"):
            requested = st.selectbox(
                "Day type requested by your department",
                options=[alternative],
                format_func=labels.get,
                key=f"{key_prefix}_requested_day_type",
            )
            reason = st.text_area(
                reason_label,
                key=f"{key_prefix}_day_type_{request_suffix}_reason",
            )
            confirmed = st.checkbox(
                confirm_label,
                key=f"{key_prefix}_confirm_day_type_{request_suffix}",
            )
            submit = st.form_submit_button(submit_label)
        if submit:
            if not reason.strip():
                st.error("Enter the reason before submitting.")
            elif not confirmed:
                st.error("Confirm the request before submitting.")
            else:
                try:
                    db.request_daily_workday_type_change(
                        work_date, requested, reason, actor_name or role, role
                    )
                    st.success(success_label)
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
