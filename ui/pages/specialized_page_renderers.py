"""Page adapters for technical inspection and annual maintenance planning."""

from ui.pages.technical_inspection_helpers import create_technical_inspection_helpers
from ui.pages.maintenance_plan_helpers import create_maintenance_plan_helpers


def create_specialized_page_renderers(
    *,
    st,
    pd,
    db,
    report,
    date,
    role,
    production_departments,
    maintenance_departments,
    render_technical_inspection,
    render_maintenance_plan,
    tir_form,
    priority_badge,
    fmt_prio,
    rerun_current_page,
    show_df,
    table_height,
    dlg_tir_study,
    dlg_wo,
    dlg_sr,
    dlg_tir_submit,
    done,
    show_timeline,
    cdb,
    render_kpi_cards,
    ltr,
    seg,
    add_priority_column,
    filter_bar,
    show_blank,
    record_browser,
):
    """Build the inspection and annual-plan pages with their required callbacks."""

    inspection_detail = create_technical_inspection_helpers(
        st=st,
        tir_form=tir_form,
        db=db,
        priority_badge=priority_badge,
        fmt_prio=fmt_prio,
        ROLE=role,
        rerun_current_page=rerun_current_page,
        show_df=show_df,
        _h=table_height,
        dlg_tir_study=dlg_tir_study,
        dlg_wo=dlg_wo,
        dlg_sr=dlg_sr,
        dlg_tir_submit=dlg_tir_submit,
        done=done,
        show_timeline=show_timeline,
    )

    def page_tir(read_only=False):
        render_technical_inspection(
            st=st,
            role=role,
            db=db,
            record_browser=record_browser,
            table_height=table_height,
            render_inspection_detail=inspection_detail,
            read_only=read_only,
        )

    plan_callbacks = create_maintenance_plan_helpers(
        st=st,
        pd=pd,
        db=db,
        report=report,
        date=date,
        ROLE=role,
        PROD=production_departments,
        MAINT=maintenance_departments,
        cdb=cdb,
        render_kpi_cards=render_kpi_cards,
        show_df=show_df,
        _h=table_height,
        ltr=ltr,
        seg=seg,
        done=done,
        add_priority_column=add_priority_column,
        filter_bar=filter_bar,
        _show_blank=show_blank,
        record_browser=record_browser,
    )

    def page_pm_plan():
        render_maintenance_plan(
            st=st,
            date=date,
            role=role,
            production_departments=production_departments,
            maintenance_departments=maintenance_departments,
            db=db,
            grid_view=plan_callbacks["grid_view"],
            items_tab=plan_callbacks["items_tab"],
            follow_tab=plan_callbacks["follow_tab"],
            template_tab=plan_callbacks["template_tab"],
            import_tab=plan_callbacks["import_tab"],
            due_tab=plan_callbacks["due_tab"],
        )

    return {
        "page_tir": page_tir,
        "page_pm_plan": page_pm_plan,
    }
