"""Reporting page: maintenance date-range reports and other department monthly reports."""
import calendar


def render_monthly_report(*, st, pd, date, role, planning_departments, production_departments,
                          db, monthly_report, monthly_index_series, report_builder,
                          render_kpi_cards, show_df, table_height, show_blank, actor_name=None,
                          maintenance_period_report=None, period_report_builder=None):
    st.subheader("Reports")
    today = date.today()

    if role == "PLN":
        report_options = (
            ["PLN"] + list(planning_departments) + list(production_departments)
            + ["INSP", "ALL-MAINT"]
        )
        dept_col = st.columns([2, 6])[1]
        dept = dept_col.selectbox(
            "Report for", report_options,
            format_func=lambda code: (
                "Consolidated Maintenance — Management" if code == "ALL-MAINT"
                else db.dept_en(code)
            ),
            key="mr_dept",
        )
    else:
        dept = role

    # Planning & Programming's management report is separate from each department's
    # own period report. It consumes the shared, read-only report data engine.
    if dept == "PLN":
        from services.planning_report_data import build_report
        from services.reporting_periods import resolve_reporting_period

        st.caption("Maintenance Activities Report — Planning & Programming Department")
        period_type = st.selectbox(
            "Reporting period",
            ["Monthly", "Quarterly", "Half-yearly", "Annual"],
            key="planning_report_period_type",
        )
        year = int(st.number_input(
            "Year", min_value=2000, max_value=2100, value=today.year,
            step=1, key="planning_report_year",
        ))
        period_kwargs = {"year": year}
        if period_type == "Monthly":
            month = int(st.selectbox(
                "Month", list(range(1, 13)), index=today.month - 1,
                format_func=lambda value: calendar.month_name[value],
                key="planning_report_month",
            ))
            period_kwargs["month"] = month
            period_key = "monthly"
        elif period_type == "Quarterly":
            period_kwargs["quarter"] = int(st.selectbox(
                "Quarter", [1, 2, 3, 4],
                index=(today.month - 1) // 3,
                format_func=lambda value: f"Q{value}",
                key="planning_report_quarter",
            ))
            period_key = "quarterly"
        elif period_type == "Half-yearly":
            period_kwargs["half_year"] = int(st.selectbox(
                "Half-year", [1, 2],
                index=0 if today.month <= 6 else 1,
                format_func=lambda value: f"H{value}",
                key="planning_report_half_year",
            ))
            period_key = "half_yearly"
        else:
            period_key = "annual"

        start_date, end_date = resolve_reporting_period(today, period_key, **period_kwargs)
        st.caption(f"Reporting period: {start_date.isoformat()} to {end_date.isoformat()}")
        rep = build_report(start_date, end_date)

        st.markdown("## Executive Summary")
        wo_total = rep["work_orders"]["total"]
        wo_completed = sum(
            row["wo_count"] for row in rep["execution_status"]["overview"]
            if row["status"] == "Complete"
        )
        total_hours = rep["man_hours"]["total"]
        utilization = (
            round(100 * total_hours["actual_hours"] / total_hours["available_hours"], 1)
            if total_hours["available_hours"] not in (None, 0) else None
        )
        maintenance_plan = rep["annual_plans"]["maintenance"]
        inspection_plan = rep["annual_plans"]["inspection"]
        planned_total = maintenance_plan["total_items"] + inspection_plan["total_items"]
        completed_total = maintenance_plan["completed"] + inspection_plan["completed"]
        plan_completion = (
            f"{round(100 * completed_total / planned_total, 1)}%"
            if planned_total else "—"
        )
        kpi_values = [
            ("Total Work Orders", wo_total),
            ("Completed Work Orders", wo_completed),
            ("Maintenance Hours Utilization", "—" if utilization is None else f"{utilization}%"),
            ("Annual Plans Completion Rate", plan_completion),
        ]
        kpi_cols = st.columns(4)
        for column, (label, value) in zip(kpi_cols, kpi_values):
            column.metric(label, value)

        st.markdown("## Work Orders & Job Cards")
        wo_breakdown = rep["work_orders"]["breakdown"]
        if wo_breakdown:
            wo_chart = pd.DataFrame([{
                "Department": row["department_name"],
                "Work Orders": row["wo_count"],
            } for row in wo_breakdown])
            st.bar_chart(wo_chart, x="Department", y="Work Orders", horizontal=True)
        else:
            st.caption("No Work Orders were recorded for the selected period.")
        jc = rep["job_cards"]
        if jc["total"]:
            jc_chart = pd.DataFrame([
                {"Outcome": "Completed", "Job Cards": jc["successfully_completed"]},
                {"Outcome": "Not Completed", "Job Cards": jc["unsuccessful_or_not_completed"]},
            ])
            st.bar_chart(jc_chart, x="Outcome", y="Job Cards")
        else:
            st.caption("No Job Cards were recorded for the selected period.")

        st.markdown("## Maintenance Man-Hours")
        manpower_rows = []
        for item in rep["man_hours"]["departments"] + [rep["man_hours"]["total"]]:
            available = item["available_hours"]
            actual = item["actual_hours"]
            manpower_rows.append({
                "Department": item["department_name"],
                "Available Hours": "Unavailable" if available is None else available,
                "Actual Hours": actual,
                "Utilization (%)": (
                    "—" if available in (None, 0) else round(100 * actual / available, 1)
                ),
                "Overtime Hours": item["overtime_hours"],
            })
        hours_chart = pd.DataFrame([{
            "Department": row["Department"],
            "Available Hours": row["Available Hours"] if isinstance(row["Available Hours"], (int, float)) else 0,
            "Actual Hours": row["Actual Hours"],
        } for row in manpower_rows if row["Department"] != "Total"])
        if not hours_chart.empty:
            st.bar_chart(hours_chart, x="Department", y=["Available Hours", "Actual Hours"])
        if utilization is not None:
            st.caption(f"Overall maintenance-hours utilization: {utilization:.1f}%")
        else:
            st.caption("Overall maintenance-hours utilization: unavailable.")
        for note in rep["man_hours"]["notes"]:
            st.caption(note)

        st.markdown("## Work Order Execution Status")
        st.caption("Status percentages cover Work Orders issued during the selected period and earlier Work Orders completed during it. Open Work Orders carried over from earlier periods are listed separately.")
        status_rows = [
            {"Status": row["status"], "Work Orders": row["wo_count"],
             "Percentage": row["percentage"]}
            for row in rep["execution_status"]["overview"] if row["wo_count"]
        ]
        if status_rows:
            status_df = pd.DataFrame(status_rows)
            st.bar_chart(status_df, x="Status", y="Work Orders", horizontal=True)
            st.caption(" · ".join(
                f'{row["Status"]}: {row["Work Orders"]} ({row["Percentage"]}%)'
                for row in status_rows
            ))
        else:
            st.caption("No Work Orders were recorded for the selected reporting scope.")

        carryover = rep["execution_status"]["carryover_open"]
        if carryover:
            st.caption("Open Work Orders carried over from earlier reporting periods (excluded from the period status percentages).")
            st.dataframe(pd.DataFrame(carryover), hide_index=True, width="stretch")

        st.markdown("## Service Requests")
        service_status = rep["service_requests"]["statuses"]
        service_status_df = pd.DataFrame([
            {"Status": label, "Requests": count}
            for label, count in service_status.items() if count
        ])
        if not service_status_df.empty:
            st.bar_chart(service_status_df, x="Status", y="Requests", horizontal=True)
        else:
            st.caption("No Service Requests were recorded for the selected period.")
        if rep["service_requests"]["requests"]:
            st.dataframe(pd.DataFrame([{
                "Service Request": item["document_no"],
                "Date": item["date"],
                "Service Type": item["service_type"],
                "Status": item["status"],
                "Delivery Evaluation": item["delivery_evaluation"],
                "Requesting Department": item["requesting_department"],
                "Beneficiary Department": item["beneficiary_department"],
            } for item in rep["service_requests"]["requests"]]), hide_index=True, width="stretch")
        evaluation = rep["service_requests"]["delivery_evaluation"]
        evaluation_df = pd.DataFrame([
            {"Evaluation": "Service Delivered on Time", "Requests": evaluation["on_time"]},
            {"Evaluation": "Service Delayed", "Requests": evaluation["delayed"]},
        ])
        if evaluation["total_evaluated"]:
            st.bar_chart(evaluation_df, x="Evaluation", y="Requests", horizontal=True)
            st.caption(
                f'Evaluated: {evaluation["total_evaluated"]} · '
                f'Not evaluated: {rep["service_requests"]["total"] - evaluation["total_evaluated"]}'
            )
        else:
            st.caption("No completed Service Requests have a delivery evaluation.")

        st.markdown("## Materials & Spare Parts")
        material_data = rep["materials"]
        material_cols = st.columns(3)
        material_cols[0].metric("Material Issue Lines", material_data["total_issue_lines"])
        material_cols[1].metric("Supported Documents", material_data["supported_documents"])
        material_cols[2].metric("Recorded Material Unavailability", material_data["unavailability_count"])
        if material_data["by_department"]:
            material_dept_df = pd.DataFrame([{
                "Department / Unit": f'{row["department_name"]} / {row["unit"]}',
                "Net Quantity": row["net_quantity"],
            } for row in material_data["by_department"]])
            st.bar_chart(material_dept_df, x="Department / Unit", y="Net Quantity", horizontal=True)
        if material_data["issues"]:
            st.dataframe(pd.DataFrame([{
                "Source": item["source_type"],
                "Document No.": item["document_no"],
                "Department": item["department_name"],
                "Stock No.": item["stock_no"],
                "Material": item["description"],
                "Unit": item["unit"],
                "Issued": item["issued_quantity"],
                "Returned": item["returned_quantity"],
                "Net": item["net_quantity"],
            } for item in material_data["issues"]]), hide_index=True, width="stretch")
        if material_data["recorded_unavailability"]:
            st.dataframe(pd.DataFrame([{
                "Work Order": item["document_no"],
                "Department": item["department_name"],
                "Date": item["date"],
                "Recorded Reason": item["reason"],
            } for item in material_data["recorded_unavailability"]]), hide_index=True, width="stretch")

        st.markdown("## Significant Maintenance Activities")
        candidates = rep["significant_activities"]["candidates"]
        if candidates:
            selected_defaults = [
                item["document_no"] for item in candidates if item["selected"]
            ]
            candidate_labels = {
                item["document_no"]: (
                    f'{item["document_no"]} — {item["description"][:90]}'
                    if item["description"] else item["document_no"]
                )
                for item in candidates
            }
            selected_docs = st.multiselect(
                "Select significant Work Orders / Job Cards for the management report",
                options=[item["document_no"] for item in candidates],
                default=selected_defaults,
                format_func=lambda doc_no: candidate_labels.get(doc_no, doc_no),
                key=f"planning_significant_{start_date}_{end_date}",
            )
            if st.button(
                "Save Significant Activities Selection",
                key=f"planning_significant_save_{start_date}_{end_date}",
            ):
                selected_set = set(selected_docs)
                for item in candidates:
                    if item["selected"] != (item["document_no"] in selected_set):
                        db.set_planning_report_significance(
                            item["document_no"], item["document_no"] in selected_set, "PLN"
                        )
                st.rerun()
        individual_works = rep["significant_activities"]["individual_works"]
        if individual_works:
            st.dataframe(pd.DataFrame([{
                "Document": item["document_no"],
                "Type": item["document_type"],
                "Date": item["date"],
                "Department": item["department_name"],
                "Description": item["description"],
                "Status": item["status"],
                "Actual Hours": item["actual_hours"],
            } for item in individual_works]), hide_index=True, width="stretch")
        groups = rep["significant_activities"]["work_groups"]
        if groups:
            st.dataframe(pd.DataFrame([{
                "Work Group": item["group_no"],
                "Title": item["title"],
                "Departments": ", ".join(item["department_names"]),
                "Work Orders": item["wo_count"],
                "Completion (%)": item["completion_percentage"],
            } for item in groups]), hide_index=True, width="stretch")
        else:
            st.caption("No Work Groups were recorded for the selected period.")
        findings = rep["significant_activities"]["inspection_findings"]
        if findings:
            st.dataframe(pd.DataFrame([{
                "Inspection Report": item["report_no"],
                "Date": item["date"],
                "Equipment": item["equipment"],
                "Scope": item["scope"],
                "Findings": item["findings"],
                "Recommendations": item["recommendations"],
            } for item in findings]), hide_index=True, width="stretch")

        st.markdown("## Annual Maintenance & Inspection Plans")
        for label, plan in (
            ("Annual Maintenance Plan", rep["annual_plans"]["maintenance"]),
            ("Annual Inspection Plan", rep["annual_plans"]["inspection"]),
        ):
            st.markdown(f"**{label}**")
            plan_chart = pd.DataFrame([
                {"Item Status": "Completed", "Items": plan["completed"]},
                {"Item Status": "Due / Not Completed", "Items": plan["not_completed"]},
                {"Item Status": "Overdue", "Items": plan["overdue_items"]},
            ])
            st.bar_chart(plan_chart, x="Item Status", y="Items")
            st.caption(
                f'Planned: {plan["total_items"]} · Completed: {plan["completed"]} · '
                f'Due / Not Completed: {plan["not_completed"]} · '
                f'Overdue: {plan["overdue_items"]} · '
                f'Completion rate: {plan["completion_percentage"]}%'
            )

        st.markdown("## Planning Notes / Important Decisions")
        planning_notes = rep["planning_notes"]
        if planning_notes:
            st.dataframe(pd.DataFrame([{
                "Date": item["date"],
                "Plan Item": item["plan_code"],
                "Planning Note": item["note"],
            } for item in planning_notes]), hide_index=True, width="stretch")
        else:
            st.caption("No Planning Notes were recorded during the selected period.")

        st.caption(
            "Available maintenance hours are sourced from the executing departments' recorded "
            "manpower and Normal workdays. Other operational report data remains sourced from "
            "the records available to Planning."
        )
        from services.planning_report_export import build_planning_report_xlsx
        xlsx = build_planning_report_xlsx(rep)
        file_name = f"Planning_Maintenance_Activities_{start_date}_{end_date}.xlsx"
        st.download_button(
            "Download Planning Report (Excel)",
            xlsx,
            file_name=file_name,
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            key=f"planning_report_xlsx_{start_date}_{end_date}",
        )
        from services.planning_report_word_export import build_planning_report_docx
        docx = build_planning_report_docx(rep)
        st.download_button(
            "Download Planning Report (Word)",
            docx,
            file_name=f"Planning_Maintenance_Activities_{start_date}_{end_date}.docx",
            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            key=f"planning_report_docx_{start_date}_{end_date}",
        )
        return

    # The maintenance reporting structure is: daily report per department (separate page),
    # period report per maintenance department, and a consolidated management period report.
    if dept in planning_departments or dept == "ALL-MAINT":
        st.caption(
            "Maintenance manpower and work-hours report for a selected date range. "
            "The consolidated view combines Mechanical, Electrical and Instrumentation."
            if dept == "ALL-MAINT" else
            f"Maintenance manpower and work-hours report for {db.dept_en(dept)}."
        )
        from services.reporting_periods import resolve_reporting_period

        period_type = st.selectbox(
            "Reporting period",
            ["Custom date range", "Monthly", "Quarterly", "Half-yearly", "Annual"],
            index=0,
            format_func=lambda value: {
                "Custom date range": "Custom date range",
                "Monthly": "Monthly",
                "Quarterly": "Quarterly",
                "Half-yearly": "Half-yearly",
                "Annual": "Annual",
            }[value],
            key=f"mr_period_type_{dept}",
        )
        period_key = period_type.lower().replace(" ", "_")
        period_year = today.year
        period_kwargs = {}
        if period_type != "Custom date range":
            year_col, selection_col = st.columns(2)
            period_year = int(year_col.number_input(
                "Year", min_value=2000, max_value=2100, value=today.year,
                step=1, key=f"mr_period_year_{dept}_{period_key}",
            ))
            period_kwargs["year"] = period_year
            if period_type == "Monthly":
                month = int(selection_col.selectbox(
                    "Month", list(range(1, 13)), index=today.month - 1,
                    format_func=lambda value: calendar.month_name[value],
                    key=f"mr_period_month_{dept}",
                ))
                period_kwargs["month"] = month
            elif period_type == "Quarterly":
                current_quarter = (today.month - 1) // 3 + 1
                period_kwargs["quarter"] = int(selection_col.selectbox(
                    "Quarter", [1, 2, 3, 4], index=current_quarter - 1,
                    format_func=lambda value: f"Q{value}",
                    key=f"mr_period_quarter_{dept}",
                ))
            elif period_type == "Half-yearly":
                current_half = 1 if today.month <= 6 else 2
                period_kwargs["half_year"] = int(selection_col.selectbox(
                    "Half-year", [1, 2], index=current_half - 1,
                    format_func=lambda value: f"H{value}",
                    key=f"mr_period_half_{dept}",
                ))
        if period_type == "Custom date range":
            start_default = date(today.year, today.month, 1)
            range_cols = st.columns(2)
            start_date = range_cols[0].date_input(
                "From date", value=start_default, key=f"mr_period_start_{dept}"
            )
            end_date = range_cols[1].date_input(
                "To date", value=today, key=f"mr_period_end_{dept}"
            )
            start_date, end_date = resolve_reporting_period(
                today, "custom", start_date=start_date, end_date=end_date
            )
        else:
            period_map = {
                "Monthly": "monthly",
                "Quarterly": "quarterly",
                "Half-yearly": "half_yearly",
                "Annual": "annual",
            }
            start_date, end_date = resolve_reporting_period(
                today, period_map[period_type], **period_kwargs
            )
            st.caption(f"Selected period: {start_date.isoformat()} to {end_date.isoformat()}")
        if start_date > end_date:
            st.error("The start date must not be later than the end date.")
            return

        if maintenance_period_report is None:
            st.error("The maintenance period-report service is not configured.")
            return
        rep = maintenance_period_report(start_date, end_date, None if dept == "ALL-MAINT" else dept)
        st.markdown(f"### {rep['title']} — {rep['label']}")
        for note in rep["notes"]:
            st.warning(note)
        for section in rep["sections"]:
            st.markdown(f"**{section['title']}**")
            if section["metrics"]:
                show_df(
                    [{"Item": label, "Value": "" if value is None else str(value)}
                     for label, value in section["metrics"]],
                    height=table_height(len(section["metrics"]), 300),
                )
            if section.get("table"):
                show_df(
                    [{col: ("" if value is None else str(value))
                      for col, value in zip(section["table"]["cols"], row)}
                     for row in section["table"]["rows"]],
                    height=table_height(len(section["table"]["rows"]), 300),
                )
            if section.get("note"):
                st.caption(section["note"])
        st.caption(
            "Normal-day capacity and utilization include only dates explicitly classified as Normal. "
            "Non-working and unclassified dates are excluded. Overtime is reported separately from "
            "ordinary hours."
        )
        if period_report_builder is None:
            st.error("The maintenance period-report Excel builder is not configured.")
            return
        xlsx = period_report_builder(rep)
        archive_dept = "ALL-MAINT" if dept == "ALL-MAINT" else dept
        file_name = (
            f"Maintenance_Management_Period_{start_date}_{end_date}.xlsx"
            if dept == "ALL-MAINT" else
            f"Maintenance_Period_{dept}_{start_date}_{end_date}.xlsx"
        )
        st.download_button(
            "Download Period Report (Excel)", xlsx, file_name=file_name,
            key=f"maintenance_period_{archive_dept}_{start_date}_{end_date}",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            on_click=db.archive_report_version,
            args=("MONTHLY", archive_dept, start_date, end_date, file_name, xlsx,
                  actor_name or role, "Archived when downloaded"),
        )
        return

    # Existing monthly reports remain available to Production, Planning and Inspection.
    c = st.columns([2, 2, 6])
    year = int(c[0].number_input("Year", min_value=2024, max_value=2100, value=today.year, step=1, key="mr_year"))
    month = int(c[1].number_input("Month", min_value=1, max_value=12, value=today.month, step=1, key="mr_month"))
    ver, day = db.data_version(), today.isoformat()
    rep = monthly_report(dept, year, month, ver, day)
    series = monthly_index_series(dept, year, month, ver, day)
    idx = rep["index"]
    st.markdown(f"### {db.dept_en(dept)} — {rep['label']}")
    for n_ in rep["notes"]:
        st.warning(n_)
    kpi_col, chart_col = st.columns([2, 5], gap="medium")
    render_kpi_cards(st, [
        ("Improvement Index", "—" if idx["value"] is None else f"{idx['value']:g}",
         "Internal comparison against this department's previous months" +
         (f" · {idx['band']}" if idx["band"] else ""), "", "check"),
    ], columns=1)
    pts = [(lab, v) for lab, v in series if v is not None]
    if len(pts) > 1:
        chart_col.line_chart(pd.DataFrame({"Improvement index": [v for _, v in pts]}, index=[lab for lab, _ in pts]),
                             height=150)
    if idx["components"]:
        df = pd.DataFrame([{"Component": c_["label"], "Result": str(c_["raw"]),
                            "Score": c_["score"], "Weight %": c_["weight"]} for c_ in idx["components"]])
        st.dataframe(show_blank(df), hide_index=True, width="stretch",
                     column_config={"Score": st.column_config.ProgressColumn(min_value=0, max_value=100,
                                                                            format="%d")})
        if idx["weak"]:
            st.info("Where to improve this month: " + " · ".join(idx["weak"]))
        if idx["missing"]:
            st.caption("Not calculated (no data): " + ", ".join(idx["missing"]))
    for sec in rep["sections"]:
        st.markdown(f"**{sec['title']}**")
        if sec["metrics"]:
            show_df([{"Item": a, "Value": "" if b is None else str(b)} for a, b in sec["metrics"]],
                    height=table_height(len(sec["metrics"]), 260))
        if sec["table"]:
            show_df([{c_: ("" if x is None else str(x)) for c_, x in zip(sec["table"]["cols"], r)}
                     for r in sec["table"]["rows"]], height=table_height(len(sec["table"]["rows"]), 260))
        if sec.get("note"):
            st.caption(sec["note"])
    st.caption("Improvement index = weighted average of the components above (each scored 0–100); components "
               "without data are left out. It is an internal indicator for improving against this department's own "
               "history — not a ranking. Plant-wide labor settings are controlled by the system administrator; "
               "other reporting targets are set by Planning.")
    xlsx = report_builder(rep, series)
    file_name = f"Monthly_{dept}_{year}-{month:02d}.xlsx"
    st.download_button(
        "⬇️ Download Report (Excel)", xlsx, file_name=file_name,
        key=f"mrx_{dept}_{year}_{month}",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        on_click=db.archive_report_version,
        args=("MONTHLY", dept, f"{year:04d}-{month:02d}-01",
              f"{year:04d}-{month:02d}-{calendar.monthrange(year, month)[1]:02d}",
              file_name, xlsx, actor_name or role, "Archived when downloaded"),
    )
