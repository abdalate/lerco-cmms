"""Mandatory shared daily workday gate for Maintenance and Planning sessions."""


def render_daily_workday_gate(*, st, db, role, actor_name, work_date):
    """Block the four operating departments until today's shared day type is known."""
    if role not in ("M", "E", "I", "PLN"):
        return

    day = work_date.isoformat()
    current = db.get_daily_workday_type(work_date)
    labels = db.DAILY_WORKDAY_TYPE_LABELS

    def _ack_key(record):
        return (
            f"_daily_workday_ack_{day}_"
            f"{record.get('day_type')}_{record.get('updated_at') or record.get('created_at') or ''}"
        )

    if current:
        ack_key = _ack_key(current)
        if st.session_state.get(ack_key):
            return
        creator_dept = current.get("created_dept")
        creator_label = (
            "Administrator" if creator_dept == "ADMIN"
            else "System" if creator_dept == "SYSTEM"
            else db.dept_en(creator_dept) if creator_dept in ("M", "E", "I", "PLN")
            else (creator_dept or "—")
        )
        conflict_message = st.session_state.pop(f"_daily_workday_conflict_{day}", None)
        if conflict_message:
            st.error(conflict_message)
        st.warning("Today's shared workday type has already been selected. Review it before continuing.")
        st.subheader("Daily Workday Type — Confirmation Required")
        st.markdown(f"### {labels[current['day_type']]}")
        st.write(f"Date: **{day}**")
        st.write(
            f"Selected by: **{current.get('created_by') or '—'}** "
            f"({creator_label})"
        )
        st.caption("This classification applies to Mechanical, Electrical, Instrumentation and Planning.")
        if st.button("I have reviewed the shared day type — Continue", type="primary", key=f"ack_daily_workday_{day}"):
            st.session_state[ack_key] = True
            st.rerun()
        st.stop()

    st.error(
        f"Today's workday type has not been selected ({day}). "
        "You must classify the shared day before using the application."
    )
    st.subheader("Daily Workday Type — Required")
    st.caption("The first valid selection is shared by all four departments. A simultaneous conflicting selection cannot overwrite it.")
    with st.form(f"mandatory_daily_workday_{day}"):
        selected = st.radio(
            "Select today's workday type",
            options=["NORMAL", "NON_WORKING"],
            format_func=lambda value: labels[value],
            key=f"mandatory_daily_workday_choice_{day}",
        )
        confirmed = st.checkbox(
            "I confirm that this classification is correct for all four departments.",
            key=f"mandatory_daily_workday_confirm_{day}",
        )
        submit = st.form_submit_button("Save shared day type and continue", type="primary")

    if submit:
        if not confirmed:
            st.error("Confirm the classification before saving.")
        else:
            try:
                db.set_daily_workday_type(work_date, selected, actor_name or role, role)
                latest = db.get_daily_workday_type(work_date)
                if latest:
                    st.session_state[_ack_key(latest)] = True
                st.rerun()
            except ValueError as exc:
                latest = db.get_daily_workday_type(work_date)
                if latest:
                    latest_dept = latest.get("created_dept")
                    latest_label = (
                        db.dept_en(latest_dept) if latest_dept in ("M", "E", "I", "PLN")
                        else latest_dept or "—"
                    )
                    st.session_state[f"_daily_workday_conflict_{day}"] = (
                        "A conflicting selection was saved first. Your selection was not applied. "
                        f"The active shared type is **{labels[latest['day_type']]}**, "
                        f"selected by **{latest.get('created_by') or '—'}** ({latest_label}). "
                        "Review and confirm the active type to continue."
                    )
                    st.rerun()
                else:
                    st.error(str(exc))
    st.stop()
