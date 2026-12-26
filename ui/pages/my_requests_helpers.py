"""Requester-facing detail renderers and labels for My Requests."""


def create_my_request_helpers(*, st, db, fmt_status, fmt_cat, NEED_LABELS, dlg_wr=None):
    """Create My Requests detail formatters and supporting renderers."""
    detail_labels = {
        "doc_no": "Document Number", "doc_date": "Issue Date", "requesting_dept": "Requesting Department",
        "requesting_entity": "Requesting Entity", "exec_dept": "Executing Department", "tag_no": "Tag No.",
        "equipment_name": "Equipment Name", "location": "Location", "description": "Description",
        "priority": "Priority", "contact": "Contact / Phone", "status": "Status",
        "linked_wo": "Linked Work Order", "linked_sr": "Linked Service Request", "parent_job": "Parent Job",
        "need": "Requested Assistance", "plan_ref": "Plan Reference", "plan_code": "Plan Code",
        "legacy_no": "Legacy Reference", "submitted_at": "Submitted At", "reviewed_at": "Reviewed At",
        "reject_reason": "Rejection Reason", "group_no": "Work Group", "src_tir": "Source Inspection",
        "src_jc": "Source Job Card", "cost_center": "Cost Center", "materials": "Materials",
        "special_equip": "Special Equipment", "notes": "Notes", "created_at": "Created At",
        "doc_type": "Document Type", "wr_no": "Related Work Request", "category": "Maintenance Category",
        "est_hours": "Estimated Hours", "planning_note": "Planning Notes", "need_crane": "Crane Required",
        "need_forklift": "Forklift Required", "need_scaffold": "Scaffolding Required",
        "need_transport": "Transport Required", "stock_checked": "Theoretical Stock Check",
        "start_date": "Start Date", "end_date": "End Date", "completed_at": "Completed At",
        "progress": "Progress %", "remarks": "Remarks", "accepted_date": "Accepted Date",
        "accepted_by": "Accepted By", "auto_closed_at": "Administrative Close Date",
        "cat_set": "Maintenance Category Confirmed", "close_reason": "Closure Reason",
        "close_note": "Closure Notes", "updated_at": "Last Updated",
        "service_type": "Service Type", "from_date": "From Date", "to_date": "To Date",
        "executor": "External Executor", "accepted_date": "Accepted Date",
    }

    def detail_value(key, value):
        if value is None or value == "":
            return "—"
        if key in ("requesting_dept", "exec_dept") and value:
            return db.dept_en(value)
        if key == "status":
            return db.WR_STATUS.get(value, fmt_status(value) if value in db.STATUS else value)
        if key == "priority":
            return str(value)
        if key == "category":
            return fmt_cat(value)
        if key == "need":
            return NEED_LABELS.get(value, value)
        if key == "close_reason":
            return db.JC_CLOSE_REASONS.get(value, value)
        if key in ("need_crane", "need_forklift", "need_scaffold", "need_transport",
                   "stock_checked", "cat_set"):
            return "Yes" if bool(value) else "No"
        if isinstance(value, (dict, list, tuple)):
            return str(value)
        return str(value)

    def render_record(title, record):
        """Display every stored field for a selected My Requests record."""
        if not record:
            st.caption("No additional record details are available.")
            return
        st.markdown(f"**{title}**")
        entries = list(record.items())
        for start in range(0, len(entries), 2):
            cols = st.columns(2)
            for col, (key, value) in zip(cols, entries[start:start + 2]):
                label = detail_labels.get(key, key.replace("_", " ").strip().title())
                with col:
                    st.caption(label)
                    st.write(detail_value(key, value))

    def render_summary(record):
        """Show concise Work Request information in My Requests without expanding every DB field."""
        if not record:
            st.caption("No additional request details are available.")
            return
        st.markdown("**Request Details**")
        preferred = (
            "doc_no", "doc_date", "tag_no", "equipment_name", "location",
            "description", "requesting_dept", "requester_name", "priority",
            "need", "required_by", "notes",
        )
        entries = [(key, record.get(key)) for key in preferred
                   if key in record and record.get(key) not in (None, "")]
        for start in range(0, len(entries), 2):
            cols = st.columns(2)
            for col, (key, value) in zip(cols, entries[start:start + 2]):
                label = detail_labels.get(key, key.replace("_", " ").strip().title())
                with col:
                    st.caption(label)
                    st.write(detail_value(key, value))

    def sent_reports(wr_no):
        """Show each inspection report independently after Planning dispatches it."""
        reports = db.tir_sent_for_wr(wr_no)
        if not reports:
            return
        with st.expander(f"Inspection Reports Sent to Requester ({len(reports)})", expanded=False):
            for report in reports:
                report_no = report.get("report_no") or report["doc_no"]
                title = f"{report_no} — Sent {report.get('report_sent_at') or '—'}"
                with st.expander(title, expanded=False):
                    st.caption(
                        f"Inspection Request: {report['doc_no']} · "
                        f"Operation: {report.get('operation') or '—'}"
                        + (f" — {report['operation_detail']}" if report.get("operation_detail") else "")
                    )
                    st.caption(f"Sent by: {report.get('report_sent_by') or '—'}")
                    form = report.get("report_form") or {}
                    st.markdown("**Findings**")
                    st.write(form.get("summary") or report.get("findings") or "—")
                    st.markdown("**Verdict**")
                    st.write(form.get("verdict") or "—")
                    action_labels = {
                        "BOXUP": "Box-up the vessel", "REPAIR": "Repair per recommendations",
                        "REINSPECT": "Re-inspect", "OTHER": "Other (see recommendations)",
                    }
                    action = form.get("action_required") or "NONE"
                    recommendation_text = form.get("recommendations") or (
                        f"Action required: {action_labels.get(action, action)}"
                        if action != "NONE" else ""
                    ) or (
                        report.get("recommendations") or "" if report.get("legacy") else ""
                    )
                    st.markdown("**Recommendations / Required Action**")
                    st.write(recommendation_text or "No recommendations recorded.")
                    if report.get("report_sent_with_recs"):
                        st.info("This report was sent with recommendations.")
                        if dlg_wr and st.button(
                            "➕ Raise Work Request for these recommendations",
                            key=f"tir_followup_wr_{report_no}",
                            type="primary",
                        ):
                            dlg_wr(from_tir={
                                "doc_no": report["doc_no"],
                                "report_no": report_no,
                                "tag_no": report.get("tag_no"),
                                "equipment_name": report.get("equipment_name"),
                                "location": report.get("location"),
                                "recommendations": recommendation_text,
                            })
                    else:
                        st.caption("This report was sent without recommendations.")


    return {
        "detail_labels": detail_labels,
        "detail_value": detail_value,
        "render_record": render_record,
        "render_summary": render_summary,
        "sent_reports": sent_reports,
    }
