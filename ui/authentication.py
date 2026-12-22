# -*- coding: utf-8 -*-
"""Department and administrator authentication flow for the Streamlit app."""


def _delete_cookie(cookies, name):
    try:
        if cookies.get(name):
            del cookies[name]
            cookies.save()
    except (KeyError, TypeError):
        pass


def _set_cookie(cookies, name, token):
    cookies[name] = token
    cookies.save()


def resolve_department_user(
    *,
    st,
    db,
    cookies,
    render_lerco_brand,
    admin_session,
    render_department_user_admin,
    render_master_data_admin,
    render_admin_operations,
):
    """Resolve database-verified sessions restored from encrypted browser cookies."""
    if not st.session_state.get("department_token"):
        cookie_token = cookies.get("department_session")
        if cookie_token and db.department_user_session(cookie_token):
            st.session_state["department_token"] = cookie_token
        elif cookie_token:
            _delete_cookie(cookies, "department_session")

    if not st.session_state.get("admin_token"):
        cookie_token = cookies.get("admin_session")
        if cookie_token and db.admin_session_valid(cookie_token):
            st.session_state["admin_token"] = cookie_token
        elif cookie_token:
            _delete_cookie(cookies, "admin_session")

    dept_token = st.session_state.get("department_token")
    dept_user = db.department_user_session(dept_token) if dept_token else None

    # A valid department session takes precedence and revokes administrator access.
    if dept_user:
        stale_admin_token = st.session_state.pop("admin_token", None)
        if stale_admin_token:
            db.admin_logout(stale_admin_token)
        _delete_cookie(cookies, "admin_session")
        return dept_user

    st.session_state.pop("department_token", None)
    _delete_cookie(cookies, "department_session")
    admin_token = admin_session()
    render_lerco_brand(st)

    admin_count = db.query("SELECT COUNT(*) AS n FROM admin_accounts")[0]["n"]
    if not admin_count:
        with st.container(border=True):
            st.warning("First-time setup: create the system administrator account.")
            with st.form("first_admin_setup_form"):
                setup_user = st.text_input("Administrator Username")
                setup_pass = st.text_input("Administrator Password (12+ characters)", type="password")
                setup_confirm = st.text_input("Confirm Administrator Password", type="password")
                setup_submit = st.form_submit_button("Create Administrator", type="primary")
            if setup_submit:
                if setup_pass != setup_confirm:
                    st.error("Passwords do not match.")
                else:
                    try:
                        db.create_admin_account(setup_user, setup_pass)
                        st.success("Administrator created. Sign in below.")
                        st.rerun()
                    except ValueError as exc:
                        st.error(str(exc))

    if admin_token:
        with st.container(border=True):
            st.success("Administrator session is active.")
            render_department_user_admin(admin_token)
            render_master_data_admin(admin_token)
            render_admin_operations(admin_token)
            if st.button("Administrator Sign Out", key="admin_login_screen_signout"):
                db.admin_logout(admin_token)
                st.session_state.pop("admin_token", None)
                _delete_cookie(cookies, "admin_session")
                st.rerun()
    else:
        st.markdown('<div class="login-top-space"></div>', unsafe_allow_html=True)
        _left, login_col, _right = st.columns([1.15, 1.0, 1.15], gap="large")
        with login_col:
            with st.container(border=True):
                login_type = st.segmented_control(
                    "Account Type", ["Department", "Administrator"],
                    default="Department", key="unified_login_type",
                    format_func=lambda v: "Department" if v == "Department" else "Administrator"
                )
                with st.form("unified_login_form"):
                    login_user = st.text_input("Username", key="unified_login_user")
                    login_pass = st.text_input("Password", type="password", key="unified_login_pass")
                    login_submit = st.form_submit_button("Sign In", type="primary", use_container_width=True)
            if login_submit:
                if login_type == "Administrator":
                    token = db.admin_login(login_user, login_pass)
                    if token:
                        _delete_cookie(cookies, "department_session")
                        st.session_state.pop("department_token", None)
                        st.session_state["admin_token"] = token
                        _set_cookie(cookies, "admin_session", token)
                        st.rerun()
                    else:
                        st.error("Invalid administrator username or password.")
                else:
                    token = db.department_user_login(login_user, login_pass)
                    if token:
                        old_admin_token = st.session_state.pop("admin_token", None)
                        if old_admin_token:
                            db.admin_logout(old_admin_token)
                        _delete_cookie(cookies, "admin_session")
                        st.session_state["department_token"] = token
                        _set_cookie(cookies, "department_session", token)
                        st.rerun()
                    else:
                        st.error("Invalid username or password, or the account is disabled.")
    st.stop()
