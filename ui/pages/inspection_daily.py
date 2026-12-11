"""Daily activity report for the Technical Inspection department."""

from datetime import date
from io import BytesIO



def open_inspection_requests_as_of(rows, selected_day):
    """Return requests that were open at the end of the selected calendar day.

    Requests issued later are excluded. A submitted report closes its request
    from submitted_at onward, so reports submitted after the selected day remain
    in that day's open workload. Legacy closed rows without a submission date
    cannot be placed reliably in a historical snapshot and are excluded.
    """
    result = []
    for row in rows:
        issue_day = (row.get("doc_date") or "")[:10]
        if not issue_day or issue_day > selected_day:
            continue

        submitted_day = (row.get("submitted_at") or "")[:10]
        if submitted_day:
            if submitted_day <= selected_day:
                continue
        elif row.get("status") == "C":
            # Older closed records may predate submitted_at tracking.
            continue

        result.append(row)
    return result

def render_inspection_daily(*, st, pd, db, render_kpi_cards, style_priority_df):
    """Render activity and the inspection workload as of the selected date."""
    """Daily Inspection activity report based on existing inspection lifecycle dates."""
    st.header("Technical Inspection — Daily Report")
    d = st.date_input("Report Date", date.today(), key="insp_daily_date")
    day = d.isoformat()
    rows = db.list_tirs()
    issued = [r for r in rows if (r.get("doc_date") or "")[:10] == day]
    studied = [r for r in rows if (r.get("studied_at") or "")[:10] == day]
    submitted = [r for r in rows if (r.get("submitted_at") or "")[:10] == day]
    sent = [r for r in rows if (r.get("sent_at") or "")[:10] == day]
    
    render_kpi_cards(st, [
        ("Requests Issued", len(issued), "Inspection requests issued on the selected date", "", "request"),
        ("Requests Studied", len(studied), "Requests studied on the selected date", "", "clock"),
        ("Reports Submitted", len(submitted), "Inspection reports submitted on the selected date", "", "check"),
        ("Reports Sent to Requester", len(sent), "Reports transmitted to requesting departments", "", "request"),
    ])
    
    activity = {}
    for event, subset in (("Request Issued", issued), ("Request Studied", studied),
                          ("Report Submitted", submitted), ("Report Sent", sent)):
        for r in subset:
            item = activity.setdefault(r["doc_no"], {
                "No.": r["doc_no"], "Equipment": r.get("equip") or "",
                "Work Request": r.get("wr_no") or "", "Issue Date": r.get("doc_date") or "",
                "Stage": r.get("stage_ar") or "", "Activities": []})
            item["Activities"].append(event)
    report_rows = [dict(x, Activities="; ".join(x["Activities"])) for x in activity.values()]
    activity_columns = ["No.", "Equipment", "Work Request", "Issue Date", "Stage", "Activities"]
    df_activity = pd.DataFrame(report_rows, columns=activity_columns)
    st.subheader(f"Inspection activity on {day}")
    if report_rows:
        st.dataframe(df_activity, hide_index=True, width="stretch")
    else:
        st.info("No new Inspection activity was recorded for this date.")
    
    # Reconstruct the open workload at the end of the selected date, not today's state.
    open_rows = open_inspection_requests_as_of(rows, day)
    open_columns = ["No.", "Issue Date", "Work Request", "Equipment", "Inspection Types", "Stage", "Required By", "Priority", "Notes"]
    st.divider()
    st.subheader(f"Open Inspection Requests as of {day} ({len(open_rows)})")
    if open_rows:
        backlog = [{
            "No.": r["doc_no"], "Issue Date": r["doc_date"], "Work Request": r.get("wr_no") or "—",
            "Equipment": r.get("equip") or "—", "Inspection Types": r.get("types_ar") or "—",
            "Stage": r.get("stage_ar") or "—", "Required By": r.get("due_date") or "—",
            "Priority": db.PRIORITY.get(r.get("priority"), r.get("priority") or "—"),
            "Notes": r.get("notes") or "—"
        } for r in open_rows]
        df_open = pd.DataFrame(backlog, columns=open_columns)
        st.dataframe(style_priority_df(df_open), hide_index=True, width="stretch")
    else:
        df_open = pd.DataFrame(columns=open_columns)
        st.info(f"There were no open Inspection Requests on {day}.")

    # Export both datasets in one workbook with report identification on each sheet.
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df_activity.to_excel(writer, sheet_name="Inspection_Daily_Activity", index=False, startrow=5)
        df_open.to_excel(writer, sheet_name="Inspection_Open_Requests", index=False, startrow=5)

    from openpyxl import load_workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    output.seek(0)
    workbook = load_workbook(output)
    sheet_titles = {
        "Inspection_Daily_Activity": "INSPECTION DAILY ACTIVITY",
        "Inspection_Open_Requests": "INSPECTION OPEN REQUESTS",
    }
    for sheet_name, report_title in sheet_titles.items():
        ws = workbook[sheet_name]
        last_col = max(ws.max_column, 1)
        last_letter = get_column_letter(last_col)
        metadata = [
            "LERCO",
            "Department: Technical Inspection",
            report_title,
            f"Report Date: {day}",
        ]
        for row_number, value in enumerate(metadata, start=1):
            ws.merge_cells(start_row=row_number, start_column=1, end_row=row_number, end_column=last_col)
            cell = ws.cell(row=row_number, column=1, value=value)
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.font = Font(bold=True, size=14 if row_number in (1, 3) else 11)
            if row_number == 3:
                cell.fill = PatternFill("solid", fgColor="DCE6D0")
            ws.row_dimensions[row_number].height = 23 if row_number in (1, 3) else 19
        for cell in ws[6]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="49633B")
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.freeze_panes = "A7"
        if ws.max_row >= 6 and ws.max_column:
            ws.auto_filter.ref = f"A6:{last_letter}{ws.max_row}"

        # A4 print layout: fit all columns to one page wide; allow rows to
        # continue onto additional pages with the table header repeated.
        ws.page_setup.paperSize = ws.PAPERSIZE_A4
        ws.page_setup.orientation = "landscape"
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_margins.left = 0.25
        ws.page_margins.right = 0.25
        ws.page_margins.top = 0.55
        ws.page_margins.bottom = 0.55
        ws.page_margins.header = 0.2
        ws.page_margins.footer = 0.2
        ws.print_title_rows = "6:6"
        ws.print_area = f"A1:{last_letter}{max(ws.max_row, 6)}"
        ws.print_options.horizontalCentered = True
        ws.oddFooter.center.text = "Page &P of &N"
        ws.oddFooter.center.size = 8
        ws.sheet_view.showGridLines = False

        for column_cells in ws.columns:
            column_letter = get_column_letter(column_cells[0].column)
            max_length = max((len(str(cell.value or "")) for cell in column_cells), default=10)
            ws.column_dimensions[column_letter].width = min(max(max_length + 2, 14), 42)
        ws.sheet_view.showGridLines = False

    final_output = BytesIO()
    workbook.save(final_output)
    st.download_button(
        "Download Daily Inspection Report (Excel)",
        final_output.getvalue(),
        file_name=f"Inspection_Daily_Report_{day}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
