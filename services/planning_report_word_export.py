"""Dependency-free Word export for the Planning & Programming period report."""
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile
from xml.sax.saxutils import escape


_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def _p(text="", style=None, page_break=False):
    style_xml = f'<w:pStyle w:val="{style}"/>' if style else ""
    break_xml = '<w:br w:type="page"/>' if page_break else ""
    value = escape("" if text is None else str(text))
    return (
        "<w:p><w:pPr>" + style_xml + "</w:pPr><w:r>" + break_xml
        + f'<w:t xml:space="preserve">{value}</w:t>'
        + "</w:r></w:p>"
    )


def _table(headers, rows):
    border = (
        '<w:tblBorders><w:top w:val="single" w:sz="4"/>'
        '<w:left w:val="single" w:sz="4"/><w:bottom w:val="single" w:sz="4"/>'
        '<w:right w:val="single" w:sz="4"/><w:insideH w:val="single" w:sz="4"/>'
        '<w:insideV w:val="single" w:sz="4"/></w:tblBorders>'
    )

    def cell(value, header=False):
        fill = '<w:shd w:fill="D9E1F2"/>' if header else ""
        bold = "<w:b/>" if header else ""
        text = escape("" if value is None else str(value))
        return (
            "<w:tc><w:tcPr>" + fill + "</w:tcPr><w:p><w:r><w:rPr>"
            + bold + "</w:rPr>" + f'<w:t xml:space="preserve">{text}</w:t>'
            + "</w:r></w:p></w:tc>"
        )

    all_rows = [headers] + list(rows)
    body = "".join(
        "<w:tr>" + "".join(cell(value, index == 0) for value in row) + "</w:tr>"
        for index, row in enumerate(all_rows)
    )
    return (
        "<w:tbl><w:tblPr><w:tblW w:w=\"0\" w:type=\"auto\"/>"
        + border + "</w:tblPr>" + body + "</w:tbl>"
    )


def _bar_chart(title, rows, label_key, value_key):
    values = [(str(row.get(label_key, "")), max(0, float(row.get(value_key) or 0)))
              for row in rows]
    if not values:
        return _p("No recorded data.")
    maximum = max((value for _, value in values), default=0)
    chart_rows = []
    for label, value in values:
        length = 0 if maximum <= 0 else max(1, round(24 * value / maximum))
        bar = "■" * length
        chart_rows.append([label, bar, f"{value:g}"])
    return _table(["Category", "Relative magnitude", "Value"], chart_rows)


