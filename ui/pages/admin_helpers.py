"""Administrator UI helpers shared by the sign-in screen and control panel."""

from datetime import date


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
        st.subheader("Approved Maintenance Headcount")
        st.caption("Set the approved total for technicians and supervisors in each maintenance department. Daily department users cannot change this value.")
        dept = st.selectbox("Maintenance Department", MAINT, format_func=db.dept_en,
                            key="admin_approved_dept")
        current = db.get_department_approved(dept)
        with st.form("admin_approved_form"):
            approved = st.number_input("Approved Total (Technicians + Supervisors)", min_value=0, step=1, value=current)
            save = st.form_submit_button("Save Approved Headcount", type="primary")
        if save:
            try:
                db.set_department_approved(dept, approved, admin_token)
                st.success(f"Approved headcount for {db.dept_en(dept)} saved.")
                st.rerun()
            except (ValueError, PermissionError) as exc:
                st.error(str(exc))

        st.subheader("Plant-wide Labor Settings")
        st.caption(
            "These values apply uniformly to all maintenance departments. "
            "Supervisor standard hours follow the same shift length as technicians."
        )
        with st.form("admin_labor_settings_form"):
            labor_col1, labor_col2, labor_col3 = st.columns(3)
            shift_hours = labor_col1.number_input(
                "Standard shift hours per person", min_value=0.25, max_value=24.0,
                step=0.25, value=float(db.get_setting("shift_hours")),
            )
            util_target = labor_col2.number_input(
                "Maintenance utilization target (%)", min_value=1.0, max_value=100.0,
                step=1.0, value=float(db.get_setting("util_target")),
            )
            supervisor_admin_min = labor_col3.number_input(
                "Minimum supervisor administrative hours/day", min_value=0.25,
                max_value=24.0, step=0.25,
                value=float(db.get_setting("supervisor_admin_min_hours")),
            )
            save_labor_settings = st.form_submit_button(
                "Save Labor Settings", type="primary"
            )
        if save_labor_settings:
            try:
                db.admin_set_labor_settings(
                    admin_token, shift_hours=shift_hours, util_target=util_target,
                    supervisor_admin_min_hours=supervisor_admin_min,
                )
                st.success("Plant-wide labor settings saved.")
                st.rerun()
            except (ValueError, PermissionError) as exc:
                st.error(str(exc))

        st.subheader("Long Work Order Suspension")
        st.caption("A Work Order is classified as Long Suspended only when execution has started and the current suspension exceeds this threshold.")
        current_suspension_days = float(db.get_setting("suspension_alert_days"))
        with st.form("admin_long_suspension_form"):
            suspension_days = st.number_input(
                "Long Suspended threshold (days)", min_value=1.0, max_value=3650.0,
                step=1.0, value=current_suspension_days,
            )
            save_suspension_days = st.form_submit_button(
                "Save Long Suspension Threshold", type="primary"
            )
        if save_suspension_days:
            try:
                db.admin_set_suspension_alert_days(admin_token, suspension_days)
                st.success("Long suspension threshold saved.")
                st.rerun()
            except (ValueError, PermissionError) as exc:
                st.error(str(exc))

        st.subheader("Work Request Attention SLA")
        st.caption(
            "Default response and processing limits by priority. "
            "Both response and processing are measured in working hours."
        )
        sla_values = db.get_attention_sla_settings()
        with st.form("admin_work_request_sla_form"):
            edited_sla = {}
            for priority in ("Emergency", "Urgent", "Shutdown", "Normal"):
                st.markdown(f"**{priority}**")
                response_col, processing_col = st.columns(2)
                edited_sla[priority] = {
                    "response_hours": response_col.number_input(
                        "Response (hours)",
                        min_value=0.25, max_value=8760.0, step=0.25,
                        value=float(sla_values[priority]["response_hours"]),
                        key=f"admin_sla_response_{priority.lower()}",
                    ),
                    "processing_hours": processing_col.number_input(
                        "Processing (working hours)",
                        min_value=0.25, max_value=365.0, step=0.25,
                        value=float(sla_values[priority]["processing_hours"]),
                        key=f"admin_sla_processing_{priority.lower()}",
                    ),
                }
            save_sla = st.form_submit_button("Save Work Request SLA Settings", type="primary")
        if save_sla:
            try:
                db.admin_set_attention_sla_settings(admin_token, edited_sla)
                st.success("Work Request SLA settings saved.")
                st.rerun()
            except (ValueError, PermissionError) as exc:
                st.error(str(exc))

        st.subheader("Department Work Calendars")
        st.caption(
            "Configure each maintenance department's weekly working days. "
            "The schedule is effective from the selected date; earlier versions remain in history. "
            "A shared NON_WORKING date always overrides the department schedule."
        )
        calendar_dept = st.selectbox(
            "Calendar Department", MAINT, format_func=db.dept_en,
            key="admin_department_calendar_dept",
        )
        calendar_rows = db.list_department_work_calendar(calendar_dept)
        calendar_effective = date.today()
        if calendar_rows:
            calendar_effective = date.fromisoformat(calendar_rows[0]["effective_from"])
            latest_version = {
                int(row["weekday"]): bool(row["is_workday"])
                for row in calendar_rows
                if row["effective_from"] == calendar_effective.isoformat()
            }
        else:
            latest_version = {}
            st.info(
                "No weekly calendar has been saved for this department. "
                "The existing shared day classification remains in use until a schedule is saved."
            )
        weekday_labels = {
            0: "Monday", 1: "Tuesday", 2: "Wednesday", 3: "Thursday",
            4: "Friday", 5: "Saturday", 6: "Sunday",
        }
        with st.form("admin_department_work_calendar_form"):
            effective_from = st.date_input(
                "Calendar effective from", value=date.today(),
                key="admin_department_calendar_effective_from",
            )
            weekday_values = {}
            weekday_columns = st.columns(4)
            weekend_columns = st.columns(3)
            for weekday in range(7):
                column = weekday_columns[weekday] if weekday < 4 else weekend_columns[weekday - 4]
                weekday_values[weekday] = column.checkbox(
                    f"{weekday_labels[weekday]} is a working day",
                    value=latest_version.get(weekday, False),
                    key=f"admin_department_calendar_weekday_{calendar_dept}_{weekday}",
                )
            save_calendar = st.form_submit_button(
                "Save Department Work Calendar", type="primary"
            )
        if save_calendar:
            try:
                db.admin_set_department_work_calendar(
                    admin_token, calendar_dept, weekday_values, effective_from
                )
                st.success(f"Weekly calendar saved for {db.dept_en(calendar_dept)}.")
                st.rerun()
            except (ValueError, PermissionError) as exc:
                st.error(str(exc))

        if calendar_rows:
            st.caption("Saved calendar versions")
            st.dataframe(pd.DataFrame([{
                "Effective From": row["effective_from"],
                "Weekday": weekday_labels[int(row["weekday"])],
                "Working Day": "Yes" if row["is_workday"] else "No",
                "Updated By": row["updated_by"],
                "Updated At": row["updated_at"],
            } for row in calendar_rows]), hide_index=True, width="stretch")

        st.subheader("Department Calendar Exceptions")
        st.caption(
            "Use an exception when this department will not work on a date that is normally scheduled."
        )
        with st.form("admin_department_calendar_exception_form"):
            exception_date = st.date_input(
                "Exception date", value=date.today(),
                key="admin_department_calendar_exception_date",
            )
            exception_reason = st.text_input(
                "Reason", key="admin_department_calendar_exception_reason"
            )
            save_exception = st.form_submit_button("Save Department Exception")
        if save_exception:
            try:
                db.admin_set_department_calendar_exception(
                    admin_token, calendar_dept, exception_date, exception_reason
                )
                st.success("Department calendar exception saved.")
                st.rerun()
            except (ValueError, PermissionError) as exc:
                st.error(str(exc))

        exceptions = db.list_department_calendar_exceptions(calendar_dept)
        if exceptions:
            st.dataframe(pd.DataFrame([{
                "Date": row["exception_date"], "Reason": row["reason"],
                "Updated By": row["updated_by"], "Updated At": row["updated_at"],
            } for row in exceptions]), hide_index=True, width="stretch")
            exception_to_remove = st.selectbox(
                "Select exception to remove",
                [row["exception_date"] for row in exceptions],
                key="admin_department_calendar_exception_remove_date",
            )
            if st.button("Remove Selected Department Exception"):
                try:
                    db.admin_delete_department_calendar_exception(
                        admin_token, calendar_dept, exception_to_remove
                    )
                    st.success("Department calendar exception removed.")
                    st.rerun()
                except (ValueError, PermissionError) as exc:
                    st.error(str(exc))

        auto_rest_days = db.list_auto_classified_non_working_days()
        if auto_rest_days:
            st.warning(
                f"REVIEW NOTICE — {len(auto_rest_days)} recent date(s) were automatically "
                "classified as non-working because no activity was recorded by the four departments. "
                "Check these dates if a department may have forgotten to enter its daily records."
            )
            st.dataframe(pd.DataFrame([{
                "Date": row["work_date"],
                "Automatic Classification": "Non-working day",
                "Processed": row["created_at"],
            } for row in auto_rest_days]), hide_index=True, width="stretch")

        unclassified_activity = db.list_unclassified_active_workdays()
        if unclassified_activity:
            st.error(
                f"ADMIN ALERT — {len(unclassified_activity)} date(s) have recorded "
                "activity but no shared day type. Review and classify these dates below."
            )
            st.dataframe(pd.DataFrame([{
                "Date": row["activity_date"],
                "Recorded Activity Rows": row["activity_records"],
            } for row in unclassified_activity]), hide_index=True, width="stretch")

        st.subheader("Admin Direct Workday Classification / Correction")
        correction_date = st.date_input(
            "Date to classify or correct",
            value=date.today(),
            key="admin_direct_day_type_date",
        )
        existing_type = db.get_daily_workday_type(correction_date)
        correction_revision = (
            (existing_type.get("updated_at") or "saved") if existing_type else "new"
        )
        correction_widget_key = (
            f"admin_direct_day_type_{correction_date.isoformat()}_{correction_revision}"
        )
        if existing_type:
            st.caption(
                f"Current classification: "
                f"{db.DAILY_WORKDAY_TYPE_LABELS[existing_type['day_type']]}"
            )
            day_type_options = ["NORMAL", "NON_WORKING"]
            default_index = 0 if existing_type["day_type"] == "NORMAL" else 1
            day_type_label = db.DAILY_WORKDAY_TYPE_LABELS.get
        else:
            st.caption(
                "No classification is recorded for this date. Admin can set one here "
                "after reviewing the department activity."
            )
            day_type_options = ["", "NORMAL", "NON_WORKING"]
            default_index = 0
            day_type_label = lambda value: (
                "Select day type..." if not value else db.DAILY_WORKDAY_TYPE_LABELS[value]
            )
        with st.form("admin_direct_day_type_form"):
            corrected_type = st.selectbox(
                "Day type",
                options=day_type_options,
                index=default_index,
                format_func=day_type_label,
                key=f"{correction_widget_key}_type",
            )
            correction_reason = st.text_area(
                "Administrator reason (required)",
                key=f"{correction_widget_key}_reason",
            )
            direct_save = st.form_submit_button(
                "Save Admin Classification / Correction", type="primary"
            )
        if direct_save:
            if not corrected_type:
                st.error("Select a day type before saving.")
            else:
                try:
                    result = db.admin_set_daily_workday_type(
                        correction_date, corrected_type, admin_token, correction_reason
                    )
                    st.success(
                        f"Day type saved for {result['work_date']}: "
                        f"{db.DAILY_WORKDAY_TYPE_LABELS[result['new_type']]}. "
                        "The change was added to the audit history."
                    )
                    st.rerun()
                except (ValueError, PermissionError) as exc:
                    st.error(str(exc))

        st.subheader("Shared Daily Workday Type — Requests and Objections")
        st.caption(
            "The department that initially selected the shared day type may submit a correction "
            "request if it discovers an error. Other departments may submit objections. "
            "The current type remains active until Admin records a decision and its reason here."
        )
        pending = db.list_daily_workday_type_change_requests("PENDING")
        if pending:
            st.error(
                f"ADMIN ALERT — {len(pending)} day-type correction request(s) require review. "
                "The current day classification remains in force until an administrator decides."
            )
            st.dataframe(pd.DataFrame([{
                "Request": r["id"], "Date": r["work_date"],
                "Request Type": (
                    "Correction request" if r.get("creator_dept") == r["requested_dept"]
                    else "Department objection"
                ),
                "Current Type": db.DAILY_WORKDAY_TYPE_LABELS[r["current_type"]],
                "Requested Type": db.DAILY_WORKDAY_TYPE_LABELS[r["requested_type"]],
                "Reason": r["reason"], "Requested By": r["requested_by"],
                "Submitting Department": db.dept_en(r["requested_dept"]),
                "Submitted": r["created_at"],
            } for r in pending]), hide_index=True, width="stretch")
            request_ids = [r["id"] for r in pending]
            selected_request = st.selectbox(
                "Select correction request", request_ids,
                format_func=lambda rid: next(
                    f"#{r['id']} — {r['work_date']} — "
                    f"{db.DAILY_WORKDAY_TYPE_LABELS[r['current_type']]} → "
                    f"{db.DAILY_WORKDAY_TYPE_LABELS[r['requested_type']]}"
                    for r in pending if r["id"] == rid
                ),
                key="admin_day_type_request_id",
            )
            chosen = next(r for r in pending if r["id"] == selected_request)
            chosen_kind = (
                "Department correction request"
                if chosen.get("creator_dept") == chosen["requested_dept"]
                else "Department objection"
            )
            st.caption(f"{chosen_kind}: {chosen['reason']}")
            st.warning(
                "After coordinating with the departments outside the system, record the decision "
                "below. Approving changes the shared classification for all four departments; "
                "rejecting keeps the current classification."
            )
            review_note = st.text_area(
                "Admin decision and reason (required)",
                key=f"admin_day_type_review_note_{selected_request}",
            )
            c1, c2 = st.columns(2)
            if c1.button("Approve Correction", type="primary", key="admin_approve_day_type"):
                try:
                    db.review_daily_workday_type_change(
                        selected_request, admin_token, True, review_note
                    )
                    st.success("Day type corrected for all four departments.")
                    st.rerun()
                except (ValueError, PermissionError) as exc:
                    st.error(str(exc))
            if c2.button("Reject Correction", key="admin_reject_day_type"):
                try:
                    db.review_daily_workday_type_change(
                        selected_request, admin_token, False, review_note
                    )
                    st.success("Correction request rejected.")
                    st.rerun()
                except (ValueError, PermissionError) as exc:
                    st.error(str(exc))
        else:
            st.info("No pending day-type correction requests.")

        request_history = db.list_daily_workday_type_change_requests(None)
        if request_history:
            st.subheader("Day-Type Request History")
            st.dataframe(pd.DataFrame([{
                "Request": r["id"], "Date": r["work_date"],
                "Current Type at Request": db.DAILY_WORKDAY_TYPE_LABELS[r["current_type"]],
                "Requested Type": db.DAILY_WORKDAY_TYPE_LABELS[r["requested_type"]],
                "Reason": r["reason"], "Requested By": r["requested_by"],
                "Request Type": (
                    "Correction request" if r.get("creator_dept") == r["requested_dept"]
                    else "Department objection"
                ),
                "Submitting Department": db.dept_en(r["requested_dept"]),
                "Status": r["status"], "Reviewed By": r["reviewed_by"] or "—",
                "Review Note": r["review_note"] or "—",
                "Submitted": r["created_at"], "Reviewed": r["reviewed_at"] or "—",
            } for r in request_history]), hide_index=True, width="stretch")

        history = db.query(
            "SELECT work_date,old_type,new_type,action,actor,actor_dept,reason,created_at "
            "FROM daily_workday_type_history ORDER BY id DESC LIMIT 100"
        )
        if history:
            st.subheader("Daily Workday Type History")
            st.dataframe(pd.DataFrame([{
                "Date": r["work_date"],
                "Previous Type": db.DAILY_WORKDAY_TYPE_LABELS.get(r["old_type"], "—"),
                "New Type": db.DAILY_WORKDAY_TYPE_LABELS[r["new_type"]],
                "Action": r["action"], "User": r["actor"],
                "Department": "Admin" if r["actor_dept"] == "ADMIN" else db.dept_en(r["actor_dept"]),
                "Reason": r["reason"] or "—", "Recorded": r["created_at"],
            } for r in history]), hide_index=True, width="stretch")

        st.subheader("Historical Manpower Correction")
        st.caption(
            "Only the system administrator can correct a previous day's manpower record. "
            "A reason is mandatory; the original and corrected values are retained. Rent is "
            "separate from Approved and is counted only by the receiving department."
        )
        mp_c1, mp_c2 = st.columns(2)
        mp_correction_dept = mp_c1.selectbox(
            "Department", MAINT, format_func=db.dept_en,
            key="admin_mp_correction_dept",
        )
        mp_correction_date = mp_c2.date_input(
            "Correction date", value=date.today(), key="admin_mp_correction_date",
        )
        current_mp = db.get_manpower(mp_correction_date, mp_correction_dept)
        st.caption(f"Approved total: {current_mp.get('approved', 0)} (administrator-controlled)")
        mp_fields = [field for field in db.MANPOWER_FIELDS if field != "approved"]
        mp_field_labels = {
            "supervisors": "Available Supervisors", "technicians": "Available Technicians",
            "rent": "Rent Technicians (Received)", "leave_n": "Leave", "absent": "Absent",
            "sick": "Sick", "in_train": "Internal Training", "ex_train": "External Training",
            "shift_rest": "Shift Rest", "other": "Other", "contract": "Contractors",
        }
        with st.form(f"admin_historical_manpower_correction_form_{mp_correction_dept}_{mp_correction_date}"):
            mp_cols = st.columns(4)
            corrected_mp = {
                field: mp_cols[i % 4].number_input(
                    mp_field_labels.get(field, field.replace("_", " ").title()),
                    min_value=0, step=1, value=int(current_mp.get(field, 0) or 0),
                    key=f"admin_mp_correct_{mp_correction_dept}_{mp_correction_date}_{field}",
                )
                for i, field in enumerate(mp_fields)
            }
            mp_reason = st.text_area("Correction reason (required)", key="admin_mp_correction_reason")
            save_mp_correction = st.form_submit_button(
                "Save Manpower Correction", type="primary"
            )
        if save_mp_correction:
            try:
                db.admin_correct_daily_manpower(
                    admin_token, mp_correction_date, mp_correction_dept,
                    mp_reason, **corrected_mp,
                )
                st.success("Historical manpower correction saved and audited.")
                st.rerun()
            except (ValueError, PermissionError) as exc:
                st.error(str(exc))

        st.subheader("Historical Work-Hours Correction")
        labor_c1, labor_c2 = st.columns(2)
        labor_correction_dept = labor_c1.selectbox(
            "Executing Department", MAINT, format_func=db.dept_en,
            key="admin_labor_correction_dept",
        )
        labor_correction_date = labor_c2.date_input(
            "Work date", value=date.today(), key="admin_labor_correction_date",
        )
        correction_jobs = db.list_daily_labor_correction_jobs(
            labor_correction_date, labor_correction_dept, admin_token
        )
        if correction_jobs:
            selected_job = st.selectbox(
                "Work Order / Job Card", [row["doc_no"] for row in correction_jobs],
                format_func=lambda code: next(
                    f"{row['doc_no']} — {row['doc_type']} — {row['description']}"
                    for row in correction_jobs if row["doc_no"] == code
                ),
                key=f"admin_labor_correction_job_{labor_correction_dept}_{labor_correction_date}",
            )
            current_labor = db.get_daily_labor_entry(selected_job, labor_correction_date, admin_token)
            with st.form(f"admin_historical_labor_correction_form_{labor_correction_dept}_{labor_correction_date}_{selected_job}"):
                lc1, lc2, lc3, lc4, lc5 = st.columns(5)
                corrected_labor = {
                    "workers": lc1.number_input("Workers", min_value=0, step=1,
                                                 value=int(current_labor["workers"] or 0),
                                                 key=f"admin_labor_workers_{labor_correction_dept}_{labor_correction_date}_{selected_job}"),
                    "spv_hours": lc2.number_input("SPV hours", min_value=0.0, step=0.5,
                                                   value=float(current_labor["spv_hours"] or 0),
                                                   key=f"admin_labor_spv_{labor_correction_dept}_{labor_correction_date}_{selected_job}"),
                    "tech_hours": lc3.number_input("TECH hours", min_value=0.0, step=0.5,
                                                    value=float(current_labor["tech_hours"] or 0),
                                                    key=f"admin_labor_tech_{labor_correction_dept}_{labor_correction_date}_{selected_job}"),
                    "ot_hours": lc4.number_input("Overtime hours", min_value=0.0, step=0.5,
                                                  value=float(current_labor["ot_hours"] or 0),
                                                  key=f"admin_labor_ot_{labor_correction_dept}_{labor_correction_date}_{selected_job}"),
                    "cont_hours": lc5.number_input("Contractor hours", min_value=0.0, step=0.5,
                                                    value=float(current_labor["cont_hours"] or 0),
                                                    key=f"admin_labor_cont_{labor_correction_dept}_{labor_correction_date}_{selected_job}"),
                }
                labor_reason = st.text_area(
                    "Correction reason (required)", key="admin_labor_correction_reason"
                )
                save_labor_correction = st.form_submit_button(
                    "Save Work-Hours Correction", type="primary"
                )
            if save_labor_correction:
                try:
                    db.admin_correct_daily_labor(
                        admin_token, selected_job, labor_correction_date,
                        labor_reason, **corrected_labor,
                    )
                    st.success("Historical work-hours correction saved and audited.")
                    st.rerun()
                except (ValueError, PermissionError) as exc:
                    st.error(str(exc))
        else:
            st.info("No Work Orders or Job Cards are eligible for this department and date.")

        correction_audit = db.list_daily_data_correction_audit(admin_token)
        if correction_audit:
            st.subheader("Historical Workforce Correction Audit")
            st.dataframe(pd.DataFrame([{
                "Date / Time": row["created_at"], "Data": row["data_type"],
                "Work Date": row["work_date"], "Department": db.dept_en(row["dept"]),
                "Record": row["record_key"], "Administrator": row["admin_username"],
                "Reason": row["reason"], "Original Values": row["old_values"],
                "Corrected Values": row["new_values"],
            } for row in correction_audit]), hide_index=True, width="stretch")

        st.subheader("Archived Daily and Monthly Report Versions")
        archived_reports = db.list_report_versions(admin_token)
        if archived_reports:
            st.dataframe(pd.DataFrame([{
                "Version ID": row["id"],
                "Type": ("Consolidated period" if row["dept"] == "ALL-MAINT"
                         else "Department period" if row["dept"] in MAINT
                         and row["report_type"] == "MONTHLY" else row["report_type"]),
                "Department": ("All Maintenance Departments" if row["dept"] == "ALL-MAINT"
                               else db.dept_en(row["dept"])),
                "Period": f"{row['period_start']} — {row['period_end']}",
                "Version": row["version"], "Created": row["created_at"],
                "Created By": row["created_by"], "Note": row["note"] or "—",
            } for row in archived_reports]), hide_index=True, width="stretch")
            report_id = st.selectbox(
                "Archived report version", [row["id"] for row in archived_reports],
                format_func=lambda rid: next(
                    f"#{row['id']} · "
                    f"{'Consolidated period' if row['dept'] == 'ALL-MAINT' else 'Department period' if row['dept'] in MAINT else row['report_type']} · "
                    f"{'All Maintenance Departments' if row['dept'] == 'ALL-MAINT' else db.dept_en(row['dept'])} · v{row['version']}"
                    for row in archived_reports if row["id"] == rid
                ), key="admin_archived_report_id",
            )
            archived_file = db.get_report_version(admin_token, report_id)
            if archived_file:
                st.download_button(
                    "Download selected archived version", archived_file["content"],
                    file_name=archived_file["file_name"],
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    key=f"admin_archived_download_{report_id}",
                )
        else:
            st.info("No archived report versions have been downloaded yet.")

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
