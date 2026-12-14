"""Page-level adapters for dashboard and inspection views.

These functions preserve the existing app.py page entry points while keeping
page dependencies explicit.
"""

from ui.pages.annual_plan_dashboard_helpers import create_annual_plan_dashboard_helpers


def create_dashboard_page_renderers(
    *,
    st, pd, db, date, role, cdb, production_departments,
    render_planning_dashboard, render_department_dashboard,
    render_production_dashboard, render_inspection_dashboard,
    render_inspection_daily, render_kpi_cards, render_bar_chart,
    render_completion_bar, fmt_status, show_df, table_height,
    style_priority_df,
):
    """Build annual-plan dashboard helpers and existing dashboard page callbacks."""

    annual_plan_helpers = create_annual_plan_dashboard_helpers(
        st=st,
        date=date,
        db=db,
        PROD=production_departments,
        render_kpi_cards=render_kpi_cards,
        show_df=show_df,
        table_height=table_height,
    )
    render_annual_plan_dashboard = annual_plan_helpers["render_annual_plan_dashboard"]
    annual_plan_dashboard_rows = annual_plan_helpers["annual_plan_dashboard_rows"]

    def page_dashboard():
        render_planning_dashboard(
            st=st, pd=pd, db=db, date=date, cdb=cdb,
            render_annual_plan_dashboard=render_annual_plan_dashboard,
            render_kpi_cards=render_kpi_cards, render_bar_chart=render_bar_chart,
            fmt_status=fmt_status, show_df=show_df, table_height=table_height,
        )

    def page_department_dashboard():
        render_department_dashboard(
            st=st, pd=pd, db=db, date=date, dept=role,
            render_annual_plan_dashboard=render_annual_plan_dashboard,
            render_kpi_cards=render_kpi_cards, render_completion_bar=render_completion_bar,
            show_df=show_df, table_height=table_height,
        )

    def page_inspection_dashboard():
        """Read-only overview of Inspection requests, stages, and preparation requirements."""
        render_inspection_dashboard(
            st=st, pd=pd, db=db,
            render_kpi_cards=render_kpi_cards,
            render_bar_chart=render_bar_chart,
            show_df=show_df,
        )

    def page_inspection_daily():
        """Daily Inspection activity report based on existing inspection lifecycle dates."""
        render_inspection_daily(
            st=st, pd=pd, db=db,
            render_kpi_cards=render_kpi_cards,
            style_priority_df=style_priority_df,
        )

    def page_production_dashboard():
        """Read-only dashboard scoped to the signed-in Production department."""
        render_production_dashboard(
            st=st, pd=pd, db=db, dept=role, cdb=cdb,
            render_annual_plan_dashboard=render_annual_plan_dashboard,
            render_kpi_cards=render_kpi_cards,
            render_bar_chart=render_bar_chart,
            show_df=show_df, table_height=table_height, fmt_status=fmt_status,
        )

    return {
        "page_dashboard": page_dashboard,
        "page_department_dashboard": page_department_dashboard,
        "page_inspection_dashboard": page_inspection_dashboard,
        "page_inspection_daily": page_inspection_daily,
        "page_production_dashboard": page_production_dashboard,
        "render_annual_plan_dashboard": render_annual_plan_dashboard,
        "annual_plan_dashboard_rows": annual_plan_dashboard_rows,
    }
