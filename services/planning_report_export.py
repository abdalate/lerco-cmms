"""Excel export for the Planning & Programming period report."""
from io import BytesIO

from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


_THIN = Side(style="thin", color="000000")
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)
_HEADER = PatternFill("solid", fgColor="D9D9D9")
_TITLE = Font(bold=True, size=14)
_BOLD = Font(bold=True)


def _sheet(wb, name, title, start_date, end_date, headers, rows, widths=None):
    ws = wb.create_sheet(name)
    ws.append([title])
    ws["A1"].font = _TITLE
    ws.append([f"Reporting period: {start_date} to {end_date}"])
    ws["A2"].font = Font(italic=True, size=10)
    ws.append(headers)
    for cell in ws[3]:
        cell.font = _BOLD
        cell.fill = _HEADER
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = _BORDER
    for row in rows:
        ws.append([_value(value) for value in row])
    for row in ws.iter_rows(min_row=4, max_row=ws.max_row, max_col=len(headers)):
        for cell in row:
            cell.border = _BORDER
            cell.alignment = Alignment(vertical="top", wrap_text=True)
    if widths:
        for index, width in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(index)].width = width
    else:
        for index in range(1, len(headers) + 1):
            ws.column_dimensions[get_column_letter(index)].width = 20
    ws.freeze_panes = "A4"
    ws.auto_filter.ref = f"A3:{get_column_letter(len(headers))}{max(3, ws.max_row)}"
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.page_setup.blackAndWhite = True
    ws.sheet_view.showGridLines = False
    return ws


def _value(value):
    return "" if value is None else value


def _add_bar_chart(ws, title, category_col, value_col, first_row, last_row, anchor):
    if last_row < first_row:
        return
    chart = BarChart()
    chart.type = "bar"
    chart.style = 10
    chart.title = title
    chart.y_axis.title = "Category"
    chart.x_axis.title = "Count / Hours"
    chart.height = 7
    chart.width = 13
    data = Reference(ws, min_col=value_col, min_row=3, max_row=last_row)
    categories = Reference(ws, min_col=category_col, min_row=first_row, max_row=last_row)
    chart.add_data(data, titles_from_data=True)
    chart.set_categories(categories)
    chart.legend = None
    ws.add_chart(chart, anchor)


