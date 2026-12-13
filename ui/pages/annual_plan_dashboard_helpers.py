"""Annual maintenance-plan dashboard helpers extracted from app.py."""


def create_annual_plan_dashboard_helpers(*, st, date, db, PROD, render_kpi_cards, show_df, table_height):
    def _annual_plan_dashboard_rows(prod_dept=None, maint_dept=None):
        """Return current-year plan items, scoped to the requesting or executing department."""
        year = date.today().year
        products = [prod_dept] if prod_dept else PROD
        rows = []
        for production in products:
            for item in db.plan_items_list(year, production, dept=maint_dept):
                rows.append(dict(item, prod_dept=production))
        return rows
    
    
    def _render_annual_plan_dashboard(prod_dept=None, maint_dept=None):
        """Show annual-plan KPIs and item-level follow-up on operational dashboards."""
        today = date.today()
        items = _annual_plan_dashboard_rows(prod_dept=prod_dept, maint_dept=maint_dept)
        st.divider()
        st.subheader(f"Annual Plan — {today.year}")
        if not items:
            st.info("No Annual Plan items are registered for this department and year.")
            return
    
        due_month = [item for item in items if item["month"] == today.month]
        submitted = sum(1 for item in items if item.get("wr_no"))
        completed = sum(1 for item in items if item.get("status") == "C")
        overdue = sum(1 for item in items
                      if item["month"] < today.month and item.get("status") != "C")
    
        render_kpi_cards(st, [
            ("Planned Items (Year)", len(items), "Items registered in the annual plan", "", "equipment"),
            ("Due This Month", len(due_month), "Planned items scheduled for this month", "", "clock"),
            ("Work Requests Submitted", submitted, "Items with a work request issued", "", "request"),
            ("Completed", completed, "Annual plan items marked completed", "", "check"),
            ("Overdue", overdue, "Earlier-month items not yet completed", "", "alert"),
        ])
    
        detail_rows = [{
            "Item Code": item.get("code") or "—",
            "Production": db.dept_en(item["prod_dept"]),
            "Month": db.MONTHS_EN[item["month"] - 1],
            "Equipment": ", ".join(item.get("tags") or []) or item.get("eq_type") or "—",
            "Plan Type": db.PLAN_TYPES.get(item.get("plan_type"), item.get("plan_type") or "—"),
            "Work Request": item.get("wr_no") or "Not submitted",
            "Status": db.PM_STATUS_AR.get(item.get("status"), item.get("status") or "—"),
            "Overdue": "Yes" if item["month"] < today.month and item.get("status") != "C" else "No",
        } for item in items]
        show_df(detail_rows, height=table_height(len(detail_rows), 360))

    return {
        "annual_plan_dashboard_rows": _annual_plan_dashboard_rows,
        "render_annual_plan_dashboard": _render_annual_plan_dashboard,
    }
