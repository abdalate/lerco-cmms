"""Page adapters for work-group and planning daily-report screens."""

from ui.pages.work_hierarchy import create_work_hierarchy_helpers
from ui.pages.work_groups import create_work_group_dialogs


def create_work_management_page_renderers(
    *,
    st,
    db,
    cdb,
    date,
    pd,
    role,
    production_departments,
    seg,
    equip_inputs,
    register_equipment_master_values,
    table_pick,
    done,
    render_work_groups,
    render_planning_daily_report,
    fmt_status,
    record_browser,
    table_height,
    show_df,
    show_timeline,
    excel_builder,
    render_kpi_cards,
):
    """Build work-management dialogs, shared hierarchy data, and page adapters."""

    hierarchy_rows = create_work_hierarchy_helpers(db=db, fmt_status=fmt_status)
    group_dialog, link_dialog = create_work_group_dialogs(
        st=st,
        db=db,
        date=date,
        ROLE=role,
        PROD=production_departments,
        seg=seg,
        equip_inputs=equip_inputs,
        register_equipment_master_values=register_equipment_master_values,
        done=done,
        table_pick=table_pick,
    )

    def page_groups():
        render_work_groups(
            st=st,
            db=db,
            cdb=cdb,
            fmt_status=fmt_status,
            record_browser=record_browser,
            _h=table_height,
            dlg_group=group_dialog,
            dlg_link=link_dialog,
            hier_rows=hierarchy_rows,
            show_df=show_df,
            show_timeline=show_timeline,
        )

    def page_planning_daily():
        render_planning_daily_report(
            st=st,
            date=date,
            cached_report=lambda selected_day: cdb("planning_daily_report", selected_day),
            excel_builder=excel_builder,
            render_kpi_cards=render_kpi_cards,
            hierarchy_rows=hierarchy_rows,
            table_height=table_height,
            pd=pd,
        )

    return {
        "page_groups": page_groups,
        "page_planning_daily": page_planning_daily,
    }
