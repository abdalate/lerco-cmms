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
