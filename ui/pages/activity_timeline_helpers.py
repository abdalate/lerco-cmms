"""Shared workflow stepper and activity timeline rendering helpers."""


def create_activity_timeline_helpers(*, st, db):
    """Create the shared stepper and timeline renderers using app dependencies."""
    EVENT_AR = {
        "WR_CREATED": "📨 Work Request submitted to Planning", "WR_STUDY": "🔎 Planning review started",
        "WR_REJECTED": "⛔ Request rejected (legacy)",
        "WR_RETURNED_FOR_CORRECTION": "↩️ Planning returned the Work Request for correction",
        "WR_RESUBMITTED": "📨 Requester edited and resubmitted the Work Request",
        "WR_CANCELLED": "✖️ Requester cancelled the Work Request",
        "WR_CONVERTED": "📋 Work Order issued",
        "WR_TO_SR": "🚧 Converted to Service Request",
        "WO_ISSUED": "📋 Work Order issued", "JC_ISSUED": "⚡ Job Card issued",
        "JOB_CLASSIFIED": "🏷️ Planning set the maintenance category",
        "JOB_REMARKS_UPDATED": "📝 Work Order remarks updated",
        "WO_INSPECTED": "✅ Theoretical stock check confirmed",
        "WO_STOCK_CHECK_REVOKED": "↩️ Theoretical stock check confirmation revoked",
        "JOB_STARTED": "🛠️ Work started", "JOB_PENDING": "⏸️ Work set to Pending",
        "JOB_PROGRESS": "📈 Progress updated", "JOB_COMPLETED": "🏁 Work completed",
        "JOB_REOPENED": "↩️ Work reopened", "JOB_ACCEPTED": "🤝 Requesting Department accepted the work; closed",
        "JOB_RETURNED": "↩️ Requesting Department returned the work to Maintenance",
        "JOB_AUTO_CLOSED": "⏱️ Work administratively closed — requester did not confirm acceptance",
        "SR_ISSUED": "🚧 Service Request issued",
        "SR_STATUS": "🚧 Service Request status updated",
        "SR_PENDING": "⏸️ Service Request set to Pending",
        "SR_PROGRESS": "📈 Service Request progress updated",
        "SR_REMARKS_UPDATED": "📝 Service Request remarks updated",
        "SR_COMPLETED": "🏁 Service completed — awaiting requester acceptance",
        "SR_ACCEPTED": "✅ Service accepted by requester",
        "SR_RETURNED": "↩️ Service returned to executing company / contractor",
        "WG_CREATED": "🧩 Work Group created", "WG_LINKED": "🔗 Document linked to Work Group",
        "WG_UNLINKED": "✂️ Document unlinked", "WG_STATUS": "🧩 Work Group status updated",
        "TIR_ISSUED": "🔬 Technical Inspection Request issued",
        "TIR_SUBMITTED": "📋 Inspection Department submitted the technical report",
        "TIR_STATUS": "🔬 Inspection Request status updated",
        "TIR_FORM_SAVED": "📝 Inspection form draft saved",
        "JC_CLOSED_PLN": "⛔ Job Card closed — the work needs Planning",
        "JC_AUTO_CLOSED": "⏱️ Job Card closed automatically (end of day)",
        "WR_FROM_JC": "📨 Work Request raised from a Job Card",
        "TIR_STUDIED": "🔎 Inspection studied the request and sent its requirements to Planning",
        "TIR_REQ_LINKED": "🔗 Planning issued a document for an inspection requirement",
        "TIR_SENT": "📤 Planning sent the inspection report to the requesting department",
        "WR_FROM_TIR": "📨 Work Request raised following an inspection report",
        "PLAN_IMPORTED": "🗓️ Annual Plan approved",
        "PLAN_KEPT": "📝 Plan item retained with reason",
        "WR_STATUS": "📨 Work Request status updated",
        "WR_ACCEPTED": "✅ Requesting Department accepted and closed the Work Request",
        "JOB_STATUS": "🛠️ Work Order status updated",
        "LABOR_RECORDED": "🕒 Daily labor recorded",
        "LABOR_UPDATED": "🕒 Daily labor updated",
        "LABOR_REMOVED": "↩️ Daily labor entry removed",
        "SPARE_ADDED": "🔩 Spare part recorded",
        "SR_LABOR_RECORDED": "🕒 Service labor recorded",
        "SR_LABOR_UPDATED": "🕒 Service labor updated",
        "SR_LABOR_REMOVED": "↩️ Service labor entry removed",
        "TIR_EQUIPMENT_UPDATED": "🔧 Equipment data updated from inspection",
        "SR_MATERIAL_ADDED": "📦 Service material recorded"}


    def stepper(step):
        cells = []
        for n, name in enumerate(db.STEP_NAMES, 1):
            cls = "todo" if step == 0 else ("done" if n < step else ("cur" if n == step else "todo"))
            cells.append(f'<div class="stp {cls}"><b>{n}</b>{name}</div>')
        st.markdown('<div class="stepper">' + "".join(cells) + "</div>", unsafe_allow_html=True)


    EVENT_CATEGORY = {
        "WR_CREATED": "Workflow", "WR_STUDY": "Workflow", "WR_REJECTED": "Workflow",
        "WR_RETURNED_FOR_CORRECTION": "Workflow", "WR_RESUBMITTED": "Workflow", "WR_CANCELLED": "Workflow",
        "WR_CONVERTED": "Workflow", "WR_TO_SR": "Workflow", "WO_ISSUED": "Workflow",
        "JC_ISSUED": "Workflow", "JOB_STARTED": "Workflow", "JOB_COMPLETED": "Workflow",
        "JOB_REOPENED": "Workflow", "JOB_ACCEPTED": "Workflow", "JOB_RETURNED": "Workflow",
        "JOB_AUTO_CLOSED": "Workflow", "JOB_STATUS": "Workflow", "JOB_PENDING": "Workflow",
        "JOB_CLASSIFIED": "Workflow", "WO_INSPECTED": "Workflow",
        "WR_STATUS": "Workflow", "WR_ACCEPTED": "Workflow", "WO_STOCK_CHECK_REVOKED": "Workflow",
        "JOB_PROGRESS": "Updates", "JOB_REMARKS_UPDATED": "Updates",
        "SR_ISSUED": "Workflow", "SR_STATUS": "Workflow",
        "SR_PENDING": "Workflow", "SR_PROGRESS": "Updates",
        "SR_REMARKS_UPDATED": "Updates", "SR_COMPLETED": "Workflow",
        "SR_ACCEPTED": "Workflow", "SR_RETURNED": "Workflow", "WG_CREATED": "Workflow",
        "WG_LINKED": "Workflow", "WG_UNLINKED": "Workflow", "TIR_ISSUED": "Workflow",
        "TIR_SUBMITTED": "Workflow", "TIR_STUDIED": "Workflow", "TIR_SENT": "Workflow",
        "TIR_REQ_LINKED": "Workflow", "TIR_STATUS": "Workflow", "TIR_FORM_SAVED": "Updates",
        "WR_FROM_TIR": "Workflow", "WR_FROM_JC": "Workflow",
        "JC_CLOSED_PLN": "Workflow", "JC_AUTO_CLOSED": "Workflow",
        "LABOR_RECORDED": "Resources", "LABOR_UPDATED": "Resources",
        "LABOR_REMOVED": "Resources", "SPARE_ADDED": "Resources", "SR_LABOR_RECORDED": "Resources",
        "SR_LABOR_UPDATED": "Resources", "SR_LABOR_REMOVED": "Resources",
        "SR_MATERIAL_ADDED": "Resources", "TIR_EQUIPMENT_UPDATED": "Updates",
        "PLAN_IMPORTED": "Workflow", "PLAN_KEPT": "Workflow",
    }


    def show_timeline(doc_no, height=400):
        """Render a readable, oldest-first activity feed inside the selected record."""
        from html import escape as html_escape

        with st.container(height=height, border=True):
            evs = db.timeline(doc_no)
            if not evs:
                st.caption("No events recorded.")
                return

            cards = []
            for e in evs:
                category = EVENT_CATEGORY.get(e["event"], "Updates")
                label = EVENT_AR.get(e["event"], e["event"])
                timestamp = html_escape(str(e.get("ts") or ""))
                category_text = html_escape(str(category))
                label_text = html_escape(str(label))
                doc_text = html_escape(str(e.get("doc_no") or ""))

                body = []
                if e.get("note"):
                    body.append(
                        '<div style="margin-top:7px;color:#344238;font-size:14px;'
                        'line-height:1.55;overflow-wrap:anywhere">'
                        + html_escape(str(e["note"])) + '</div>'
                    )
                if e.get("field"):
                    old_value = html_escape(str(e.get("old_value") or "—"))
                    new_value = html_escape(str(e.get("new_value") or "—"))
                    field = html_escape(str(e["field"]))
                    body.append(
                        '<div style="margin-top:7px;padding:7px 9px;border-radius:5px;'
                        'background:#f1f4e8;color:#263b2d;font-size:13px">'
                        f'<strong>{field}:</strong> {old_value} → {new_value}</div>'
                    )
                if e.get("actor"):
                    body.append(
                        '<div style="margin-top:8px;color:#58665b;font-size:11px">'
                        'Recorded by: ' + html_escape(str(e["actor"])) + '</div>'
                    )

                cards.append(
                    '<div style="border:1px solid #c4cda9;border-left:3px solid #8eaa55;'
                    'border-radius:7px;padding:10px 12px;margin:0 0 9px 0;'
                    'background:#fbfcf5;text-align:left">'
                    '<div style="display:flex;flex-wrap:wrap;align-items:center;'
                    'justify-content:space-between;gap:6px;margin-bottom:6px">'
                    f'<span style="font-size:11px;color:#596657;direction:ltr;'
                    f'text-align:left">{timestamp}</span>'
                    f'<span style="font-size:10px;font-weight:600;color:#405b36;'
                    f'background:#e8eedb;border-radius:10px;padding:3px 8px">'
                    f'{category_text}</span></div>'
                    f'<div style="font-size:13px;font-weight:650;color:#263b2d;'
                    f'line-height:1.45;overflow-wrap:anywhere">{label_text}</div>'
                    f'<div style="margin-top:3px;font-size:11px;color:#687568">'
                    f'Document: {doc_text}</div>'
                    + "".join(body) + '</div>'
                )

            st.markdown(
                '<div style="width:100%;text-align:left;direction:ltr">'
                + "".join(cards) + '</div>',
                unsafe_allow_html=True,
            )


    def show_timeline_section(doc_no, title="Activity Timeline", expanded=False, height=400):
        """Display the shared activity timeline in a collapsible section."""
        with st.expander(title, expanded=expanded):
            show_timeline(doc_no, height)

    return {
        "event_labels": EVENT_AR,
        "event_categories": EVENT_CATEGORY,
        "stepper": stepper,
        "show_timeline": show_timeline,
        "show_timeline_section": show_timeline_section,
    }
