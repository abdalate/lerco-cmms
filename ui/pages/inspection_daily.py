"""Daily activity report for the Technical Inspection department."""

from datetime import date


def render_inspection_daily(*, st, pd, db, render_kpi_cards, style_priority_df):
    """Render the daily Inspection activity report and current open workload."""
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
    st.subheader(f"Inspection activity on {day}")
    if report_rows:
        df = pd.DataFrame(report_rows)
        st.dataframe(df, hide_index=True, width="stretch")
        st.download_button("Download Daily Activity (CSV)", df.to_csv(index=False).encode("utf-8-sig"),
                           file_name=f"Inspection_Daily_Activity_{day}.csv", mime="text/csv")
    else:
        st.info("No new Inspection activity was recorded for this date.")
    
    # Daily report must also show the live open workload, even when requests were issued earlier.
    open_rows = [r for r in rows if r["status"] != "C"]
    st.divider()
    st.subheader(f"Current Open Inspection Requests ({len(open_rows)})")
    if open_rows:
        backlog = [{
            "No.": r["doc_no"], "Issue Date": r["doc_date"], "Work Request": r.get("wr_no") or "—",
            "Equipment": r.get("equip") or "—", "Inspection Types": r.get("types_ar") or "—",
            "Stage": r.get("stage_ar") or "—", "Required By": r.get("due_date") or "—",
            "Priority": db.PRIORITY.get(r.get("priority"), r.get("priority") or "—"),
            "Notes": r.get("notes") or "—"
        } for r in open_rows]
        df_open = pd.DataFrame(backlog)
        st.dataframe(style_priority_df(df_open), hide_index=True, width="stretch")
        st.download_button("Download Open Requests (CSV)", df_open.to_csv(index=False).encode("utf-8-sig"),
                           file_name=f"Inspection_Open_Requests_{day}.csv", mime="text/csv")
    else:
        st.success("There are no open Inspection Requests.")
