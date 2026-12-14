"""Page adapters for work-request and requester-facing screens."""


def create_request_page_renderers(
    *,
    st, db, role, maintenance_departments, need_labels,
    render_my_requests, render_work_request_review, render_other_work_request,
    work_request_dialog, job_card_dialog, service_request_dialog,
    work_order_dialog, inspection_dialog, reject_dialog,
    with_equipment, executor_label, priority_label, status_label,
    apply_table_controls, pd, show_blank, priority_frame,
    record_table_height, record_panel_height, rerun_page,
    render_request_record, sent_reports, record_browser, show_df, table_height, stepper,
    priority_badge, show_timeline,
):
    """Build request-related page adapters with explicit dependencies."""

    def page_my_requests(read_only=False):
        render_my_requests(
            st=st, db=db, ROLE=role, MAINT=maintenance_departments,
            dlg_wr=work_request_dialog, dlg_jc=job_card_dialog,
            ex_label=executor_label, apply_table_controls=apply_table_controls,
            _h=table_height, record_browser=record_browser,
            _render_my_request_record=render_request_record, stepper=stepper,
            rerun_current_page=rerun_page, show_timeline=show_timeline,
            _sent_reports=sent_reports, read_only=read_only,
        )

    def page_other_wr():
        render_other_work_request(
            st=st, db=db, ROLE=role, issue_work_request=work_request_dialog,
            dlg_wo=work_order_dialog, dlg_sr=service_request_dialog,
            dlg_tir=inspection_dialog, dlg_reject=reject_dialog,
            fmt_status=status_label,
            fmt_prio=priority_label, record_browser=record_browser,
            table_height=table_height, show_df=show_df,
            show_timeline=show_timeline, rerun_current_page=rerun_page,
        )

    def page_wr_review():
        render_work_request_review(
            st=st, db=db, ROLE=role, MAINT=maintenance_departments,
            NEED_LABELS=need_labels, with_equip=with_equipment,
            ex_label=executor_label, fmt_prio=priority_label,
            fmt_status=status_label, apply_table_controls=apply_table_controls,
            pd=pd, _show_blank=show_blank, style_priority_df=priority_frame,
            RECORD_BROWSER_TABLE_HEIGHT=record_table_height,
            RECORD_BROWSER_PANEL_HEIGHT=record_panel_height,
            rerun_current_page=rerun_page,
            _render_my_request_record=render_request_record,
            show_df=show_df, _h=table_height, stepper=stepper,
            priority_badge=priority_badge, dlg_wo=work_order_dialog,
            dlg_sr=service_request_dialog, dlg_tir=inspection_dialog,
            dlg_reject=reject_dialog, show_timeline=show_timeline,
        )

    return {
        "page_my_requests": page_my_requests,
        "page_other_wr": page_other_wr,
        "page_wr_review": page_wr_review,
    }
