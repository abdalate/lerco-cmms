"""Helper functions for the annual maintenance plan page."""

def create_maintenance_plan_helpers(
    *,
    st, pd, db, report, date, ROLE, PROD, MAINT,
    cdb, render_kpi_cards, show_df, _h, ltr, seg, done,
    add_priority_column, filter_bar, _show_blank, record_browser,
):
    """Build annual maintenance plan page callbacks."""

    DUE_COLS = {"code": "Item Code", "month_ar": "Month", "eq_type": "Equipment Type", "tags_s": "Equipment",
                "loc_s": "Location", "plan_ar": "Plan", "depts_s": "Executing Party",
                "state_ar": "Status", "wr_reason": "Return Reason",
                "cancelled_wr_no": "Cancelled WR", "cancelled_wr_reason": "Cancellation Reason",
                "reason": "Planning Note", "notes": "Plan Notes"}

    def _pm_type_table(year, prod, dept, ptype, etype, hdr, idx):
        grid = cdb("plan_grid", year, prod, dept, ptype, etype)
        counts = {m: sum(1 for g in grid if m in g["months"]) for m in range(1, 13)}
        render_kpi_cards(st, [
            ("Equipment", len(grid), "Equipment included in this plan category", "", "equipment"),
            ("Items (Equipment × Month)", sum(counts.values()), "Total scheduled equipment-month entries", "", "request"),
            ("No Work Request Issued", sum(1 for g in grid for i in g["months"].values() if i["status"] == "PLANNED"), "Planned entries without an issued work request", "", "alert"),
        ])
        st.caption("Number of equipment items planned per month")
        st.dataframe(pd.DataFrame([{db.MONTHS_EN[m - 1]: n for m, n in counts.items()}]),
                     hide_index=True, width="stretch")
        rows = []
        for g in grid:
            r = {"tag": g["tag"], "loc": g["location"], "notes": g["notes"],
                 "shared": ", ".join(db.plan_dept_en(d) for d in g["shared"])}
            for m in range(1, 13):
                r[f"m{m}"] = g["months"][m]["symbol"] if m in g["months"] else ""
            rows.append(r)
        cols = {"tag": "Tag No", "loc": "Location",
                **{f"m{m}": db.MONTHS_EN[m - 1] for m in range(1, 13)},
                "shared": "Shared With", "notes": "Notes"}
        plan_table_height = min(42 + 35 * max(len(rows), 1), 1250) if ROLE in MAINT else _h(len(rows), 480)
        if ROLE in MAINT:
            with st.container(border=True, height=1350):
                st.markdown("**Annual Maintenance Schedule — Equipment List**")
                st.caption(f"{len(rows)} equipment records · Monthly plan status")
                show_df(rows, cols, plan_table_height)
                xlsx = report.build_plan_grid_xlsx(year, prod, dept, ptype, etype, hdr, grid)
                st.download_button("⬇️ Download Table (Excel)", xlsx, key=f"pmx_{prod}_{dept}_{ptype}_{idx}",
                                   file_name=f"Plan_{year}_{prod}_{dept}_{ptype}_{idx + 1}.xlsx",
                                   mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        else:
            show_df(rows, cols, plan_table_height)
            xlsx = report.build_plan_grid_xlsx(year, prod, dept, ptype, etype, hdr, grid)
            st.download_button("⬇️ Download Table (Excel)", xlsx, key=f"pmx_{prod}_{dept}_{ptype}_{idx}",
                               file_name=f"Plan_{year}_{prod}_{dept}_{ptype}_{idx + 1}.xlsx",
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    def _inspection_rows(year, prod, dept):
        rows = db.inspection_plan_items(year, prod)
        output = []
        for item in rows:
            if item.get("dept") != dept:
                continue
            reports = db.query(
                "SELECT doc_no,status FROM inspection_reports WHERE plan_code=? ORDER BY doc_date,doc_no",
                (item.get("plan_code"),),
            ) if item.get("plan_code") else []
            status = ("Completed" if reports and all(r.get("status") == "C" for r in reports)
                      else "In Progress" if reports else "Planned")
            item_year = int(item["year"])
            item_month = int(item["month"])
            overdue = ((item_year, item_month) < (date.today().year, date.today().month)
                       and status != "Completed")
            output.append({
                "code": item.get("plan_code") or "—",
                "prod_dept": item.get("prod_dept"),
                "year": item_year,
                "equipment": item.get("tag_no") or item.get("equipment_name") or "—",
                "location": item.get("location") or "—",
                "inspection_type": item.get("eq_type") or "—",
                "month": db.MONTHS_EN[item_month - 1],
                "status": f"Overdue — {status}" if overdue else status,
                "execution_status": status,
                "overdue": overdue,
                "notes": item.get("notes") or "",
                "planning_note": item.get("decision_note") or "",
            })
        return output

    def _inspection_detail_panel(selected, detail):
        if not selected or not selected.get("code") or selected["code"] == "—":
            return
        with detail:
            st.markdown("**Document Header**")
            header_cols = st.columns(3)
            for col, label, value in zip(
                header_cols,
                ("Plan Item Code", "Month", "Plan Year"),
                (selected.get("code"), selected.get("month"), selected.get("year")),
            ):
                with col:
                    st.caption(label)
                    st.markdown(f"**{value or '—'}**")

            st.markdown("**Basic Information**")
            left, right = st.columns(2)
            with left:
                st.caption("Tag No")
                st.write(selected.get("equipment") or "—")
                st.caption("Location")
                st.write(selected.get("location") or "—")
                st.caption("Inspection Type")
                st.write(selected.get("inspection_type") or "—")
            with right:
                st.caption("Production Department")
                st.write(db.dept_en(selected.get("prod_dept")) or "—")
                st.caption("Executing Department")
                st.write("Inspection")
                st.caption("Plan Type")
                st.write("Annual Inspection Plan")

            status_tab, reports_tab, notes_tab = st.tabs(
                ["Status", "Related Inspection Reports", "Planning Notes"]
            )
            with status_tab:
                st.markdown("**Current Status**")
                st.write(selected.get("status") or "Planned")
                st.caption("Original Plan Notes")
                st.write(selected.get("notes") or "No plan notes recorded.")
                st.caption("Latest Planning Note")
                st.write(selected.get("planning_note") or "No Planning Note recorded.")

            with reports_tab:
                reports = db.query(
                    "SELECT doc_no FROM inspection_reports WHERE plan_code=? "
                    "ORDER BY doc_date,doc_no",
                    (selected["code"],),
                )
                report_rows = []
                for record in reports:
                    tir = db.get_tir(record["doc_no"]) or {}
                    report_rows.append({
                        "doc_no": record["doc_no"],
                        "doc_date": tir.get("doc_date") or "—",
                        "stage": tir.get("stage_ar") or tir.get("status_ar") or "—",
                        "work_request": tir.get("wr_no") or "—",
                        "submitted": tir.get("submitted_at") or "—",
                        "sent": tir.get("sent_at") or "—",
                    })
                if report_rows:
                    show_df(
                        report_rows,
                        {"doc_no": "Inspection Report", "doc_date": "Date",
                         "stage": "Stage", "work_request": "Work Request",
                         "submitted": "Submitted At", "sent": "Sent At"},
                        _h(len(report_rows), 260),
                    )
                else:
                    st.caption("No Inspection Requests or Reports are linked to this plan item yet.")

            with notes_tab:
                history = db.plan_events(selected["code"])
                if history:
                    history_rows = [{
                        "Date / Time": event.get("ts") or "—",
                        "Recorded By": db.dept_en(event.get("actor")) or event.get("actor") or "—",
                        "Note": event.get("note") or "—",
                    } for event in history]
                    show_df(history_rows, None, _h(len(history_rows), 240))
                else:
                    st.caption("No Planning Notes have been recorded for this item.")
                if ROLE == "PLN":
                    with st.form(f"inspection_plan_note_{selected['code']}", clear_on_submit=True):
                        note = st.text_area(
                            "Planning Note",
                            placeholder="Record a follow-up note for this inspection plan item...",
                        )
                        submitted = st.form_submit_button("Record Planning Note", type="primary")
                    if submitted:
                        try:
                            db.plan_add_note(selected["code"], note, ROLE)
                            done("Planning Note recorded for the selected inspection item.")
                        except ValueError as exc:
                            st.error(str(exc))

    def _inspection_record_browser(rows, key, title):
        if not rows:
            st.info("No inspection items exist for this department and year.")
            return
        columns = {
            "code": "Item Code",
            "year": "Year",
            "equipment": "Tag No",
            "location": "Location",
            "inspection_type": "Inspection Type",
            "month": "Month",
            "status": "Status",
            "notes": "Notes",
        }
        selected, detail = record_browser(
            rows, columns, key, title=title, height=_h(len(rows), 420),
            panel_height=1050, table_height=850,
        )
        _inspection_detail_panel(selected, detail)

    def _inspection_grid_view(year, prod, dept):
        header = db.inspection_plan_header(year, prod)
        if not header:
            st.info("No approved Annual Inspection Plan exists for this operating department and year.")
            return
        st.caption(
            f"🔒 Approved Annual Inspection Plan — Approval Meeting: {ltr(header.get('approved_on'))} · "
            f"Minutes No.: {header.get('minutes_no') or '—'} · Last Import: {ltr(header.get('imported_at'))}"
        )
        rows = _inspection_rows(year, prod, dept)
        if not rows:
            st.info("No inspection items exist for this department and year.")
            return
        render_kpi_cards(st, [
            ("Inspection Items", len(rows), "Scheduled equipment-month inspection items", "", "request"),
            ("Completed", sum(1 for row in rows if row["execution_status"] == "Completed"),
             "Items whose linked inspection reports are complete", "", "check"),
            ("In Progress", sum(1 for row in rows if row["execution_status"] == "In Progress"),
             "Items with inspection reports in progress", "", "activity"),
            ("Overdue", sum(1 for row in rows if row["overdue"]),
             "Items past their required execution month and not completed", "gold", "alert"),
        ])
        st.caption("🟦 Planned · 🔧 In Progress · ✅ Completed · 🟥 Overdue")
        inspection_types = sorted({row["inspection_type"] for row in rows})
        tabs = st.tabs(inspection_types)
        status_symbols = {
            "Planned": "🟦",
            "In Progress": "🔧",
            "Completed": "✅",
        }
        for tab, inspection_type in zip(tabs, inspection_types):
            with tab:
                typed_rows = [row for row in rows if row["inspection_type"] == inspection_type]
                grouped = {}
                for item in typed_rows:
                    key = (item["equipment"], item["location"])
                    grouped.setdefault(key, {
                        "tag": item["equipment"],
                        "location": item["location"],
                        "notes": set(),
                        "months": {},
                    })
                    if item.get("notes"):
                        grouped[key]["notes"].add(item["notes"])
                    symbol = "🟥" if item["overdue"] else status_symbols.get(
                        item["execution_status"], "🟦"
                    )
                    month_number = db.MONTHS_EN.index(item["month"]) + 1
                    grouped[key]["months"][month_number] = symbol
                table_rows = []
                for item in grouped.values():
                    record = {
                        "tag": item["tag"],
                        "location": item["location"],
                        "notes": " · ".join(sorted(item["notes"])),
                    }
                    for month_number in range(1, 13):
                        record[f"m{month_number}"] = item["months"].get(month_number, "")
                    table_rows.append(record)
                columns = {
                    "tag": "Tag No",
                    "location": "Location",
                    **{f"m{month_number}": db.MONTHS_EN[month_number - 1]
                       for month_number in range(1, 13)},
                    "notes": "Notes",
                }
                st.markdown("**Annual Inspection Schedule — Equipment List**")
                st.caption(
                    f"{len(table_rows)} equipment records · Monthly inspection status · "
                    f"Inspection Type: {inspection_type}"
                )
                show_df(
                    table_rows,
                    columns,
                    min(42 + 35 * max(len(table_rows), 1), 1250)
                    if ROLE in MAINT else _h(len(table_rows), 480),
                )
    def _pm_grid_view(year, prod, dept, ptype):
        if ptype == "INSPECTION" or dept == "INSP":
            _inspection_grid_view(year, prod, dept)
            return
        hdr = db.plan_header(year, prod)
        if not hdr:
            st.info("No approved plan exists for this operating department and year."
                    + (" Import the plan from the Import Plan tab." if ROLE == "PLN" else ""))
            return
        st.caption(f"🔒 Approved Plan — Approval Meeting: {ltr(hdr['approved_on'])} · "
                   f"Minutes No.: {hdr['minutes_no'] or '—'} · Last Import: {ltr(hdr['imported_at'])}")
        types = db.plan_types_present(year, prod, dept, ptype)
        if not types:
            st.info("No items for this department and plan type.")
            return
        st.caption("🟦 Planned · 📨 Work Request Sent · 📋 Work Order Issued · 🔧 In Progress · ✅ Completed · "
                   "🟥 Overdue")
        for i, (tab, et) in enumerate(zip(st.tabs([t or "Other" for t in types]), types)):
            with tab:
                _pm_type_table(year, prod, dept, ptype, et, hdr, i)

    def _pm_template_tab(top_year, top_prod, top_dept, plan_type):
        is_inspection = plan_type == "INSPECTION"
        c = st.columns([2, 4, 2])
        year = int(c[0].number_input(
            "Plan Year", min_value=2024, max_value=2100,
            value=top_year, step=1, key="plt_year"
        ))
        with c[1]:
            prod = seg("Production Department (Operating)", PROD, "plt_prod", db.dept_label)
        part = int(c[2].number_input(
            "Template Number", min_value=1, max_value=9,
            value=1, step=1, key="plt_part"
        ))

        if is_inspection:
            st.caption(
                "Annual Inspection Plan template. The workbook follows the maintenance-plan layout: "
                "one worksheet per Inspection Type, equipment in rows, and planned months in columns."
            )
            st.markdown(f"**Inspection Types / Worksheet Names** (up to {report.MAX_TYPES})")
            cols = st.columns(report.MAX_TYPES)
            typed = [
                cols[index].text_input(f"Inspection Type {index + 1}", key=f"ip_plt_t{index}")
                for index in range(report.MAX_TYPES)
            ]
            names, error = [], None
            for raw in typed:
                if not raw.strip():
                    continue
                try:
                    name = report.clean_sheet_name(raw)
                except ValueError as exc:
                    error = str(exc)
                    break
                if name.casefold() not in [value.casefold() for value in names]:
                    names.append(name)
            if error:
                st.error(error)
                return
            if not names:
                st.info("Enter at least one Inspection Type to enable the download.")
                return
            st.download_button(
                "Download Annual Inspection Plan Template",
                report.build_inspection_plan_template_xlsx(year, prod, names, part),
                file_name=f"LERCO_Annual_Inspection_Plan_Template_{prod}_{year}_part{part}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                type="primary",
            )
            st.caption("Worksheets: README | " + " | ".join(names) + " | _meta (hidden). Each worksheet represents its Inspection Type.")
            return

        known = db.plan_known_types()
        st.caption(
            "Annual Maintenance Plan template. This download contains Overhaul / Preventive Maintenance "
            "worksheets only; it does not include the Annual Inspection Plan."
        )
        picked = st.multiselect("Equipment Types (Quick Select)", known, key="plt_known") if known else []
        st.markdown(f"**Equipment Types for Maintenance Plan Worksheets** (up to {report.MAX_TYPES})")
        cols = st.columns(report.MAX_TYPES)
        typed = [
            cols[index].text_input(f"Equipment Type {index + 1}", key=f"plt_t{index}")
            for index in range(report.MAX_TYPES)
        ]
        names, error = [], None
        for raw in list(picked) + [value for value in typed if value.strip()]:
            try:
                name = report.clean_sheet_name(raw)
            except ValueError as exc:
                error = str(exc)
                break
            if name.casefold() not in [value.casefold() for value in names]:
                names.append(name)
        if error:
            st.error(error)
        elif not names:
            st.info("Enter at least one equipment type to generate the maintenance template.")
        elif len(names) > report.MAX_TYPES:
            st.error(f"Each template supports up to {report.MAX_TYPES} equipment types.")
        else:
            st.download_button(
                "Download Annual Maintenance Plan Template",
                report.build_plan_template_xlsx(year, prod, names, part),
                file_name=f"LERCO_Annual_Maintenance_Plan_Template_{prod}_{year}_part{part}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                type="primary",
            )
            st.caption("Worksheets: README | " + " | ".join(names))
    def _pm_import_tab(top_year, top_prod, top_dept, plan_type):
        is_inspection = plan_type == "INSPECTION"
        plan_kind = "Annual Inspection Plan" if is_inspection else "Annual Maintenance Plan"
        upload_label = "Annual Inspection Plan File" if is_inspection else "Annual Maintenance Plan File"
        upload_key = "pli_file_inspection" if is_inspection else "pli_file_maintenance"
        up = st.file_uploader(upload_label, type=["xlsx"], key=upload_key)
        if not up:
            st.caption(
                "Upload the " + plan_kind + " template generated for the selected plan type. "
                "The maintenance and inspection registers are imported and stored separately."
            )
            return
        try:
            parsed = (report.parse_inspection_plan_xlsx(up.getvalue()) if is_inspection
                      else report.parse_plan_xlsx(up.getvalue()))
        except ValueError as e:
            st.error(str(e))
            return
        year, prod = parsed["year"], parsed["prod_dept"]
        if prod not in PROD:
            st.error("The Production department recorded in the template is invalid.")
            return
        types_txt = ", ".join(sorted({
            item["inspection_type"] for item in parsed["items"]
        })) if is_inspection else ", ".join(list(parsed["sheets"]))
        types_txt = types_txt or "—"
        st.markdown(f"**Plan:** {plan_kind}  ·  **Year:** {year}  ·  "
                    f"**Production Department:** {db.dept_label(prod)}  ·  "
                    f"**Template No.:** {parsed.get('part') or '—'}  ·  **Types:** {types_txt}")
        if parsed["issues"]:
            with st.expander(f"{len(parsed['issues'])} file issue(s) — these rows will not be imported",
                             expanded=True):
                for issue in parsed["issues"]:
                    st.write("• " + issue)
        if is_inspection:
            prev = parsed["items"]
            if not prev:
                st.error("No valid inspection plan items to import from this file.")
                return
            show_df(
                [dict(item, executing_department=db.dept_en(item["executing_department"]),
                      required_month=db.MONTHS_EN[item["month"] - 1])
                 for item in prev],
                {"inspection_type": "Inspection Type", "equipment_number": "Tag No",
                 "location": "Location", "executing_department": "Executing Department",
                 "required_month": "Month", "notes": "Notes"},
                _h(len(prev), 420),
            )
            old = db.inspection_plan_header(year, prod)
            if old:
                st.warning(
                    f"An Annual Inspection Plan for {year} already exists for this department "
                    f"(last imported {old.get('imported_at')}). Only unlinked items for the "
                    "inspection types in this file will be replaced; linked items are preserved."
                )
            c = st.columns(2)
            when = c[0].date_input("Approval Meeting Date", value=None, key="ipli_date")
            minutes = c[1].text_input("Minutes No. (optional)", key="ipli_minutes")
            if st.button("Import & Approve Inspection Plan", type="primary", key="ipli_ok"):
                try:
                    result = db.inspection_plan_import(
                        year, prod, prev, when, minutes or None, actor=ROLE
                    )
                    done(f"Annual Inspection Plan imported for {year}: {result['items']} item(s).")
                except ValueError as e:
                    st.error(str(e))
            return

        prev = db.plan_preview(year, prod, parsed["sheets"])
        if not prev:
            st.error("No valid items to import from this file.")
            return
        n = {key: sum(1 for item in prev if item["status"] == key)
             for key in ("MATCH", "SIMILAR", "NEW")}
        render_kpi_cards(st, [
            ("Rows", len(prev), "Rows validated from the uploaded plan", "", "request"),
            ("Registered Equipment", n["MATCH"], "Rows matched to registered equipment", "", "check"),
            ("Tag Similar to Registered", n["SIMILAR"], "Rows requiring review against similar tags", "gold", "alert"),
            ("New Equipment", n["NEW"], "Rows identified as new equipment", "", "equipment"),
        ])
        links = {}
        similar = [item for item in prev if item["status"] == "SIMILAR"]
        if similar:
            st.markdown("**Tag similar to registered equipment — choose:**")
            for item in similar:
                links[item["key"]] = st.radio(
                    f'{item["eq_type"]} — Row {item["row"]}: "{item["tag"]}"',
                    ["LINK", "NEW"], horizontal=True, key=f"pli_{item['key']}",
                    format_func=lambda value, item=item: (
                        f"Link to registered equipment {item['match_tag']}" if value == "LINK"
                        else f"Add {item['tag']} as new equipment"
                    ),
                )
        for item in prev:
            if item["warn"]:
                st.warning(f'{item["tag"]}: {item["warn"]}')
        labels = {"MATCH": "Registered", "SIMILAR": "Similar", "NEW": "New"}
        show_df(
            [dict(item, plan_ar=db.PLAN_TYPES[item["ptype"]].split(" (")[0],
                  dep="+".join(item["depts"]),
                  st_ar=labels[item["status"]],
                  mon=", ".join(db.MONTHS_EN[month - 1] for month in item["months"]))
             for item in prev],
            {"eq_type": "Equipment Type", "row": "Row", "tag": "Tag No",
             "n_tags": "Item Equipment", "location": "Location", "plan_ar": "Plan",
             "dep": "Executing Party", "mon": "Months", "st_ar": "Equipment in System",
             "notes": "Notes"}, _h(len(prev), 420),
        )
        old = db.plan_header(year, prod)
        if old:
            st.warning(
                f"A maintenance plan for {year} already exists for this department "
                f"(last imported {old['imported_at']}). This import replaces only "
                "unlinked items for equipment types in this file."
            )
        cols = st.columns(2)
        when = cols[0].date_input("Approval Meeting Date", value=None, key="pli_date")
        minutes = cols[1].text_input("Minutes No. (optional)", key="pli_minutes")
        if st.button("Import & Approve Maintenance Plan", type="primary", key="pli_ok"):
            try:
                result = db.plan_import(
                    year, prod, prev, links, when, minutes or None, actor=ROLE
                )
                done(f"Maintenance Plan approved for {year}: {result['items']} item(s).")
            except ValueError as e:
                st.error(str(e))

    def pick_multi(rows, rename, key, height=None):
        """Table for selecting multiple rows; returns the selected rows."""
        if not rows:
            st.info("No data available.")
            return []
        rows, rename = add_priority_column(rows, rename)
        rows = filter_bar(rows, rename)
        if not rows:
            return []
        df = _show_blank(pd.DataFrame(rows)[[c for c in rename if c in rows[0]]].rename(columns=rename))
        ev = st.dataframe(df, hide_index=True, width="stretch", height=height or _h(len(df), 420),
                          on_select="rerun", selection_mode="multi-row", key=f"{key}_{len(rows)}")
        return [rows[i] for i in ev.selection.rows if i < len(rows)]

    def _due_rows(items):
        out = []
        for it in items:
            if it.get("wr_status") == "RETURNED":
                state = f"Returned {it['wr_no']} — awaiting requester correction"
            elif it["state"] == "SENT":
                state = f"Submitted {it['wr_no']} {db.PM_SYMBOL[it['status']]}"
            elif it["state"] == "OVERDUE":
                state = f"Overdue by {it['late']} month(s)"
            else:
                state = "Due"
            if it.get("cancelled_wr_no"):
                state += f" · Previous request {it['cancelled_wr_no']} cancelled by requester"
            out.append(dict(it, month_ar=f"{db.MONTHS_EN[it['month'] - 1]} {it['year']}",
                            plan_ar=db.PLAN_TYPES.get(
                                it["plan_type"], str(it["plan_type"]).split(":")[0]
                            ).split(" (")[0],
                            tags_s=", ".join(it["tags"]), depts_s=" + ".join(
                                db.plan_dept_en(x) for x in it["depts"]), state_ar=state,
                            wr_reason=it.get("wr_reason") or "—",
                            cancelled_wr_no=it.get("cancelled_wr_no") or "—",
                            cancelled_wr_reason=it.get("cancelled_wr_reason") or "—",
                            reason=it.get("reason") or "—",
                            loc_s=", ".join(it["locations"])))
        return out

    def _pm_due_tab(prod, plan_type="OVERHAUL"):
        """Production Department: submit ordinary Work Requests for due items in the selected annual plan."""
        if plan_type == "INSPECTION":
            st.caption("Annual Inspection Plan items due this month. Select the items and submit ordinary Work Requests; Planning will issue Inspection Requests.")
        else:
            st.caption("Annual Maintenance Plan items due this month. Select the items and submit ordinary Work Requests; Planning will issue the required Work Orders or Service Requests.")
        items = (cdb("plan_due_items", prod, None, "INSPECTION")
                 if plan_type == "INSPECTION" else cdb("plan_due_items", prod))
        n_due = sum(1 for i in items if i["state"] != "SENT")
        opts = {"DUE": f"Not submitted ({n_due})", "SENT": f"Request Submitted ({len(items) - n_due})",
                "ALL": f"All ({len(items)})"}
        flt = st.segmented_control("View", list(opts), default="DUE", key=f"pmd_flt_{prod}",
                                   format_func=opts.get, label_visibility="collapsed") or "DUE"
        shown = [i for i in items if flt == "ALL" or (flt == "SENT") == (i["state"] == "SENT")]
        sel = pick_multi(_due_rows(shown), DUE_COLS, f"pmd_{prod}_{flt}")
        todo = [r for r in sel if r["state"] != "SENT"]
        if ROLE == prod:
            note = st.text_input("Note to Planning (optional — added to each request)", key=f"pmd_note_{prod}")
            if st.button(f"📨 Submit Work Request(s) for Selected Items ({len(todo)})", type="primary",
                         disabled=not todo, key=f"pmd_send_{prod}"):
                ok, errs = [], []
                for r in todo:
                    try:
                        ok.append(db.plan_send_wr(r["ref"], ROLE, note or None))
                    except ValueError as e:
                        errs.append(f"{r['tags_s']}: {e}")
                for e in errs:
                    st.error(e)
                if ok:
                    done(f"Submitted {len(ok)} Work Request(s) to Planning: {', '.join(ok)}"
                         + (f" — failed: {len(errs)}" if errs else ""))
        else:
            st.caption("Only the operating Production department is authorized to submit these requests.")

    def _pm_follow_tab(top_year, top_prod, top_dept, plan_type):
        if plan_type == "INSPECTION" or top_dept == "INSP":
            header = db.inspection_plan_header(top_year, top_prod)
            if not header:
                st.info("No approved Annual Inspection Plan exists for this operating department and year.")
                return
            rows = _inspection_rows(top_year, top_prod, top_dept)
            completed = sum(1 for row in rows if row["execution_status"] == "Completed")
            in_progress = sum(1 for row in rows if row["execution_status"] == "In Progress")
            overdue = sum(1 for row in rows if row["overdue"])
            render_kpi_cards(st, [
                ("Inspection Items", len(rows), "Items in the selected Annual Inspection Plan", "", "request"),
                ("Completed", completed, "Items with all linked inspection reports completed", "", "check"),
                ("In Progress", in_progress, "Items with linked inspection reports in progress", "", "activity"),
                ("Overdue", overdue, "Items past their required month and not completed", "gold", "alert"),
            ])
            st.markdown(f"**Inspection Plan Items for Planning Follow-up ({len(rows)})**")
            follow_rows = [
                dict(
                    row,
                    prod_s=db.dept_en(row.get("prod_dept")) or "—",
                    month_ar=f"{row.get('month') or '—'} {row.get('year') or ''}".strip(),
                    tags_s=row.get("equipment") or "—",
                    loc_s=row.get("location") or "—",
                    plan_ar=row.get("inspection_type") or "—",
                    depts_s="Inspection",
                    state_ar=row.get("status") or "Planned",
                    reason=row.get("planning_note") or "—",
                )
                for row in rows
            ]
            follow_cols = {
                "code": "Item Code",
                "prod_s": "Production",
                "month_ar": "Month",
                "tags_s": "Tag No",
                "loc_s": "Location",
                "plan_ar": "Inspection Type",
                "state_ar": "Status",
                "reason": "Planning Note",
                "notes": "Notes",
            }
            sel = pick_multi(
                follow_rows, follow_cols,
                f"ip_follow_{top_year}_{top_prod}_{top_dept}",
                _h(len(follow_rows), 420),
            )
            with st.form("ip_follow_note_form", clear_on_submit=True, border=False):
                note = st.text_input(
                    "Planning Note (required), e.g. inspection specialist or equipment unavailable..."
                )
                if st.form_submit_button(
                    f"Record Planning Note for Selected Items ({len(sel)})",
                    type="primary",
                ):
                    if not sel:
                        st.error("Select at least one inspection plan item from the table.")
                    elif not note.strip():
                        st.error("Planning Note is required.")
                    else:
                        errors, saved = [], 0
                        for item in sel:
                            try:
                                db.plan_add_note(item["code"], note, ROLE)
                                saved += 1
                            except ValueError as exc:
                                errors.append(f"{item.get('tags_s') or item['code']}: {exc}")
                        for error in errors:
                            st.error(error)
                        if saved:
                            done(f"Planning Note recorded for {saved} inspection plan item(s).")
            return

        """Planning: monitor maintenance plan due items and record follow-up notes."""
        st.caption("Planning records execution constraints here (for example, unavailable spare parts or an external specialist not currently available). "
                   "These notes inform Production; they do not postpone the item, change its due month, or change its status.")
        for p in PROD:
            its = cdb("plan_due_items", p)
            render_kpi_cards(st, [
                (f"{db.dept_en(p)} — Work Request not submitted", sum(1 for i in its if i["state"] in ("DUE", "OVERDUE")), "Due plan items without a submitted work request", "", "request"),
                ("Overdue (month elapsed)", sum(1 for i in its if i["state"] == "OVERDUE"), "Items past their planned month and still incomplete", "", "alert"),
                ("Overdue — Unexecuted", sum(1 for i in its if i["unexec"]), "Items still unexecuted after their planned month", "gold", "alert"),
                ("Request Submitted", sum(1 for i in its if i["state"] == "SENT"), "Plan items with a work request submitted", "", "check"),
            ])
        maintenance_due = [
            item for p in PROD for item in cdb("plan_due_items", p)
            if item["status"] != "C" and item.get("plan_type") in ("OVERHAUL", "PM")
        ]
        due = [dict(r, prod_s=db.dept_en(r["prod_dept"]))
               for r in _due_rows(maintenance_due)]
        if not due:
            st.success("No due plan items to follow up.")
            return
        st.markdown(f"**Due Plan Items for Planning Follow-up ({len(due)})**")
        sel = pick_multi(due, {"prod_s": "Production", **DUE_COLS}, "pmf", _h(len(due), 420))
        with st.form("pmf_form", clear_on_submit=True, border=False):
            note = st.text_input("Planning Note (required), e.g. spare parts unavailable; specialist company unavailable at present...")
            if st.form_submit_button(f"📝 Record Planning Note for Selected Items ({len(sel)})", type="primary"):
                if not sel:
                    st.error("Select at least one plan item from the table.")
                elif not note.strip():
                    st.error("Planning Note is required.")
                else:
                    errs, ok = [], 0
                    for r in sel:
                        try:
                            db.plan_add_note(r["code"], note, ROLE)
                            ok += 1
                        except ValueError as e:
                            errs.append(f"{r['tags_s']}: {e}")
                    for e in errs:
                        st.error(e)
                    if ok:
                        done(f"Planning Note recorded for {ok} plan item(s)")

    def _pm_items_tab(year, prod, dept, ptype):
        """Plan items by code: search by equipment or code to find the item and all its documents."""
        if ptype == "INSPECTION" or dept == "INSP":
            rows = _inspection_rows(year, prod, dept)
            _inspection_record_browser(
                rows, f"ip_items_{year}_{prod}_{dept}", "Annual Inspection Plan Items"
            )
            return
        st.caption("Each plan item (template row × month) has a permanent code shown in the Work Request description and all documents issued against it. "
                   "Search by Tag No. to find the equipment plan items and all related documents, including items shared by multiple equipment tags.")
        items = cdb("plan_items_list", year, prod, dept, ptype)
        if not items:
            st.info("No items exist for this department and plan type in this year.")
            return
        rows = [dict(it, month_ar=db.MONTHS_EN[it["month"] - 1], tags_s=", ".join(it["tags"]),
                     plan_ar=db.PLAN_TYPES[it["plan_type"]].split(" (")[0],
                     depts_s=" + ".join(db.plan_dept_en(x) for x in it["depts"]),
                     wr=it["wr_no"] or "—", loc_s=", ".join(it["locations"]),
                     cancelled_wr=it.get("cancelled_wr_no") or "—",
                     cancel_reason=it.get("cancelled_wr_reason") or "—",
                     state=(f"Overdue — {db.PM_STATUS_AR[it['status']]}" if it["unexec"]
                             else f"{db.PM_SYMBOL[it['status']]} {db.PM_STATUS_AR[it['status']]}"))
                for it in items]
        sel, detail = record_browser(rows, {"code": "Item Code", "month_ar": "Month", "eq_type": "Equipment Type",
                                            "tags_s": "Equipment", "loc_s": "Location", "plan_ar": "Plan",
                                            "depts_s": "Executing Party", "wr": "Work Request", "cancelled_wr": "Cancelled WR",
                                             "cancel_reason": "Cancellation Reason", "state": "Status",
                                            "reason": "Planning Note", "notes": "Notes"},
                                     f"pmi_{year}_{prod}_{dept}_{ptype}", title="Annual Plan Items",
                                     height=_h(len(rows), 380),
                                     panel_height=1200 if ROLE in MAINT else 900,
                                     table_height=1100 if ROLE in MAINT else 800)
        if sel and sel["code"]:
            with detail:
                # Document-style header for the selected Annual Plan item.
                st.markdown("**Document Header**")
                header_cols = st.columns(3)
                for col, label, value in (
                    (header_cols[0], "Plan Item Code", sel.get("code") or "—"),
                    (header_cols[1], "Planned Month", sel.get("month_ar") or "—"),
                    (header_cols[2], "Plan Year", sel.get("year") or "—"),
                ):
                    with col:
                        st.caption(label)
                        st.markdown(f"**{value}**")

                st.markdown("**Basic Information**")
                left, right = st.columns(2)
                with left:
                    st.caption("Equipment Type")
                    st.write(sel.get("eq_type") or "—")
                    st.caption("Equipment Tags")
                    st.write(sel.get("tags_s") or "—")
                    st.caption("Location")
                    st.write(sel.get("loc_s") or "—")
                with right:
                    st.caption("Production Department")
                    st.write(db.dept_en(sel.get("prod_dept")) or "—")
                    st.caption("Executing Departments")
                    st.write(sel.get("depts_s") or "—")
                    st.caption("Plan Type")
                    st.write(sel.get("plan_ar") or "—")

                with st.expander("Full Details", expanded=False):
                    full_details = [
                        ("Plan Item Code", sel.get("code")),
                        ("Production Department", db.dept_en(sel.get("prod_dept"))),
                        ("Year", sel.get("year")),
                        ("Month", sel.get("month_ar")),
                        ("Equipment Type", sel.get("eq_type")),
                        ("Equipment Tags", sel.get("tags_s")),
                        ("Locations", sel.get("loc_s")),
                        ("Plan Type", sel.get("plan_ar")),
                        ("Executing Departments", sel.get("depts_s")),
                        ("Work Request", sel.get("wr") if sel.get("wr") != "—" else None),
                         ("Cancelled Work Request", sel.get("cancelled_wr")),
                         ("Cancellation Reason", sel.get("cancel_reason")),
                                                ("Planning Note", sel.get("reason")),
                        ("Notes", sel.get("notes")),
                    ]
                    for start in range(0, len(full_details), 2):
                        cols = st.columns(2)
                        for col, (label, value) in zip(cols, full_details[start:start + 2]):
                            with col:
                                st.caption(label)
                                st.write(value if value not in (None, "") else "—")

                status_tab, documents_tab, history_tab = st.tabs(
                    ["Status", "Related Documents", "Planning Notes"]
                )
                with status_tab:
                    st.markdown("**Current Status**")
                    status_label = db.PM_STATUS_AR.get(
                        sel.get("status"), sel.get("status") or "—"
                    )
                    status_col, decision_col = st.columns(2)
                    with status_col:
                        st.caption("Plan Item Status")
                        st.markdown(f"**{status_label}**")
                        st.caption("Schedule State")
                        st.write(sel.get("state") or "—")
                    with decision_col:
                        st.caption("Planning Note")
                        st.write(sel.get("reason") or "No Planning Note recorded")
                        st.caption("Work Request")
                        st.write(sel.get("wr") if sel.get("wr") != "—" else "Not submitted")
                    if sel.get("cancelled_wr") and sel.get("cancelled_wr") != "—":
                        st.info(f"Previous Work Request {sel['cancelled_wr']} was cancelled by the requester.")
                        if sel.get("cancel_reason") and sel.get("cancel_reason") != "—":
                            st.markdown("**Requester Cancellation Reason**")
                            st.write(sel["cancel_reason"])
                    if sel.get("wr_status") == "RETURNED":
                        st.warning("The Work Request was returned to Production for correction.")
                        if sel.get("wr_reason"):
                            st.markdown("**Return Reason**")
                            st.write(sel["wr_reason"])
                    if sel.get("reason"):
                        st.markdown("**Planning Note**")
                        st.write(sel["reason"])
                    if sel.get("status") == "C":
                        st.success("All linked work for this plan item is complete.")
                    if sel.get("notes"):
                        st.markdown("**Plan Notes**")
                        st.write(sel["notes"])

                with documents_tab:
                    docs = db.plan_code_docs(sel["code"])
                    if docs:
                        docs = sorted(
                            docs,
                            key=lambda row: (row.get("doc_date") or "", row.get("doc_no") or ""),
                        )
                        show_df(
                            docs,
                            {"kind": "Type", "doc_no": "No.", "doc_date": "Date",
                             "status_ar": "Status", "progress": "Progress %",
                             "description": "Description"},
                            _h(len(docs), 300),
                        )
                    else:
                        st.caption("No related documents have been issued for this item.")

                with history_tab:
                    history = db.plan_events(sel["code"])
                    if history:
                        history_rows = [{
                            "Date / Time": event.get("ts") or "—",
                            "Recorded By": db.dept_en(event.get("actor")) or event.get("actor") or "—",
                            "Decision": "Planning Note" if event.get("event") == "PLAN_NOTE" else "Legacy Retention Record",
                            "Note": event.get("note") or "—",
                        } for event in history]
                        show_df(history_rows, None, _h(len(history_rows), 300))
                    else:
                        st.caption("No plan decisions have been recorded for this item.")

    return {
        "grid_view": _pm_grid_view,
        "items_tab": _pm_items_tab,
        "follow_tab": _pm_follow_tab,
        "template_tab": _pm_template_tab,
        "import_tab": _pm_import_tab,
        "due_tab": _pm_due_tab,
    }
