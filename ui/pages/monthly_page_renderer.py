"""Monthly report page adapter and cached data callbacks."""


def create_monthly_page_renderer(
    *,
    st, pd, date, role, planning_departments, production_departments,
    db, monthly, report, render_monthly_report, render_kpi_cards,
    show_df, table_height, show_blank,
):
    """Build the monthly page callback while preserving its existing cache keys."""

    @st.cache_data(show_spinner=False, max_entries=48)
    def _monthly_report(dept, year, month, version, day):
        return monthly.report(dept, year, month)

    @st.cache_data(show_spinner=False, max_entries=48)
    def _monthly_index_series(dept, year, month, version, day):
        return monthly.index_series(dept, year, month, 6)

    def page_monthly():
        render_monthly_report(
            st=st, pd=pd, date=date, role=role,
            planning_departments=planning_departments,
            production_departments=production_departments,
            db=db, monthly_report=_monthly_report,
            monthly_index_series=_monthly_index_series,
            report_builder=report.build_monthly_xlsx,
            render_kpi_cards=render_kpi_cards, show_df=show_df,
            table_height=table_height, show_blank=show_blank,
        )

    return page_monthly