def build_planning_report_xlsx(report):
    """Build a print-friendly workbook from the shared Planning report payload."""
    wb = Workbook()
    summary = wb.active
    summary.title = "Executive Summary"
    summary.append(["Maintenance Activities Report"])
    summary["A1"].font = _TITLE
    summary.append(["Planning & Programming Department"])
    summary.append([f"Reporting period: {report['start_date']} to {report['end_date']}"])
    summary.append([])
    summary.append(["Key Indicator", "Value"])
    summary_rows = [
        ("Total Work Orders", report["work_orders"]["total"]),
        ("Completed Work Orders", sum(
            row["wo_count"] for row in report["execution_status"]["overview"]
            if row["status"] == "Complete"
        )),
        ("Job Cards", report["job_cards"]["total"]),
        ("Maintenance Actual Hours", report["man_hours"]["total"]["actual_hours"]),
        ("Maintenance Available Hours", report["man_hours"]["total"]["available_hours"]
         if report["man_hours"]["total"]["available_hours"] is not None else "Unavailable"),
        ("Service Requests", report["service_requests"]["total"]),
        ("Annual Maintenance Plan Completion (%)",
         report["annual_plans"]["maintenance"]["completion_percentage"]),
        ("Annual Inspection Plan Completion (%)",
         report["annual_plans"]["inspection"]["completion_percentage"]),
    ]
    for row in summary_rows:
        summary.append(list(row))
    for cell in summary[5]:
        cell.font = _BOLD
        cell.fill = _HEADER
        cell.border = _BORDER
    for row in summary.iter_rows(min_row=6, max_row=summary.max_row, max_col=2):
        for cell in row:
            cell.border = _BORDER
    summary.column_dimensions["A"].width = 48
    summary.column_dimensions["B"].width = 24
    summary.sheet_view.showGridLines = False
    summary.page_setup.orientation = "portrait"
    summary.page_setup.fitToWidth = 1
    summary.page_setup.fitToHeight = 1
    summary.page_setup.blackAndWhite = True
    summary.sheet_properties.pageSetUpPr.fitToPage = True

    _sheet(
        wb, "Work Orders", "Work Orders & Job Cards",
        report["start_date"], report["end_date"],
        ["Plan Group", "Maintenance Type", "Department", "Work Orders", "Actual Hours"],
        [[r["plan_group"], r["maintenance_type"], r["department_name"],
          r["wo_count"], r["actual_hours"]] for r in report["work_orders"]["breakdown"]],
        [30, 26, 22, 14, 16],
    )
    _sheet(
        wb, "Job Cards", "Production Job Cards",
        report["start_date"], report["end_date"],
        ["Total Job Cards", "Completed", "Not Completed", "Actual Man-Hours"],
        [[report["job_cards"]["total"], report["job_cards"]["successfully_completed"],
          report["job_cards"]["unsuccessful_or_not_completed"],
          report["job_cards"]["actual_man_hours"]]],
        [22, 18, 20, 22],
    )
    _sheet(
        wb, "Maintenance Hours", "Maintenance Man-Hours",
        report["start_date"], report["end_date"],
        ["Department", "Available Hours", "Actual Hours", "Overtime Hours",
         "Contractor Hours", "Normal Days", "Missing Manpower Days"],
        [[r["department_name"], r["available_hours"] if r["available_hours"] is not None else "Unavailable", r["actual_hours"],
          r["overtime_hours"], r["wo_contractor_hours"], r["normal_days"],
          r["missing_manpower_days"]] for r in report["man_hours"]["departments"]]
        + [[report["man_hours"]["total"]["department_name"],
            report["man_hours"]["total"]["available_hours"]
            if report["man_hours"]["total"]["available_hours"] is not None else "Unavailable",
            report["man_hours"]["total"]["actual_hours"],
            report["man_hours"]["total"]["overtime_hours"],
            report["man_hours"]["total"]["wo_contractor_hours"], "",
            report["man_hours"]["total"]["missing_manpower_days"]]],
        [22, 18, 18, 18, 18, 14, 22],
    )
    _sheet(
        wb, "Execution Status", "Work Order Execution Status",
        report["start_date"], report["end_date"],
        ["Status", "Work Orders", "Percentage", "Actual Hours"],
        [[r["status"], r["wo_count"], r["percentage"], r["actual_hours"]]
         for r in report["execution_status"]["overview"]]
        + [[f"Carryover — {r['status']}", r["wo_count"], "", ""]
           for r in report["execution_status"]["carryover_open"]],
        [34, 16, 16, 18],
    )
    _sheet(
        wb, "Services & Materials", "Service Requests, Materials & Spare Parts",
        report["start_date"], report["end_date"],
        ["Record Type", "Document No.", "Department", "Stock No.", "Description",
         "Unit", "Issued", "Returned", "Net", "Date"],
        [[r["source_type"], r["document_no"], r["department_name"], r["stock_no"],
          r["description"], r["unit"], r["issued_quantity"], r["returned_quantity"],
          r["net_quantity"], r["date"]] for r in report["materials"]["issues"]],
        [18, 20, 22, 16, 34, 12, 12, 12, 12, 16],
    )
    _sheet(
        wb, "Annual Plans", "Annual Maintenance & Inspection Plans",
        report["start_date"], report["end_date"],
        ["Plan", "Planned Items", "Completed Items", "Not Completed",
         "Overdue Items", "Completion Rate (%)"],
        [[label, plan["total_items"], plan["completed"], plan["not_completed"],
          plan["overdue_items"], plan["completion_percentage"]]
         for label, plan in (
             ("Annual Maintenance Plan", report["annual_plans"]["maintenance"]),
             ("Annual Inspection Plan", report["annual_plans"]["inspection"]),
         )],
        [32, 16, 18, 18, 16, 20],
    )

    _sheet(
        wb, "Service Requests", "Service Request Register",
        report["start_date"], report["end_date"],
        ["Document No.", "Date", "Service Type", "Status", "Requesting Department",
         "Beneficiary Department", "Annual Plan Linked", "Delivery Evaluation"],
        [[r["document_no"], r["date"], r["service_type"], r["status"],
          r["requesting_department"], r["beneficiary_department"],
          "Yes" if r["plan_linked"] else "No", r["delivery_evaluation"]]
         for r in report["service_requests"]["requests"]],
        [20, 16, 24, 18, 24, 24, 18, 24],
    )
    _sheet(
        wb, "Significant Activities", "Significant Maintenance Activities",
        report["start_date"], report["end_date"],
        ["Document No.", "Document Type", "Date", "Department", "Description",
         "Status", "Actual Hours"],
        [[r["document_no"], r["document_type"], r["date"], r["department_name"],
          r["description"], r["status"], r["actual_hours"]]
         for r in report["significant_activities"]["individual_works"]]
        + [[r["group_no"], "Work Group", "", ", ".join(r["department_names"]),
            r["title"], r["status"], ""] for r in report["significant_activities"]["work_groups"]]
        + [[r["report_no"], "Inspection Report", r["date"], "", r["findings"],
            r["status"], ""] for r in report["significant_activities"]["inspection_findings"]],
        [20, 20, 16, 22, 52, 18, 16],
    )
    _sheet(
        wb, "Planning Notes", "Planning Notes & Important Decisions",
        report["start_date"], report["end_date"],
        ["Date", "Plan Item", "Planning Note", "Recorded By"],
        [[r["date"], r["plan_code"], r["note"], r["actor"]]
         for r in report["planning_notes"]],
        [18, 22, 70, 28],
    )

    _sheet(
        wb, "Material Unavailability", "Recorded Material Unavailability",
        report["start_date"], report["end_date"],
        ["Work Order", "Department", "Date", "Recorded Reason"],
        [[r["document_no"], r["department_name"], r["date"], r["reason"]]
         for r in report["materials"]["recorded_unavailability"]],
        [22, 24, 22, 64],
    )

    # Visual summaries accompany the source values; detailed registers remain tabular.
    _add_bar_chart(wb["Work Orders"], "Work Orders by Department", 3, 4, 4,
                   3 + len(report["work_orders"]["breakdown"]), "G3")
    _add_bar_chart(wb["Job Cards"], "Job Card Outcomes", 1, 2, 4, 5, "F3")
    _add_bar_chart(wb["Maintenance Hours"], "Available vs Actual Hours", 1, 2, 4,
                   3 + len(report["man_hours"]["departments"]), "I3")
    _add_bar_chart(wb["Execution Status"], "Work Order Status", 1, 2, 4,
                   3 + len(report["execution_status"]["overview"]), "F3")
    _add_bar_chart(wb["Annual Plans"], "Annual Plan Completion", 1, 3, 4, 5, "H3")

    # Service Request status and manually recorded delivery quality.
    sr_ws = wb["Service Requests"]
    sr_statuses = report["service_requests"]["statuses"]
    sr_ws["J3"] = "Service Request Status"
    sr_ws["K3"] = "Requests"
    for cell in (sr_ws["J3"], sr_ws["K3"]):
        cell.font = _BOLD
        cell.fill = _HEADER
        cell.border = _BORDER
    for row_index, (label, count) in enumerate(sr_statuses.items(), 4):
        sr_ws.cell(row_index, 10, label)
        sr_ws.cell(row_index, 11, count)
    _add_bar_chart(sr_ws, "Service Request Status", 10, 11, 4,
                   3 + len(sr_statuses), "M3")
    evaluation = report["service_requests"]["delivery_evaluation"]
    sr_ws["J13"] = "Delivery Evaluation"
    sr_ws["K13"] = "Requests"
    for cell in (sr_ws["J13"], sr_ws["K13"]):
        cell.font = _BOLD
        cell.fill = _HEADER
        cell.border = _BORDER
    sr_ws["J14"] = "Service Delivered on Time"
    sr_ws["K14"] = evaluation["on_time"]
    sr_ws["J15"] = "Service Delayed"
    sr_ws["K15"] = evaluation["delayed"]
    sr_ws["J16"] = "Not Evaluated"
    sr_ws["K16"] = report["service_requests"]["total"] - evaluation["total_evaluated"]
    _add_bar_chart(sr_ws, "Service Delivery Evaluation", 10, 11, 14, 16, "M18")

    # Material issue quantities are separated by department and unit.
    mat_ws = wb["Services & Materials"]
    mat_ws["L3"] = "Department / Unit"
    mat_ws["M3"] = "Net Quantity"
    for cell in (mat_ws["L3"], mat_ws["M3"]):
        cell.font = _BOLD
        cell.fill = _HEADER
        cell.border = _BORDER
    for row_index, item in enumerate(report["materials"]["by_department"], 4):
        mat_ws.cell(row_index, 12, f'{item["department_name"]} / {item["unit"]}')
        mat_ws.cell(row_index, 13, item["net_quantity"])
    _add_bar_chart(mat_ws, "Net Material Issues by Department / Unit", 12, 13, 4,
                   3 + len(report["materials"]["by_department"]), "O3")

    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
