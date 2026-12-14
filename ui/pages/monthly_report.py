"""Monthly report page for LERCO CMMS."""

def render_monthly_report(*, st, pd, date, role, planning_departments, production_departments,
                          db, monthly_report, monthly_index_series, report_builder,
                          render_kpi_cards, show_df, table_height, show_blank):
    st.subheader("Monthly Report")
    today = date.today()
    c = st.columns([2, 2, 6])
    year = int(c[0].number_input("Year", min_value=2024, max_value=2100, value=today.year, step=1, key="mr_year"))
    month = int(c[1].number_input("Month", min_value=1, max_value=12, value=today.month, step=1, key="mr_month"))
    if role == "PLN":
        dept = c[2].segmented_control("Report for", ["PLN"] + planning_departments + production_departments + ["INSP"], default="PLN",
                                      format_func=db.dept_en, key="mr_dept") or "PLN"
    else:
        dept = role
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
               "without data are left out. It is an internal indicator for improving against the department's own "
               "history — not a ranking. Targets are set by Planning in Master Data › Report Settings.")
    st.download_button("⬇️ Download Report (Excel)", report_builder(rep, series),
                       file_name=f"Monthly_{dept}_{year}-{month:02d}.xlsx", key=f"mrx_{dept}_{year}_{month}",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
