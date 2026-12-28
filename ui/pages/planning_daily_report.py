"""Planning daily report page."""

def _limit_report_dates(works, selected_day):
    """Remove date values later than the selected report day throughout the hierarchy."""
    date_fields = {"doc_date", "start_date", "end_date", "done_date",
                   "accepted_date", "submitted_at"}
    def visit(value):
        if isinstance(value, dict):
            for key, item in list(value.items()):
                if key in date_fields and item:
                    day = str(item)[:10]
                    if day > selected_day:
                        value[key] = None
                elif isinstance(item, (dict, list)):
                    visit(item)
        elif isinstance(value, list):
            for item in value:
                visit(item)
    visit(works)
    return works


def render_planning_daily_report(*, st, date, cached_report, excel_builder, render_kpi_cards,
                                 hierarchy_rows, table_height, pd):
    h = st.columns([3, 3, 3])
    d = h[0].date_input("Report Date", date.today())
    works = _limit_report_dates(cached_report(d), d.isoformat())
    xlsx = excel_builder(d, works)
    h[2].write("")
    h[2].download_button("⬇️ Download Report (Excel)", xlsx,
                         file_name=f"Planning_Daily_{d.isoformat()}.xlsx",
                         mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                         type="primary")
    st.caption("Work Group ← Work Request ← Work Orders, Service Requests, and Inspections. Each Work Request supplies its current progress to the group summary; cancelled requests remain listed but are excluded from group progress.")
    if not works:
        st.info("No open jobs on this date.")
        return
    q = st.text_input("🔍 Search", key="pd_q",
                      placeholder="Search Work Group, Work Request, Work Order, Service Request, Inspection, description, or equipment...")
    terms = (q or "").lower().split()
    if terms:
        def _txt(w):
            parts = [w["key"], w["title"], w.get("equip") or ""]
            for c in w.get("children", []):
                parts += [c["doc_no"], c["description"], c["party"]]
            for x in w.get("wrs", []):
                parts.append(_txt(x))
            return " ".join(map(str, parts)).lower()
        works = [w for w in works if all(t in _txt(w) for t in terms)]
        st.caption(f"Showing {len(works)} top-level items")
        if not works:
            st.info("No matching results.")
            return
    wr_all = [x for w in works for x in (w["wrs"] if w["kind"] == "WG" else [w])]
    docs = [c for w in wr_all for c in w["children"]]
    render_kpi_cards(st, [
        ("Work Groups", sum(1 for w in works if w["kind"] == "WG"), "Top-level work groups in the filtered view", "", "people"),
        ("Work Requests", len(wr_all), "Requests included in the filtered work groups", "", "request"),
        ("Work Orders", sum(1 for c in docs if c["kind"] == "WO"), "Work orders linked to the displayed requests", "", "work"),
        ("Service Requests", sum(1 for c in docs if c["kind"] == "SR"), "Service requests linked to the displayed requests", "", "request"),
        ("Inspection Requests", sum(1 for c in docs if c["kind"] == "TIR"), "Inspection requests linked to the displayed requests", "", "equipment"),
        ("Today's Hours", f"{sum(c['mh_today'] for c in docs):g}", "Man-hours recorded today for displayed documents", "", "hours"),
    ])
    flat = hierarchy_rows(works)
    st.dataframe(pd.DataFrame(flat), hide_index=True, width="stretch",
                 height=table_height(len(flat), 520),
                 column_config={"Progress %": st.column_config.ProgressColumn(
                     min_value=0, max_value=100, format="%d%%")})
