"""Annual maintenance plan page composition."""

def render_maintenance_plan(*, st, date, role, production_departments, maintenance_departments,
                            db, grid_view, items_tab, follow_tab, template_tab, import_tab, due_tab):
    is_pln = role == "PLN"
    st.subheader("Annual Overhaul & Preventive Maintenance Plan")
    c = st.columns([2, 3, 3, 4])
    year = int(c[0].number_input("Year", min_value=2024, max_value=2100,
                                 value=date.today().year, step=1, key="pm_year"))
    if role in production_departments:
        prod = role
        c[1].markdown(f"**Production Department:** {db.dept_label(role)}")
    else:
        prod = c[1].segmented_control("Production Department", production_departments, default="REF", format_func=db.dept_en,
                                      key="pm_prod") or "REF"
    if role in maintenance_departments:
        dept = role
        c[2].markdown(f"**Maintenance Department:** {db.dept_label(role)}")
    else:
        dept = c[2].segmented_control("Executing Party", maintenance_departments + ["OTH"], default="M",
                                      format_func=db.plan_dept_en, key="pm_dept") or "M"
    ptype = c[3].segmented_control("Plan Type", list(db.PLAN_TYPES), default="OVERHAUL",
                                   format_func=lambda x: db.PLAN_TYPES[x],
                                   key="pm_type") or "OVERHAUL"
    if is_pln:
        t1, t5, t4, t2, t3 = st.tabs(["📅 Annual Schedule", "📋 Items", "📌 Due Items Tracking",
                                      "⬇️ Template", "⬆️ Import Plan"])
        with t1:
            grid_view(year, prod, dept, ptype)
        with t5:
            items_tab(year, prod, dept, ptype)
        with t4:
            follow_tab()
        with t2:
            template_tab()
        with t3:
            import_tab()
    elif role in production_departments:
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
