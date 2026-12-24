"""Page adapters for maintenance operations and manpower reporting."""


def create_maintenance_page_renderers(
    *,
    st, db, pd, date, role, dept_user, maint_depts, manpower_labels,
    render_maintenance_home, render_home_daily_workday_settings, render_daily_work_hours,
    render_maintenance_daily_report, render_service_requests,
    render_planning_settings, render_kpi_cards, job_rows,
    apply_table_controls, record_browser, table_height, job_readonly,
    select_department, number_value, status_label, rerun_page,
    actor_name, fmt_prio, fmt_status, with_equip, priority_badge,
    ltr, seg, show_df, show_timeline, report_builder, done,
    planning_home_view_model=None,
):
    """Build the existing maintenance-related page callables without changing behavior."""

    def page_maint_home():
        render_maintenance_home(
            st=st, db=db, date=date, dept=role,
            render_home_daily_workday_settings=render_home_daily_workday_settings,
            render_kpi_cards=render_kpi_cards, job_rows=job_rows,
            apply_table_controls=apply_table_controls, record_browser=record_browser,
            table_height=table_height, job_readonly=job_readonly,
            show_df=show_df,
            planning_home_view_model=planning_home_view_model,
        )

    def page_hours(embedded=False):
        render_daily_work_hours(
            st=st, db=db, pd=pd, date=date, role=role, maint_depts=maint_depts,
            select_department=select_department, manpower_labels=manpower_labels,
            number_value=number_value, status_label=status_label,
            render_kpi_cards=render_kpi_cards, rerun_page=rerun_page,
            actor_name=actor_name, embedded=embedded,
        )

    def page_sr():
        render_service_requests(
            st=st, db=db, ROLE=role, date=date, with_equip=with_equip,
            fmt_prio=fmt_prio, fmt_status=fmt_status, record_browser=record_browser,
            _h=table_height, priority_badge=priority_badge, ltr=ltr, seg=seg, show_df=show_df,
            rerun_current_page=rerun_page, _dept_user=dept_user,
            show_timeline=show_timeline,
        )

    def page_daily():
        render_maintenance_daily_report(
            st=st, pd=pd, date=date, db=db, role=role, maint_depts=maint_depts,
            select_department=select_department, manpower_labels=manpower_labels,
            render_kpi_cards=render_kpi_cards,
            report_builder=report_builder, show_df=show_df, actor_name=actor_name,
        )

    def page_planning_settings():
        render_planning_settings(st=st, db=db, role=role, done=done)

    return {
        "page_maint_home": page_maint_home,
        "page_hours": page_hours,
        "page_sr": page_sr,
        "page_daily": page_daily,
        "page_planning_settings": page_planning_settings,
    }
