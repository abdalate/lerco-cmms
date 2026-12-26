"""Technical Inspection page."""


def render_technical_inspection(
    *,
    st,
    role,
    db,
    record_browser,
    table_height,
    render_inspection_detail,
    read_only=False,
):
    st.subheader("Technical Inspection")
    if role == "PLN":
        st.caption(
            "Inspection Requests are issued from Work Request Review. Inspection studies each request and sends "
            "its requirements; Planning issues the documents, then reviews the report and sends it to the requester."
        )
    page_role = role if role in ("PLN", "INSP") else "PLN"
    rows = db.list_tirs()
    for row in rows:
        row["view"] = db.tir_view(row["stage"], page_role, row)
    counts = {key: sum(1 for row in rows if row["view"] == key) for key in db.TIR_VIEWS}
    default = "ACT" if counts["ACT"] else "WAIT"
    selected_view = st.segmented_control(
        "View",
        list(db.TIR_VIEWS),
        default=default,
        key=f"tir_flt_{role}",
        format_func=lambda key: f"{db.TIR_VIEWS[key]} ({counts[key]})",
        label_visibility="collapsed",
    ) or default
    shown = [row for row in rows if row["view"] == selected_view]
    selected, detail = record_browser(
        shown,
        {
            "doc_no": "No.",
            "doc_date": "Date",
            "wr_no": "Work Request",
            "equip": "Equipment",
            "types_ar": "Inspection Types",
            "stage_ar": "Stage",
            "notes": "Notes",
            "priority": "Priority",
        },
        f"tir_{selected_view}",
        title="Technical Inspection Request List",
        height=table_height(len(shown), 500),
        panel_height=1100,
        table_height=1000,
    )
    if selected:
        with detail:
            selected_tir = db.get_tir(selected["doc_no"])
            if selected_tir:
                render_inspection_detail(selected_tir, read_only=read_only)
            else:
                st.warning("The selected Inspection Request could not be loaded.")
