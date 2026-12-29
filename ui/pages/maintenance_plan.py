"""Annual maintenance plan page composition."""

def render_maintenance_plan(*, st, date, role, production_departments, maintenance_departments,
                            db, grid_view, items_tab, follow_tab, template_tab, import_tab, due_tab):
    is_pln = role == "PLN"
    st.subheader("Annual Maintenance & Inspection Plans")
    c = st.columns([2, 3, 3, 4])
    year = int(c[0].number_input("Year", min_value=2024, max_value=2100,
                                 value=date.today().year, step=1, key="pm_year"))
    if role in production_departments:
        prod = role
        c[1].markdown(f"**Production Department:** {db.dept_label(role)}")
    else:
        prod = c[1].segmented_control("Production Department", production_departments, default="REF", format_func=db.dept_en,
                                      key="pm_prod") or "REF"
    def _sync_plan_type():
        selected = st.session_state.get("pm_type")
        if selected == "INSPECTION":
            st.session_state["pm_dept"] = "INSP"
        elif st.session_state.get("pm_dept") == "INSP":
            st.session_state["pm_dept"] = "M"

    def _sync_executing_party():
        selected = st.session_state.get("pm_dept")
        if selected == "INSP":
            st.session_state["pm_type"] = "INSPECTION"
        elif st.session_state.get("pm_type") == "INSPECTION":
            st.session_state["pm_type"] = "OVERHAUL"

    # Reconcile any previously stored widget values before rendering the selectors.
    if st.session_state.get("pm_type") == "INSPECTION":
        st.session_state["pm_dept"] = "INSP"
    elif st.session_state.get("pm_dept") == "INSP":
        st.session_state["pm_type"] = "INSPECTION"

    ptype = c[3].segmented_control(
        "Plan Type", list(db.PLAN_TYPES), default="OVERHAUL",
        format_func=lambda x: db.PLAN_TYPES[x], key="pm_type",
        on_change=_sync_plan_type,
    ) or "OVERHAUL"

    if role in maintenance_departments:
        dept = "INSP" if ptype == "INSPECTION" else role
        c[2].markdown(f"**Executing Party:** {db.plan_dept_en(dept)}")
    else:
        dept_options = ["INSP"] if ptype == "INSPECTION" else maintenance_departments + ["OTH", "INSP"]
        default_dept = "INSP" if ptype == "INSPECTION" else "M"
        dept = c[2].segmented_control(
            "Executing Party", dept_options, default=default_dept,
            format_func=db.plan_dept_en, key="pm_dept",
            on_change=_sync_executing_party,
        ) or default_dept

    if is_pln:
        t1, t5, t4, t2, t3 = st.tabs(["📅 Annual Schedule", "📋 Items", "📌 Due Items Tracking",
                                      "⬇️ Template", "⬆️ Import Plan"])
        with t1:
            grid_view(year, prod, dept, ptype)
        with t5:
            items_tab(year, prod, dept, ptype)
        with t4:
            follow_tab(year, prod, dept, ptype)
        with t2:
            template_tab(year, prod, dept, ptype)
        with t3:
            import_tab(year, prod, dept, ptype)
    elif role in production_departments:
        if ptype == "INSPECTION":
            t1, t5 = st.tabs(["📅 Annual Schedule", "📋 Items"])
            with t1:
                grid_view(year, prod, dept, ptype)
            with t5:
                items_tab(year, prod, dept, ptype)
        else:
            t0, t1, t5 = st.tabs(["📌 Due This Month", "📅 Annual Schedule", "📋 Items"])
            with t0:
                due_tab(role)
            with t1:
                grid_view(year, prod, dept, ptype)
            with t5:
                items_tab(year, prod, dept, ptype)
    else:
        t1, t5 = st.tabs(["📅 Annual Schedule", "📋 Items"])
        with t1:
            grid_view(year, prod, dept, ptype)
        with t5:
            items_tab(year, prod, dept, ptype)
