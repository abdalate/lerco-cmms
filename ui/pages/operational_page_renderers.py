"""Page adapters for Production, Inspection, and Work Order tracking."""

def create_operational_page_renderers(
    *,
    st, db, date, role, maintenance_departments,
    render_production_home, render_inspection_home, render_home_daily_workday_settings, render_work_order_tracking,
    render_kpi_cards, render_my_requests, render_inspection_page,
    fmt_status, fmt_category, with_equipment, apply_table_controls,
    record_browser, table_height, job_readonly, job_editable,
):
    """Build page adapters while keeping app-level dependencies explicit."""

    def page_production_home():
        render_production_home(
            st=st, db=db, date=date, dept=role,
            render_kpi_cards=render_kpi_cards,
            render_my_requests=render_my_requests,
            render_home_daily_workday_settings=render_home_daily_workday_settings,
        )

    def page_inspection_home():
        render_inspection_home(
            st=st, db=db, date=date, render_kpi_cards=render_kpi_cards,
            render_inspection_page=render_inspection_page,
            render_home_daily_workday_settings=render_home_daily_workday_settings,
        )

    def page_tracking():
        render_work_order_tracking(
            st=st, db=db, role=role, maintenance_departments=maintenance_departments,
            fmt_status=fmt_status, fmt_category=fmt_category,
            with_equipment=with_equipment, apply_table_controls=apply_table_controls,
            record_browser=record_browser, table_height=table_height,
            job_readonly=job_readonly, job_editable=job_editable,
        )

    return {
        "page_production_home": page_production_home,
        "page_inspection_home": page_inspection_home,
        "page_tracking": page_tracking,
    }
