"""Dialogs for issuing and recording LERCO CMMS documents."""


def create_document_dialogs(
    *,
    st, pd, db, date, ROLE, PROD, MAINT, seg, fmt_prio, fmt_cat,
    equip_inputs, _master_select, register_equipment_master_values, phone_is_valid,
    done, tir_form, dept_user,
):
    """Create document dialogs with app services supplied explicitly."""
    _register_equipment_master_values = register_equipment_master_values
    _dept_user = dept_user

    def _link_req(sel_req, doc_no):
        """Link a newly issued WO / SR to the inspection requirement it satisfies; returns a message suffix."""
        if not sel_req:
            return ""
        tir_no, rid = sel_req.split("|")
        try:
            db.tir_link_req(tir_no, rid, doc_no, ROLE)
            return f" — linked to inspection requirement {tir_no} {rid}"
        except ValueError as e:
            return f" — could not link the inspection requirement: {e}"


    @st.dialog("New Work Request (WR)", width="large")
    def dlg_wr(parent=None, from_tir=None, external=False):
        """A Work Request can be submitted by any department for equipment maintenance or assistance. Planning determines the required document(s)."""
        maint_req = ROLE in MAINT
        if parent:
            st.info(f"Request from {db.dept_en(ROLE)} Related to Job {parent['doc_no']} — "
                    "Planning reviews it and issues a Work Order, Service Request, or both.")
            eq = {}
            base = {"tag_no": parent["tag_no"], "name": parent["equipment_name"],
                    "location": parent["location"]}
        elif from_tir:
            st.info(f"Work Request to carry out the recommendations of Inspection Report {from_tir.get('report_no') or from_tir['doc_no']} — "
                    "Planning reviews it and issues the Work Order / Service Request.")
            eq = {}
            base = {"tag_no": from_tir.get("tag_no"), "name": from_tir.get("equipment_name"),
                    "location": from_tir.get("location")}
        else:
            st.caption("For equipment maintenance or assistance. Planning issues a Work Order and/or Service Request "
                       "(crane, scaffolding, transport, contractor, etc.) as required.")
            eq = {}
            base = {}
        with st.form(f"wr_form_{eq.get('id', 0)}_{(parent or {}).get('doc_no', '')}_{'external' if external else 'standard'}"
                     f"_{(from_tir or {}).get('doc_no', '')}_{(from_tir or {}).get('report_no', '')}", border=False):
            c1, c2, c3 = st.columns(3)
            d = c1.date_input("Issue Date", value=date.today(), disabled=True)
            requesting_entity = None
            if external:
                req = "OTH"
                requesting_entity = c2.text_input("Requesting Department / Entity *",
                                                   placeholder="Enter the external department or entity name")
                c2.caption("Issued by Planning on behalf of a department outside the system.")
            elif ROLE in PROD or maint_req:
                req = ROLE
                c2.markdown(f"**Requesting Department:** {db.dept_label(ROLE)}")
            else:
                req = c2.selectbox("Requesting Department", PROD + ["PLN", "INSP"], format_func=db.dept_label)
            contact = c3.text_input("Contact / Phone")
            ex = seg("Executing Party", [""] + [m for m in MAINT if m != ROLE], "wr_ex",
                     lambda x: "Not specified" if not x else db.dept_label(x))
            prio = seg("Priority", list(db.PRIORITY), "wr_prio", fmt_prio)
            tag, ename, eloc = equip_inputs(base, 'equip_wr')
            desc = st.text_area(
                "Work or assistance description", height=80,
                value=(f"Per Inspection Report {from_tir.get('report_no') or from_tir['doc_no']}:\n"
                       + (from_tir.get("recommendations") or "")) if from_tir else "",
            )
            k1, k2, k3 = st.columns(3)
            cc = k1.text_input("Benefiting Cost Center")
            mats = k2.text_input("Materials (if known)")
            spec = k3.text_input("Special equipment (if known)")
            paper_request_date = None
            if external:
                paper_cols = st.columns(2)
                legacy = paper_cols[0].text_input("Paper Request Number *")
                paper_request_date = paper_cols[1].date_input(
                    "Paper Request Date *", value=date.today()
                )
            else:
                legacy = st.text_input("Legacy Reference (optional)")
            notes = st.text_area("Notes", height=60)
            if st.form_submit_button("Save & Submit to Planning", type="primary"):
                try:
                    _register_equipment_master_values(tag, ename, eloc)
                    if not phone_is_valid(contact):
                        st.error("Contact / Phone must contain digits only.")
                        return
                    no = db.create_wr(d, req, ex, desc, tag, prio, contact, legacy or None,
                                      equipment_name=ename, location=eloc, actor=ROLE,
                                      parent_job=(parent or {}).get("doc_no"),
                                      cost_center=cc, materials=mats, special_equip=spec,
                                      requesting_entity=requesting_entity, notes=notes,
                                      paper_request_date=paper_request_date)
                    if from_tir:
                        db.link_wr_to_tir(no, from_tir["doc_no"], ROLE, report_no=from_tir.get("report_no"))
                    done(f"Saved — Request No.: {no} — Submitted to Planning")
                except ValueError as e:
                    st.error(str(e))


    @st.dialog("Job Card (JC)", width="large")
    def dlg_jc():
        st.caption("For minor jobs completed on the same day without complex spare parts or contractors. "
                   "It goes directly to Maintenance, bypasses Planning, and is excluded from Planning reports.")
        eq = {}
        with st.form(f"jc_form_{eq.get('id', 0)}", border=False):
            c1, c2, c3 = st.columns(3)
            d = c1.date_input("Issue Date", value=date.today(), disabled=True)
            if ROLE in PROD:
                req = ROLE
                c2.markdown(f"**Requesting Department:** {db.dept_label(ROLE)}")
            else:
                req = c2.selectbox("Requesting Department", PROD, format_func=db.dept_label)
            contact = c3.text_input("Contact / Phone")
            ex = seg("Executing Party", MAINT, "jc_ex", db.dept_label)
            prio = seg("Priority", list(db.PRIORITY), "jc_prio", fmt_prio)
            tag, ename, loc = equip_inputs(eq, 'equip_jc')
            c4, c5 = st.columns(2)
            cc = c4.text_input("Cost Center", value=eq.get("cost_center") or "")
            legacy = c5.text_input("Legacy Reference (optional)")
            desc = st.text_area("Work Description", height=80)
            notes = st.text_area("Notes", height=60)
            if st.form_submit_button("Issue Job Card", type="primary"):
                try:
                    _register_equipment_master_values(tag, ename, loc)
                    if not phone_is_valid(contact):
                        st.error("Contact / Phone must contain digits only.")
                        return
                    no = db.create_job("JC", d, ex, desc, requesting_dept=req, actor=ROLE,
                                       tag_no=tag, equipment_name=ename, cost_center=cc,
                                       location=loc, priority=prio, contact=contact,
                                       legacy_no=legacy or None, notes=notes)
                    done(f"Issued — Job Card No.: {no}")
                except ValueError as e:
                    st.error(str(e))


    @st.dialog("Issue Work Order (WO)", width="large")
    def dlg_wo(wr=None, inspection_tir=None):
        if not wr or not wr.get("doc_no"):
            st.error("A Work Order cannot be issued without a Work Request.")
            return
        extra = wr.get("status") in ("CONVERTED", "SERVICE")
        st.info(f"Additional Work Order for request {wr['doc_no']}" if extra
                else f"Convert request {wr['doc_no']} to a Work Order")
        pinfo = db.plan_wr_info(wr["doc_no"])
        _req_rows = db.tir_open_reqs(wr.get("doc_no"))
        if inspection_tir:
            _req_rows = [r for r in _req_rows if r["tir_no"] == inspection_tir]
            if not _req_rows:
                st.error("This Inspection Request has no unlinked preparation requirement available.")
                return
        if pinfo:
            st.info("🗓️ Annual Plan — Required Departments: "
                    + " + ".join(db.plan_dept_en(x) for x in pinfo["depts"])
                    + "  (issue one Work Order per Maintenance department and a Service Request for any external party)")
        if not wr.get("exec_dept"):
            st.warning("The requester did not specify the executing department. Select it below.")
        base = {"tag_no": wr.get("tag_no"), "name": wr.get("equipment_name"),
                "location": wr.get("location")}
        with st.form(f"wo_form_{wr.get('doc_no', '')}", border=False):
            c1, c2, c3 = st.columns(3)
            d = c1.date_input("Issue Date", value=date.today(), disabled=True)
            est = c2.number_input("Estimated Duration (hours)", min_value=0.0, step=1.0)
            cc = c3.text_input("Cost Center", value=wr.get("cost_center") or "")
            req = wr.get("requesting_dept")
            st.markdown(f"**Requesting Department / Entity:** {wr.get('requesting_entity') or db.dept_label(req)}")
            ex = seg("Executing Party", MAINT, "wo_ex", db.dept_label, default=wr.get("exec_dept"))
            cat = seg("Maintenance Category (set by Planning)", list(db.CATEGORY), "wo_cat", fmt_cat,
                      default="PM" if "Scheduled" in (wr.get("need") or "") else "CM")
            prio = seg("Priority", list(db.PRIORITY), "wo_prio", fmt_prio, default=wr.get("priority"))
            tag, ename, loc = equip_inputs(base, f'equip_wo_{wr.get("doc_no", "")}')
            desc = st.text_area("Work Description", value=wr.get("description") or "", height=80)
            h1, h2, h3, h4 = st.columns(4)
            crane = h1.checkbox("Crane")
            fork = h2.checkbox("Forklift")
            scaf = h3.checkbox("Scaffolding")
            trans = h4.checkbox("Transport")
            planning_note = st.text_input("Planning Notes")
            notes = st.text_area("Notes", height=60)
            _reqs = {r["tir_no"] + "|" + r["id"]: r["label"] for r in _req_rows}
            req_options = list(_reqs) if inspection_tir else [""] + list(_reqs)
            req_label = "Satisfies Inspection requirement *" if inspection_tir else "Satisfies Inspection requirement (optional)"
            sel_req = st.selectbox(req_label, req_options,
                                   format_func=lambda k: _reqs[k] if k else "—") if _reqs else ""
            if st.form_submit_button("Issue Work Order", type="primary"):
                try:
                    if inspection_tir and not sel_req:
                        st.error("Select the Inspection preparation requirement before issuing this Work Order.")
                        return
                    _register_equipment_master_values(tag, ename, loc)
                    no = db.create_job("WO", d, ex, desc, wr_no=wr.get("doc_no"), actor=ROLE,
                                       requesting_dept=req, tag_no=tag, equipment_name=ename,
                                       location=loc, cost_center=cc, category=cat, priority=prio,
                                       est_hours=est or None, contact=wr.get("contact"),
                                       planning_note=planning_note, notes=notes, need_crane=crane, need_forklift=fork,
                                       need_scaffold=scaf, need_transport=trans)
                    msg = f"Issued — Work Order No.: {no}"
                    msg += _link_req(sel_req, no)
                    if crane or fork or scaf or trans:
                        msg += " — Support services required: issue a Service Request (SR)"
                    done(msg)
                except ValueError as e:
                    st.error(str(e))


    @st.dialog("Issue Service Request (SR)", width="large")
    def dlg_sr(wr=None, job_no=None, inspection_tir=None):
        if not wr or not wr.get("doc_no"):
            st.error("A Service Request cannot be issued without a Work Request.")
            return
        wr = wr or {}
        if wr:
            extra = wr.get("status") in ("CONVERTED", "SERVICE")
            st.info(f"Additional Service Request for request {wr['doc_no']}" if extra
                    else f"Convert request {wr['doc_no']} directly to a Service Request (without a Work Order)")
        pinfo = db.plan_wr_info(wr["doc_no"])
        _req_rows = db.tir_open_reqs(wr.get("doc_no"))
        if inspection_tir:
            _req_rows = [r for r in _req_rows if r["tir_no"] == inspection_tir]
            if not _req_rows:
                st.error("This Inspection Request has no unlinked preparation requirement available.")
                return
        if pinfo and "OTH" in pinfo["depts"]:
            st.info("🗓️ Annual Plan item maintained by an external party"
                    + (f" — Plan Notes (company): {pinfo['notes']}" if pinfo["notes"] else ""))
        jobs = [j["doc_no"] for j in db.query(
            "SELECT doc_no FROM jobs WHERE doc_type='WO' AND status!='C' ORDER BY doc_no")]
        # Executing Company / Contractor: choose an existing company or enter a new one
        ex_sel = _master_select("EXECUTOR", "Executing Company / Contractor *", None,
                                f"sr_exec_{wr.get('doc_no', '')}")
        with st.form(f"sr_form_{wr.get('doc_no', '')}_{job_no or ''}", border=False):
            c1, c2, c3 = st.columns(3)
            d = c1.date_input("Issue Date", value=date.today(), disabled=True)
            est = c2.number_input("Estimated Duration (hours)", min_value=0.0, step=1.0)
            if wr:
                job = None
                c3.markdown(f"**Request:** {wr['doc_no']}")
            else:
                job = c3.selectbox("Related Work Order (optional)", [""] + jobs,
                                   index=(jobs.index(job_no) + 1) if job_no in jobs else 0,
                                   format_func=lambda x: "—" if not x else x)
            req = wr.get("requesting_dept")
            st.markdown(f"**Requesting Department / Entity:** {wr.get('requesting_entity') or db.dept_label(req)}")
            stype = seg("Service Type", list(db.SERVICE_TYPES), "sr_type", lambda x: db.SERVICE_TYPES[x],
                        default="OTHER" if pinfo and "OTH" in pinfo["depts"] else None)
            prio = seg("Priority", list(db.PRIORITY), f"sr_priority_{wr.get('doc_no', '')}", fmt_prio,
                       default=wr.get("priority") or "Normal")
            tag, ename, eloc = equip_inputs({"tag_no": wr.get("tag_no"),
                                             "name": wr.get("equipment_name"),
                                             "location": wr.get("location")}, f'equip_sr_{wr.get("doc_no", "")}')
            c7, c8, c9 = st.columns(3)
            fd = c7.date_input("From Date", date.today())
            td = c8.date_input("To Date", date.today())
            contact_default = wr.get("contact") or ""
            if contact_default == "TEST-CONTACT-1059":
                contact_default = ""
            contact = c9.text_input("Contact / Phone", value=contact_default)
            desc = st.text_area("Required Service Description", value=wr.get("description") or "", height=70)
            note = st.text_input("Planning Notes")
            notes = st.text_area("Notes", height=60)
            _reqs = {r["tir_no"] + "|" + r["id"]: r["label"] for r in _req_rows}
            req_options = list(_reqs) if inspection_tir else [""] + list(_reqs)
            req_label = "Satisfies Inspection requirement *" if inspection_tir else "Satisfies Inspection requirement (optional)"
            sel_req = st.selectbox(req_label, req_options,
                                   format_func=lambda k: _reqs[k] if k else "—") if _reqs else ""
            if st.form_submit_button("Issue Service Request", type="primary"):
                try:
                    if inspection_tir and not sel_req:
                        st.error("Select the Inspection preparation requirement before issuing this Service Request.")
                        return
                    if not phone_is_valid(contact):
                        st.error("Contact / Phone must contain digits only.")
                        return
                    if not ex_sel:
                        st.error("Executing Company / Contractor is required.")
                        return
                    _register_equipment_master_values(tag, ename, eloc)
                    db.add_master_data("EXECUTOR", ex_sel, _dept_user["username"], ROLE) if not any(
                        x["value"].casefold() == ex_sel.casefold()
                        for x in db.list_master_data("EXECUTOR", include_inactive=True)) else None
                    no = db.create_sr(d, stype, desc, req, job or None, tag, fd, td,
                                      est or None, None, contact, note,
                                      equipment_name=ename, location=eloc, actor=ROLE,
                                      wr_no=wr.get("doc_no"), executor=ex_sel, priority=prio, notes=notes)
                    done(f"Issued — Service Request No.: {no}" + _link_req(sel_req, no))
                except ValueError as e:
                    st.error(str(e))


    @st.dialog("Return Work Request for Correction")
    def dlg_reject(wr_no):
        st.markdown(f"**{wr_no}**")
        reason = st.text_area("Reason for return (required and visible to requester)")
        if st.button("Return to Requester", type="primary"):
            try:
                db.wr_review(wr_no, "RETURN", ROLE, reason)
                done(f"Work Request returned for correction: {wr_no}")
            except ValueError as e:
                st.error(str(e))


    @st.dialog("Set Maintenance Category")
    def dlg_classify(job):
        st.markdown(f"**{job['doc_no']}** — {job['description'][:80]}")
        cat = seg("Maintenance Category", list(db.CATEGORY), f"cls_{job['doc_no']}", fmt_cat, default="CM")
        if st.button("Save Classification", type="primary"):
            db.set_job_category(job["doc_no"], cat, ROLE)
            done(f"Classified {job['doc_no']}: {fmt_cat(cat)}")


    @st.dialog("Issue Technical Inspection Request (TIR)", width="large")
    def dlg_tir(wr=None):
        """Planning issues a general Technical Inspection Request to INSP, linked to the main Work Request.
        The inspection types decide which sections the Inspection report contains."""
        if not wr or not wr.get("doc_no"):
            st.error("A Technical Inspection Request cannot be issued without a Work Request.")
            return
        st.info(f"Technical Inspection Request for Work Request {wr['doc_no']} — routed to Inspection (INSP). "
                "Inspection studies it and sends Planning any preparation it needs (scaffolding, opening, cleaning...).")
        base = {"tag_no": wr.get("tag_no"), "name": wr.get("equipment_name"), "location": wr.get("location")}
        with st.form(f"tir_form_{wr.get('doc_no', '')}", border=False):
            c1, c2, c3 = st.columns(3)
            d = c1.date_input("Issue Date", value=date.today(), disabled=True)
            reason = c2.selectbox("Reason for inspection", list(db.TIR_REASONS),
                                  format_func=lambda x: db.TIR_REASONS[x])
            state = c3.selectbox("Equipment status", list(db.EQUIP_STATES),
                                 format_func=lambda x: db.EQUIP_STATES[x])
            types = st.multiselect("Inspection types required *", list(db.INSP_TYPES),
                                   format_func=lambda x: db.INSP_TYPES[x],
                                   help="The inspection report shows a section for each selected type")
            c4, c5 = st.columns(2)
            priority_options = list(db.PRIORITY)
            priority_default = wr.get("priority") or "Normal"
            prio = c4.selectbox("Priority", priority_options,
                                index=priority_options.index(priority_default)
                                if priority_default in priority_options else 0,
                                format_func=fmt_prio)
            due = c5.date_input("Required by (optional)", value=None)
            tag, ename, eloc = equip_inputs(base)
            note = st.text_area("Inspection Note (required scope of work)",
                                value=wr.get("description") or "", height=80)
            notes = st.text_area("Notes", height=60)
            if st.form_submit_button("Issue Inspection Request", type="primary"):
                try:
                    no = db.create_tir(d, wr.get("doc_no"), types[0] if types else "", tag, ename, eloc,
                                       requesting_note=note or None, actor=ROLE, types=types,
                                       reason=reason, priority=prio, due_date=due, equip_state=state, notes=notes)
                    done(f"Issued — Inspection Request No.: {no} — submitted to Inspection")
                except ValueError as e:
                    st.error(str(e))


    @st.dialog("Inspection Requirements", width="large")
    def dlg_tir_study(tir):
        """Inspection records actual inspection operations separately from preparations."""
        st.markdown(f"**{tir['doc_no']}** — {tir['types_ar']}")
        if tir.get("requesting_note"):
            st.info(f"Planning Note: {tir['requesting_note']}")
        st.markdown("**Inspection Operations**")
        st.caption("Define each actual inspection operation. Each operation receives its own report. "
                   "These are separate from the preparation work listed below.")
        operation_labels = list(db.INSP_TYPES.values())
        operation_codes = {value: key for key, value in db.INSP_TYPES.items()}
        operations = pd.DataFrame([
            {"id": row.get("id"), "type": db.INSP_TYPES.get(row.get("type"), row.get("type")),
             "detail": row.get("detail") or ""}
            for row in tir.get("inspection_requirements", [])
        ], columns=["id", "type", "detail"])
        operation_edit = st.data_editor(
            operations, key=f"tir_operations_{tir['doc_no']}", num_rows="dynamic",
            hide_index=True, width="stretch", disabled=["id"],
            column_config={
                "id": st.column_config.TextColumn("Ref"),
                "type": st.column_config.SelectboxColumn("Inspection Operation", options=operation_labels),
                "detail": st.column_config.TextColumn("Scope / location", width="large"),
            },
        )
        inspection_rows = [
            {"id": row["id"] if isinstance(row["id"], str) and row["id"] else None,
             "type": operation_codes.get(row["type"], ""),
             "detail": row["detail"] if isinstance(row["detail"], str) else ""}
            for row in operation_edit.to_dict("records")
            if isinstance(row.get("type"), str) and row["type"]
        ]

        st.divider()
        st.markdown("**Preparation Requirements**")
        st.caption("Record what Planning must arrange before inspection (scaffolding, opening a tank / vessel, "
                   "surface cleaning, insulation removal, isolation...). Planning issues the Service Request or "
                   "Work Order on the main Work Request. Leave this table empty if no preparation is needed.")
        kinds = list(db.REQ_KINDS.values())
        code = {value: key for key, value in db.REQ_KINDS.items()}
        base = pd.DataFrame([
            {"id": row["id"], "kind": db.REQ_KINDS.get(row["kind"]), "detail": row["detail"],
             "state": row["state_ar"]}
            for row in tir["reqs"]
        ], columns=["id", "kind", "detail", "state"])
        ed = st.data_editor(
            base, key=f"treq_{tir['doc_no']}", num_rows="dynamic", hide_index=True,
            width="stretch", disabled=["id", "state"],
            column_config={
                "id": st.column_config.TextColumn("Ref"),
                "kind": st.column_config.SelectboxColumn("Requirement", options=kinds),
                "detail": st.column_config.TextColumn("Location / details", width="large"),
                "state": st.column_config.TextColumn("Planning document"),
            },
        )
        preparation_rows = [
            {"id": row["id"] if isinstance(row["id"], str) and row["id"] else None,
             "kind": code.get(row["kind"], ""),
             "detail": row["detail"] if isinstance(row["detail"], str) else ""}
            for row in ed.to_dict("records")
            if isinstance(row.get("kind"), str) and row["kind"]
        ]
        if st.button("Save Inspection Operations and Send Preparations to Planning",
                     type="primary", key=f"tir_study_save_{tir['doc_no']}"):
            try:
                db.tir_study(
                    tir["doc_no"], preparation_rows, ROLE,
                    inspection_requirements=inspection_rows,
                )
                done(f"Inspection study saved for {tir['doc_no']}")
            except ValueError as e:
                st.error(str(e))


    @st.dialog("Technical Inspection Report", width="large")
    def dlg_tir_submit(tir, report):
        """INSP records and submits the report for one inspection operation."""
        report_no = report["report_no"]
        st.markdown(f"**{tir['doc_no']}** — **{report_no}**")
        requirement = next(
            (x for x in tir.get("inspection_requirements", [])
             if x.get("id") == report.get("requirement_id")), None
        )
        if requirement:
            st.caption(
                f"{db.INSP_TYPES.get(requirement.get('type'), requirement.get('type'))}"
                + (f" — {requirement.get('detail')}" if requirement.get("detail") else "")
            )
        if tir.get("requesting_note"):
            st.info(f"Planning Note: {tir['requesting_note']}")
        form = tir_form.edit_form(tir, report.get("form") or {}, report_no=report_no)
        errs, warns = tir_form.validate(form)
        for e in errs:
            st.error(e)
        for w in warns:
            st.warning(w)
        c1, c2 = st.columns(2)
        if c1.button("💾 Save Draft", key=f"tf_draft_{report_no}", use_container_width=True):
            try:
                db.save_tir_form(tir["doc_no"], form, ROLE, report_id=report_no)
                done(f"Draft saved {report_no}")
            except ValueError as e:
                st.error(str(e))
        if c2.button("Submit Report to Planning", type="primary", disabled=bool(errs),
                     key=f"tf_submit_{report_no}", use_container_width=True):
            summary = tir_form.summarize(form)
            try:
                db.submit_tir(
                    tir["doc_no"], summary["findings"], summary["recommendations"] or None,
                    actor=ROLE, form_data=form, report_id=report_no,
                )
                done(f"Inspection Report {report_no} submitted to Planning")
            except ValueError as e:
                st.error(str(e))


    @st.dialog("Add Equipment")
    def dlg_equipment():
        st.caption("Major equipment is registered by Tag No.; other equipment by name and location.")
        with st.form("eq_form", border=False):
            a_, b_ = st.columns(2)
            tag = a_.text_input("Tag No. (if available)")
            name = b_.text_input("Equipment Name")
            c_, d_ = st.columns(2)
            loc = c_.text_input("Location")
            cc = d_.text_input("Cost Center")
            e1, e2, e3 = st.columns(3)
            ecls = e1.text_input("Equipment Type (Pumps, Valves, etc.)")
            edept = e2.selectbox("Responsible Maintenance Department", [""] + MAINT,
                                 format_func=lambda x: "—" if not x else db.dept_label(x))
            eint = e3.number_input("Overhaul Interval (operating hours)", min_value=0.0, step=1000.0)
            if st.form_submit_button("Add", type="primary"):
                try:
                    db.save_equipment(tag, name, loc, cc, actor=ROLE,
                                      eq_class=ecls or None, maint_dept=edept or None,
                                      overhaul_interval=eint or None)
                    done("Equipment added")
                except ValueError as e:
                    st.error(str(e))


    @st.dialog("Record Work Hours", width="large")
    def dlg_labor(job_no):
        st.markdown(f"**{job_no}**")
        with st.form(f"lab_{job_no}", border=False):
            a, b = st.columns(2)
            wd = a.date_input("Work Date", date.today(), disabled=True)
            h1, h2, h3, h4 = st.columns(4)
            spv = h1.number_input("SPV", min_value=0.0, step=0.5)
            tech = h2.number_input("TECH", min_value=0.0, step=0.5)
            ot = h3.number_input("OV.T", min_value=0.0, step=0.5)
            cont = h4.number_input("CONT", min_value=0.0, step=0.5)
            note = st.text_input("Note")
            if st.form_submit_button("Record", type="primary"):
                try:
                    db.add_labor(job_no, wd, 0, spv, tech, ot, cont, note or None,
                                  actor=_dept_user["display_name"], actor_dept=ROLE)
                    done("Hours recorded")
                except ValueError as e:
                    st.error(str(e))


    @st.dialog("Add Spare Part", width="large")
    def dlg_spare(job_no):
        st.markdown(f"**{job_no}**")
        with st.form(f"sp_{job_no}", border=False):
            a, b, c = st.columns([1, 3, 1])
            stock = a.text_input("Stock No.")
            sd = b.text_input("Description")
            un = c.text_input("Unit")
            d_, e = st.columns(2)
            q = d_.number_input("Quantity", min_value=0.0, step=1.0)
            rt = e.number_input("Returned", min_value=0.0, step=1.0)
            if st.form_submit_button("Add", type="primary"):
                db.add_spare(job_no, stock, sd, un, q, rt,
                               actor=_dept_user["display_name"], actor_dept=ROLE)
                done("Added successfully")

    return {
        "wr": dlg_wr,
        "jc": dlg_jc,
        "wo": dlg_wo,
        "sr": dlg_sr,
        "reject": dlg_reject,
        "classify": dlg_classify,
        "tir": dlg_tir,
        "tir_study": dlg_tir_study,
        "tir_submit": dlg_tir_submit,
        "equipment": dlg_equipment,
        "labor": dlg_labor,
        "spare": dlg_spare,
    }
