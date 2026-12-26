"""Daily activity report for the Technical Inspection department."""

from datetime import date
from io import BytesIO
import base64



def open_inspection_requests_as_of(rows, selected_day):
    """Return requests that were open at the end of the selected calendar day.

    Requests issued later are excluded. The request remains open through Planning
    review and dispatch; only sent_at closes the workflow for backlog reporting.
    A report submitted before dispatch therefore remains in the open workload.
    """
    result = []
    for row in rows:
        issue_day = (row.get("doc_date") or "")[:10]
        if not issue_day or issue_day > selected_day:
            continue

        sent_day = (row.get("sent_at") or "")[:10]
        if sent_day and sent_day <= selected_day:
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
    submitted = [
        (parent, report) for parent in rows for report in parent.get("reports", [])
        if (report.get("submitted_at") or "")[:10] == day
    ]
    sent = [
        (parent, report) for parent in rows for report in parent.get("reports", [])
        if (report.get("sent_at") or "")[:10] == day
    ]

    render_kpi_cards(st, [
        ("Requests Issued", len(issued), "Inspection requests issued on the selected date", "", "request"),
        ("Requests Studied", len(studied), "Requests studied on the selected date", "", "clock"),
        ("Reports Submitted", len(submitted), "Independent inspection reports submitted on the selected date", "", "check"),
        ("Reports Sent to Requester", len(sent), "Independent reports transmitted to requesting departments", "", "request"),
    ])

    activity = {}
    for event, subset in (("Request Issued", issued), ("Request Studied", studied)):
        for parent in subset:
            item = activity.setdefault(parent["doc_no"], {
                "No.": parent["doc_no"], "Inspection Operation": "Inspection Request",
                "Equipment": parent.get("equip") or "",
                "Work Request": parent.get("wr_no") or "",
                "Activity Date": (
                    parent.get("doc_date") if event == "Request Issued"
                    else parent.get("studied_at") or parent.get("doc_date")
                ) or "",
                "Stage": parent.get("stage_ar") or "", "Activities": []})
            item["Activities"].append(event)
    for event, subset, date_key in (
        ("Report Submitted", submitted, "submitted_at"),
        ("Report Sent", sent, "sent_at"),
    ):
        for parent, report in subset:
            requirement = next(
                (x for x in parent.get("inspection_requirements", [])
                 if x.get("id") == report.get("requirement_id")), {}
            )
            operation = db.INSP_TYPES.get(requirement.get("type"), requirement.get("type") or "Inspection")
            item = activity.setdefault(report.get("report_no"), {
                "No.": report.get("report_no") or parent["doc_no"],
                "Inspection Operation": operation + (
                    f" — {requirement['detail']}" if requirement.get("detail") else ""
                ),
                "Equipment": parent.get("equip") or "",
                "Work Request": parent.get("wr_no") or "",
                "Activity Date": report.get(date_key) or "",
                "Stage": "Submitted" if event == "Report Submitted" else "Sent",
                "Activities": []})
            if event == "Report Sent":
                item["Stage"] = "Sent"
                item["Activity Date"] = report.get(date_key) or item["Activity Date"]
            item["Activities"].append(event)
    report_rows = [dict(x, Activities="; ".join(x["Activities"])) for x in activity.values()]
    activity_columns = ["No.", "Inspection Operation", "Equipment", "Work Request", "Activity Date", "Stage", "Activities"]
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
        df_activity.to_excel(writer, sheet_name="Inspection_Daily_Activity", index=False, startrow=6)
        df_open.to_excel(writer, sheet_name="Inspection_Open_Requests", index=False, startrow=6)

    from openpyxl import load_workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.drawing.image import Image as ExcelImage
    from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, OneCellAnchor
    from openpyxl.drawing.xdr import XDRPositiveSize2D
    from openpyxl.utils.units import pixels_to_EMU
    from PIL import Image as PILImage
    import os
    import tempfile

    output.seek(0)
    workbook = load_workbook(output)
    # Decode the repository's approved 3D company logo and convert WebP to PNG
    # because openpyxl embeds PNG/JPEG images, not WebP files.
    logo_bytes = base64.b64decode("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")
    # openpyxl closes file-like image objects during initialization.
    # Keep a temporary PNG file available until workbook.save() has finished.
    logo_png = BytesIO()
    logo = PILImage.open(BytesIO(logo_bytes)).convert("RGBA")
    # Trim transparent padding so Excel does not display a large empty logo box.
    bounds = logo.getchannel("A").getbbox()
    if bounds:
        logo = logo.crop(bounds)
    logo.save(logo_png, format="PNG")
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as logo_file:
        logo_file.write(logo_png.getvalue())
        logo_path = logo_file.name

    sheet_titles = {
        "Inspection_Daily_Activity": "INSPECTION DAILY ACTIVITY",
        "Inspection_Open_Requests": "INSPECTION OPEN REQUESTS",
    }
    for sheet_name, report_title in sheet_titles.items():
        ws = workbook[sheet_name]
        last_col = max(ws.max_column, 1)
        last_letter = get_column_letter(last_col)
        # Auto-fit table columns first so the header remains centered after resizing.
        for column_cells in ws.columns:
            column_letter = get_column_letter(column_cells[0].column)
            max_length = max((len(str(cell.value or "")) for cell in column_cells), default=10)
            ws.column_dimensions[column_letter].width = min(max(max_length + 2, 14), 42)

        total_width_px = sum(
            int((ws.column_dimensions[get_column_letter(col)].width or 8.43) * 7 + 5)
            for col in range(1, last_col + 1)
        )
        # Place the logo immediately to the left of the centered company names.
        logo_width = 56
        logo_height = 56
        logo_x = max(0, total_width_px // 2 - 160)
        col_index = 0
        x_remaining = logo_x
        while col_index < last_col:
            col_width = int((ws.column_dimensions[get_column_letter(col_index + 1)].width or 8.43) * 7 + 5)
            if x_remaining < col_width:
                break
            x_remaining -= col_width
            col_index += 1

        logo_image = ExcelImage(logo_path)
        logo_image.width = logo_width
        logo_image.height = logo_height
        logo_image.anchor = OneCellAnchor(
            _from=AnchorMarker(col=col_index, colOff=pixels_to_EMU(x_remaining), row=0, rowOff=0),
            ext=XDRPositiveSize2D(cx=pixels_to_EMU(logo_width), cy=pixels_to_EMU(logo_height)),
        )
        ws.add_image(logo_image)

        metadata = [
            "LIBYAN EMIRATI REFINING COMPANY",
            "الشركة الليبية الإماراتية لتكرير النفط",
            "Department: Technical Inspection",
            report_title,
            f"Report Date: {day}",
        ]
        for row_number, value in enumerate(metadata, start=1):
            ws.merge_cells(start_row=row_number, start_column=1, end_row=row_number, end_column=last_col)
            cell = ws.cell(row=row_number, column=1, value=value)
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.font = Font(bold=True, size=13 if row_number in (1, 2, 4) else 10)
            if row_number == 4:
                cell.fill = PatternFill("solid", fgColor="DCE6D0")
            ws.row_dimensions[row_number].height = 21 if row_number in (1, 2) else 15
        ws.row_dimensions[6].height = 8
        for cell in ws[7]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="49633B")
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.freeze_panes = "A8"
        if ws.max_row >= 7 and ws.max_column:
            ws.auto_filter.ref = f"A7:{last_letter}{ws.max_row}"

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
        ws.print_title_rows = "7:7"
        ws.print_area = f"A1:{last_letter}{max(ws.max_row, 7)}"
        ws.print_options.horizontalCentered = True
        ws.oddFooter.center.text = "Page &P of &N"
        ws.oddFooter.center.size = 8
        ws.sheet_view.showGridLines = False

        ws.sheet_view.showGridLines = False

    final_output = BytesIO()
    try:
        workbook.save(final_output)
    finally:
        os.unlink(logo_path)

    st.download_button(
        "Download Daily Inspection Report (Excel)",
        final_output.getvalue(),
        file_name=f"Inspection_Daily_Report_{day}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