def build_planning_report_docx(report):
    """Build a valid Word document from the same payload used by the screen and Excel."""
    parts = [
        _p("Maintenance Activities Report", "Title"),
        _p("Planning & Programming Department", "Subtitle"),
        _p(f"Reporting period: {report['start_date']} to {report['end_date']}"),
        _p("Executive Summary", "Heading1"),
    ]
    total_hours = report["man_hours"]["total"]
    available = total_hours["available_hours"]
    utilization = (
        f"{100 * total_hours['actual_hours'] / available:.1f}%"
        if available not in (None, 0) else "Unavailable"
    )
    completed = sum(
        row["wo_count"] for row in report["execution_status"]["overview"]
        if row["status"] == "Complete"
    )
    planned_total = (
        report["annual_plans"]["maintenance"]["total_items"]
        + report["annual_plans"]["inspection"]["total_items"]
    )
    completed_plan_total = (
        report["annual_plans"]["maintenance"]["completed"]
        + report["annual_plans"]["inspection"]["completed"]
    )
    plan_completion = (
        f"{100 * completed_plan_total / planned_total:.1f}%"
        if planned_total else "Unavailable"
    )
    parts.append(_table(
        ["Key Indicator", "Value"],
        [
            ["Total Work Orders", report["work_orders"]["total"]],
            ["Completed Work Orders", completed],
            ["Maintenance Hours Utilization", utilization],
            ["Annual Plans Completion Rate", plan_completion],
        ],
    ))
    parts.append(_p("Executive status distribution", "Heading2"))
    parts.append(_bar_chart(
        "Work Order status", report["execution_status"]["overview"], "status", "wo_count"
    ))

    parts.extend([
        _p("Work Orders & Job Cards", "Heading1", True),
        _table(
            ["Plan Group", "Maintenance Type", "Department", "Work Orders", "Actual Hours"],
            [[r["plan_group"], r["maintenance_type"], r["department_name"],
              r["wo_count"], r["actual_hours"]]
             for r in report["work_orders"]["breakdown"]],
        ),
        _bar_chart("Work Orders by department", report["work_orders"]["breakdown"],
                   "department_name", "wo_count"),
        _table(
            ["Job Cards", "Completed", "Not Completed", "Actual Man-Hours"],
            [[report["job_cards"]["total"], report["job_cards"]["successfully_completed"],
              report["job_cards"]["unsuccessful_or_not_completed"],
              report["job_cards"]["actual_man_hours"]]],
        ),
        _p("Maintenance Man-Hours", "Heading1", True),
        _table(
            ["Department", "Available Hours", "Actual Hours", "Overtime", "Contractor Hours"],
            [[r["department_name"], r["available_hours"] if r["available_hours"] is not None else "Unavailable", r["actual_hours"],
              r["overtime_hours"], r["wo_contractor_hours"]]
             for r in report["man_hours"]["departments"]]
            + [[total_hours["department_name"], total_hours["available_hours"],
                total_hours["actual_hours"], total_hours["overtime_hours"],
                total_hours["wo_contractor_hours"]]],
        ),
        _bar_chart("Actual maintenance hours by department", report["man_hours"]["departments"],
                   "department_name", "actual_hours"),
        _p("Work Order Execution Status", "Heading2"),
        _table(
            ["Status", "Work Orders", "Percentage", "Actual Hours"],
            [[r["status"], r["wo_count"], f"{r['percentage']}%", r["actual_hours"]]
             for r in report["execution_status"]["overview"]],
        ),
        _table(
            ["Open Work Orders Carried Over from Earlier Periods", "Count"],
            [[r["status"], r["wo_count"]]
             for r in report["execution_status"]["carryover_open"]],
        ),
    ])

    parts.extend([
        _p("Service Requests & Materials", "Heading1", True),
        _bar_chart("Service Request status", [
            {"status": key, "count": value}
            for key, value in report["service_requests"]["statuses"].items()
        ], "status", "count"),
        _table(
            ["Service Request Status", "Count"],
            [[key, value] for key, value in report["service_requests"]["statuses"].items()],
        ),
        _table(
            ["Document No.", "Date", "Service Type", "Status", "Requesting Department",
             "Beneficiary Department", "Delivery Evaluation"],
            [[r["document_no"], r["date"], r["service_type"], r["status"],
              r["requesting_department"], r["beneficiary_department"],
              r["delivery_evaluation"]]
             for r in report["service_requests"]["requests"]],
        ),
        _p("Service Delivery Evaluation", "Heading2"),
        _bar_chart("Service delivery evaluation", [
            {"evaluation": "Service Delivered on Time",
             "count": report["service_requests"]["delivery_evaluation"]["on_time"]},
            {"evaluation": "Service Delayed",
             "count": report["service_requests"]["delivery_evaluation"]["delayed"]},
        ], "evaluation", "count"),
        _table(
            ["Delivered on Time", "Delayed", "Total Evaluated"],
            [[report["service_requests"]["delivery_evaluation"]["on_time"],
              report["service_requests"]["delivery_evaluation"]["delayed"],
              report["service_requests"]["delivery_evaluation"]["total_evaluated"]]],
        ),
        _p("Materials & Spare Parts", "Heading2"),
        _table(
            ["Source", "Document No.", "Department", "Stock No.", "Description",
             "Unit", "Issued", "Returned", "Net"],
            [[r["source_type"], r["document_no"], r["department_name"], r["stock_no"],
              r["description"], r["unit"], r["issued_quantity"], r["returned_quantity"],
              r["net_quantity"]] for r in report["materials"]["issues"]],
        ),
        _p(
            f"Recorded material unavailability events: {report['materials']['unavailability_count']}"
        ),
        _table(
            ["Work Order", "Department", "Date", "Recorded Reason"],
            [[r["document_no"], r["department_name"], r["date"], r["reason"]]
             for r in report["materials"]["recorded_unavailability"]],
        ),
    ])

    significant = report["significant_activities"]
    parts.extend([
        _p("Significant Maintenance Activities", "Heading1", True),
        _table(
            ["Document", "Type", "Date", "Department", "Description", "Status", "Hours"],
            [[r["document_no"], r["document_type"], r["date"], r["department_name"],
              r["description"], r["status"], r["actual_hours"]]
             for r in significant["individual_works"]],
        ),
        _table(
            ["Work Group", "Title", "Departments", "Work Orders", "Completion (%)"],
            [[r["group_no"], r["title"], ", ".join(r["department_names"]),
              r["wo_count"], r["completion_percentage"]]
             for r in significant["work_groups"]],
        ),
        _table(
            ["Inspection Report", "Date", "Equipment", "Scope", "Findings", "Recommendations"],
            [[r["report_no"], r["date"], r["equipment"], r["scope"],
              r["findings"], r["recommendations"]]
             for r in significant["inspection_findings"]],
        ),
        _p("Annual Maintenance & Inspection Plans", "Heading1", True),
        _bar_chart("Annual plan completed items", [
            {"plan": label, "completed": plan["completed"]}
            for label, plan in (
                ("Annual Maintenance Plan", report["annual_plans"]["maintenance"]),
                ("Annual Inspection Plan", report["annual_plans"]["inspection"]),
            )
        ], "plan", "completed"),
        _table(
            ["Plan", "Planned", "Completed", "Not Completed", "Overdue", "Completion (%)"],
            [[label, plan["total_items"], plan["completed"], plan["not_completed"],
              plan["overdue_items"], plan["completion_percentage"]]
             for label, plan in (
                 ("Annual Maintenance Plan", report["annual_plans"]["maintenance"]),
                 ("Annual Inspection Plan", report["annual_plans"]["inspection"]),
             )],
        ),
        _p("Planning Notes / Important Decisions", "Heading1"),
        _table(
            ["Date", "Plan Item", "Planning Note", "Recorded By"],
            [[r["date"], r["plan_code"], r["note"], r["actor"]]
             for r in report["planning_notes"]],
        ),
    ])

    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{_W}"><w:body>'
        + "".join(parts)
        + '<w:sectPr><w:pgSz w:w="16838" w:h="11906" w:orient="landscape"/>'
        '<w:pgMar w:top="720" w:right="720" w:bottom="720" w:left="720"/>'
        '</w:sectPr></w:body></w:document>'
    )
    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:styles xmlns:w="{_W}">'
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal">'
        '<w:name w:val="Normal"/><w:rPr><w:sz w:val="18"/></w:rPr></w:style>'
        '<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/>'
        '<w:rPr><w:b/><w:sz w:val="32"/></w:rPr></w:style>'
        '<w:style w:type="paragraph" w:styleId="Subtitle"><w:name w:val="Subtitle"/>'
        '<w:rPr><w:i/><w:sz w:val="22"/></w:rPr></w:style>'
        '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/>'
        '<w:rPr><w:b/><w:sz w:val="26"/></w:rPr></w:style>'
        '<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/>'
        '<w:rPr><w:b/><w:sz w:val="22"/></w:rPr></w:style>'
        '</w:styles>'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
        '</Types>'
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        '</Relationships>'
    )
    document_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        '</Relationships>'
    )
    buffer = BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as package:
        package.writestr("[Content_Types].xml", content_types)
        package.writestr("_rels/.rels", root_rels)
        package.writestr("word/document.xml", document_xml)
        package.writestr("word/styles.xml", styles_xml)
        package.writestr("word/_rels/document.xml.rels", document_rels)
    return buffer.getvalue()
