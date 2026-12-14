"""Page adapters for administrator control and master-data screens."""


def create_admin_page_renderers(
    *,
    st,
    db,
    dept_user,
    admin_session,
    rerun_current_page,
    render_department_user_admin,
    render_master_data_admin,
    render_admin_operations,
    render_master_data,
    role,
    dlg_equipment,
    record_browser,
    show_df,
    table_height,
    done,
):
    """Build the administrator and master-data page entry points."""

    def page_admin_control():
        st.header("Admin Control Panel")

        # Defense in depth: a department account can never open administrator
        # functions, even if an old menu selection or stale session state points here.
        if dept_user or st.session_state.get("department_token"):
            st.error("Access denied. Sign out of the department account before administrator access.")
            return

        token = admin_session()
        if not token:
            st.caption("Administrator authentication is required.")
            with st.form("admin_login_form"):
                username = st.text_input("Administrator username")
                password = st.text_input("Password", type="password")
                submitted = st.form_submit_button("Sign in", type="primary")
            if submitted:
                token = db.admin_login(username, password)
                if token:
                    st.session_state["admin_token"] = token
                    rerun_current_page()
                else:
                    st.error("Invalid administrator username or password.")
            return

        head = st.columns([7, 2])
        head[0].success("Administrator session is active.")
        if head[1].button("Sign out", key="admin_signout"):
            db.admin_logout(token)
            st.session_state.pop("admin_token", None)
            rerun_current_page()

        render_department_user_admin(token)
        render_master_data_admin(token)
        render_admin_operations(token)

    def page_master():
        render_master_data(
            st=st, db=db, role=role, dlg_equipment=dlg_equipment,
            record_browser=record_browser, show_df=show_df,
            table_height=table_height, done=done,
        )

    return {
        "page_admin_control": page_admin_control,
        "page_master": page_master,
    }
