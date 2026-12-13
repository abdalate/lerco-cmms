"""Page adapters for work-group and planning daily-report screens."""

def create_work_management_page_renderers(
    *,
    st, db, cdb, date, pd, hierarchy_rows,
    render_work_groups, render_planning_daily_report,
    fmt_status, record_browser, table_height, group_dialog, link_dialog,
    show_df, show_timeline, excel_builder, render_kpi_cards,
):
    """Build work-management page adapters with explicit dependencies."""

    def page_groups():
        render_work_groups(
            st=st, db=db, cdb=cdb, fmt_status=fmt_status,
            record_browser=record_browser, _h=table_height,
            dlg_group=group_dialog, dlg_link=link_dialog,
            hier_rows=hierarchy_rows, show_df=show_df,
            show_timeline=show_timeline,
        )

    def page_planning_daily():
        render_planning_daily_report(
            st=st, date=date,
            cached_report=lambda selected_day: cdb("planning_daily_report", selected_day),
            excel_builder=excel_builder, render_kpi_cards=render_kpi_cards,
            hierarchy_rows=hierarchy_rows, table_height=table_height, pd=pd,
        )

    return {
        "page_groups": page_groups,
        "page_planning_daily": page_planning_daily,
    }
