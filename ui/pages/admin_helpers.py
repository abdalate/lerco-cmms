"""Administrator UI helpers shared by the sign-in screen and control panel."""


def create_admin_helpers(st, pd, db, ROLES, MAINT):
    def _render_department_user_admin(admin_token):
        st.subheader("Department User Accounts")
        with st.form("create_department_user_form"):
            c1, c2 = st.columns(2)
            username = c1.text_input("Username", key="new_dept_username")
            display_name = c2.text_input("Employee / User Name", key="new_dept_display")
            c3, c4, c5 = st.columns([2, 2, 3])
            password = c3.text_input("Initial Password (10+ characters)", type="password",
                                     key="new_dept_password")
            dept = c4.selectbox("Assigned Department", ROLES, format_func=db.dept_en,
                                key="new_dept_code")
            create = c5.form_submit_button("Create Account", type="primary")
        if create:
            try:
                db.create_department_user(admin_token, username, password, dept, display_name)
                st.success(f"Account created for {db.dept_en(dept)}.")
                st.rerun()
            except (ValueError, PermissionError) as exc:
                st.error(str(exc))

        users = db.list_department_users(admin_token)
        if users:
            st.markdown("**Existing Accounts**")
            st.dataframe(pd.DataFrame(users).rename(columns={
                "username": "Username", "display_name": "User", "dept": "Department",
                "active": "Active", "created_at": "Created", "updated_at": "Updated"
            }), hide_index=True, width="stretch")
            names = [u["username"] for u in users]
            selected = st.selectbox("Select Account", names, key="admin_selected_dept_user")
            current = next(u for u in users if u["username"] == selected)
            with st.form("department_user_status_form"):
                active = st.checkbox("Account enabled", value=bool(current["active"]))
                save_status = st.form_submit_button("Save Account Status")
            if save_status:
                try:
                    db.set_department_user_active(admin_token, selected, active)
                    st.success("Account status updated.")
                    st.rerun()
                except (ValueError, PermissionError) as exc:
                    st.error(str(exc))
            with st.form("department_user_password_form"):
                new_password = st.text_input("New Password (10+ characters)", type="password")
                reset = st.form_submit_button("Reset Password")
            if reset:
                try:
                    db.reset_department_user_password(admin_token, selected, new_password)
                    st.success("Password reset; existing sessions for this account were revoked.")
                    st.rerun()
                except (ValueError, PermissionError) as exc:
                    st.error(str(exc))
        else:
            st.info("No department accounts have been created yet.")



    def _render_master_data_admin(admin_token):
        st.subheader("Shared Master Data Review")
        st.caption("All departments use the same reference lists. Departments add entries during their workflow; administrators can correct or deactivate records.")
        labels = {"LOCATION": "Locations / Zones", "EQUIPMENT_NAME": "Equipment Names",
                  "TAG": "Tag Numbers", "EXECUTOR": "Companies / Contractors"}
        category = st.selectbox("Data Category", list(labels), format_func=labels.get,
                                key="admin_master_category")
        rows = db.list_master_data(category, include_inactive=True)
        if not rows:
            st.info("No records in this category yet.")
            return
        selected_id = st.selectbox("Select Record", [r["id"] for r in rows],
                                   format_func=lambda rid: next(
                                       f"{r['value']} — {'Active' if r['active'] else 'Inactive'}"
                                       for r in rows if r["id"] == rid),
                                   key=f"admin_master_record_{category}")
        current = next(r for r in rows if r["id"] == selected_id)
        with st.form(f"admin_master_edit_{selected_id}"):
            corrected = st.text_input("Corrected Value", value=current["value"])
            active = st.checkbox("Active", value=bool(current["active"]))
            save = st.form_submit_button("Save Master Data Changes", type="primary")
        st.caption(f"Created by: {current.get('created_by') or '—'} · Department: "
                   f"{current.get('created_dept') or '—'} · Date: {current.get('created_at') or '—'}")
        if save:
            try:
                db.admin_update_master_data(admin_token, selected_id, corrected)
                db.admin_set_master_data_active(admin_token, selected_id, active)
                st.success("Master data record updated.")
                st.rerun()
            except (ValueError, PermissionError) as exc:
                st.error(str(exc))


    def _render_admin_operations(admin_token):
        """Render administrator-only establishment controls and the audit log."""
        st.subheader("Approved Technician Headcount")
        st.caption("Set the approved technician establishment for each maintenance department. Daily department users cannot change this value.")
        dept = st.selectbox("Maintenance Department", MAINT, format_func=db.dept_en,
                            key="admin_approved_dept")
        current = db.get_department_approved(dept)
        with st.form("admin_approved_form"):
            approved = st.number_input("Approved Technicians", min_value=0, step=1, value=current)
            save = st.form_submit_button("Save Approved Headcount", type="primary")
        if save:
            try:
                db.set_department_approved(dept, approved, admin_token)
                st.success(f"Approved headcount for {db.dept_en(dept)} saved.")
                st.rerun()
            except (ValueError, PermissionError) as exc:
                st.error(str(exc))

        st.subheader("Department Weekly Work Calendar")
        st.caption("Configure working and weekly rest days separately for Mechanical, Electrical and Instrumentation. Each saved schedule has an effective date; earlier schedules remain available for historical reporting.")
        calendar_dept = st.selectbox(
            "Calendar Department", MAINT, format_func=db.dept_en,
            key="admin_calendar_dept")
        calendar_today = db.NOW_FN().date()
        current_schedule = db.get_department_work_schedule(calendar_dept, calendar_today)
        weekday_labels = {
            0: "Monday", 1: "Tuesday", 2: "Wednesday", 3: "Thursday",
            4: "Friday", 5: "Saturday", 6: "Sunday",
        }
        if current_schedule["effective_from"]:
            st.caption(
                f"Current schedule effective from {current_schedule['effective_from']}. "
                f"Working days: {', '.join(weekday_labels[d] for d in current_schedule['workdays'])}. "
                f"Rest days: {', '.join(weekday_labels[d] for d in current_schedule['rest_days'])}.")
            default_workdays = current_schedule["workdays"]
        else:
            st.info("No schedule has been configured for this department. Until one is saved, the system retains its existing behavior and treats all weekdays as working days.")
            default_workdays = []
        with st.form(f"admin_calendar_form_{calendar_dept}"):
            workdays = st.multiselect(
                "Working days (unselected days will be weekly rest days)",
                options=list(weekday_labels),
                default=default_workdays,
                format_func=weekday_labels.get,
                key=f"admin_calendar_workdays_{calendar_dept}")
            effective_from = st.date_input(
                "Schedule effective from", value=calendar_today, min_value=calendar_today,
                key=f"admin_calendar_effective_{calendar_dept}")
            save_calendar = st.form_submit_button("Save Department Calendar", type="primary")
        if save_calendar:
            try:
                db.set_department_work_schedule(
                    calendar_dept, workdays, effective_from, admin_token)
                st.success(f"Weekly work calendar saved for {db.dept_en(calendar_dept)}.")
                st.rerun()
            except (ValueError, PermissionError) as exc:
                st.error(str(exc))

        st.subheader("Exceptional Rest Days")
        st.caption("Record one-off holidays or department stoppages. These dates apply only to the selected department and do not alter its weekly schedule.")
        with st.form(f"admin_calendar_exception_form_{calendar_dept}"):
            exception_date = st.date_input(
                "Exceptional rest date", value=calendar_today, min_value=calendar_today,
                key=f"admin_calendar_exception_date_{calendar_dept}")
            exception_reason = st.text_input(
                "Reason / occasion", key=f"admin_calendar_exception_reason_{calendar_dept}")
            save_exception = st.form_submit_button("Save Exceptional Rest Day")
        if save_exception:
            try:
                db.set_department_calendar_exception(
                    calendar_dept, exception_date, exception_reason, admin_token)
                st.success("Exceptional rest day saved.")
                st.rerun()
            except (ValueError, PermissionError) as exc:
                st.error(str(exc))
        exceptions = db.get_department_calendar_exceptions(
            calendar_dept, from_date=calendar_today)
        if exceptions:
            st.dataframe(pd.DataFrame(exceptions).rename(columns={
                "exception_date": "Date", "reason": "Reason",
                "updated_by": "Updated By", "updated_at": "Updated At"
            }), hide_index=True, width="stretch")
        else:
            st.info("No upcoming exceptional rest days are recorded for this department.")

        st.subheader("Administrative Audit Log")
        audit = db.admin_audit_log()
        if audit:
            st.dataframe(pd.DataFrame(audit).rename(columns={
                "created_at": "Date / Time", "username": "Administrator",
                "action": "Action", "dept": "Department",
                "old_value": "Previous Value", "new_value": "New Value"
            }), hide_index=True, width="stretch", height=min(300, 42 + 35 * len(audit)))
        else:
            st.info("No administrative actions have been recorded yet.")


    def _admin_session():
        token = st.session_state.get("admin_token")
        if token and not db.admin_session_valid(token):
            st.session_state.pop("admin_token", None)
            token = None
        return token

    return {
        "render_department_user_admin": _render_department_user_admin,
        "render_master_data_admin": _render_master_data_admin,
        "render_admin_operations": _render_admin_operations,
        "admin_session": _admin_session,
    }
