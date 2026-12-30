"""Inspection cycle with separate operations, reports and independent dispatch."""
import pytest

import database as db
import tir_form as tf


def _new_tir(today, types=("VISUAL", "SHUTDOWN")):
    wr = db.create_wr(today, "REF", "M", "Inspect vessel", tag_no="V-1", actor="REF")
    return wr, db.create_tir(today, wr, "", actor="PLN", types=list(types), reason="SHUTDOWN")


def test_stages_and_requirements(today):
    wr, t = _new_tir(today)
    assert db.get_tir(t)["stage"] == "STUDY"
    db.tir_study(t, [{"kind": "SCAFFOLD", "detail": "shell"}, {"kind": "OPEN", "detail": "manway"}], "INSP")
    assert db.get_tir(t)["stage"] == "ISSUE"             # waiting for Planning documents
    sr = db.create_sr(today, "SCAFFOLD", "Scaffold", "REF", wr_no=wr, actor="PLN", executor="A", tag_no="V-1")
    wo = db.create_job("WO", today, "M", "Open manway", wr_no=wr, actor="PLN", requesting_dept="REF", tag_no="V-1")
    db.tir_link_req(t, "R1", sr, "PLN")
    db.tir_link_req(t, "R2", wo, "PLN")
    assert db.get_tir(t)["stage"] == "PREP"
    related = db.related_docs(t)
    assert {wr, sr, wo}.issubset(set(related))
    assert t in db.related_docs(sr) and t in db.related_docs(wo)
    with pytest.raises(ValueError):                      # a linked requirement is locked
        db.tir_study(t, [{"id": "R1", "kind": "OTHER", "detail": "x"}], "INSP")
    db.set_sr_status(sr, "C", remarks="Service completed; no separate labor hours were required", actor="PLN", delay_evaluation="Service Delivered on Time")
    db.set_stock_checked(wo, True, "M")
    db.set_job_status(wo, "C", 100,
                      remarks="Work completed; no separate labor hours were recorded", actor="M")
    # Every completed document linked to an inspection requirement must be
    # explicitly accepted by Inspection before preparation is considered complete.
    assert db.get_tir(t)["stage"] == "ACCEPT"
    db.accept_sr(sr, actor="INSP", accept=True, note="Assistance accepted for inspection")
    # The Work Order is complete but still awaits Inspection acceptance.
    assert db.get_tir(t)["stage"] == "PREP"
    db.accept_job(wo, actor="INSP", accept=True, note="Work accepted for inspection")
    assert db.get_tir(t)["stage"] == "READY"


def test_independent_reports_and_single_request_dispatch(today):
    wr, t = _new_tir(today)
    db.tir_study(
        t, [{"kind": "SCAFFOLD", "detail": "access"}], "INSP",
        inspection_requirements=[
            {"id": "I1", "type": "VISUAL", "detail": "External shell"},
            {"id": "I2", "type": "SHUTDOWN", "detail": "Internal inspection"},
        ],
    )
    request = db.get_tir(t)
    assert [x["id"] for x in request["inspection_requirements"]] == ["I1", "I2"]
    assert [x["type"] for x in request["inspection_requirements"]] == ["VISUAL", "SHUTDOWN"]
    assert [x["detail"] for x in request["inspection_requirements"]] == [
        "External shell", "Internal inspection"
    ]
    assert [x["id"] for x in request["reqs"]] == ["R1"]
    assert len(request["reports"]) == 2
    assert {x["requirement_id"] for x in request["reports"]} == {"I1", "I2"}

    preparation_sr = db.create_sr(
        today, "SCAFFOLD", "Provide access scaffold", "REF",
        wr_no=wr, actor="PLN", executor="Contractor", tag_no="V-1",
    )
    db.tir_link_req(t, "R1", preparation_sr, "PLN")
    linked_request = db.get_tir(t)
    assert len(linked_request["inspection_requirements"]) == 2
    assert len(linked_request["reports"]) == 2
    db.set_sr_status(
        preparation_sr, "C",
        remarks="Scaffold installed; no separate labor entry", actor="PLN", delay_evaluation="Service Delivered on Time",
    )
    first_report_no = db.get_tir(t)["reports"][0]["report_no"]
    with pytest.raises(ValueError, match="preparation requirements"):
        db.submit_tir(
            t, "Premature inspection report", actor="INSP",
            form_data={"summary": "Premature"}, report_id=first_report_no,
        )
    db.accept_sr(preparation_sr, actor="INSP", accept=True,
                 note="Preparation accepted for inspection")

    db.set_tir_status(t, "O", actor="INSP")
    form = {"summary": "No corrosion", "verdict": "SATISFACTORY",
            "action_required": "BOXUP", "recommendations": "Box-up the vessel",
            "prepared_by": "F. Alguriti", "paper_ref": "57/26"}
    errs, _ = tf.validate(form)
    assert not errs

    first, second = db.get_tir(t)["reports"]
    first_form = dict(form, paper_ref="57/26-A", summary="Visual inspection clear")
    second_form = dict(form, paper_ref="57/26-B", summary="Shutdown inspection clear")
    first_summary = tf.summarize(first_form)
    db.save_tir_form(t, first_form, "INSP", report_id=first["report_no"])
    db.submit_tir(t, first_summary["findings"], first_summary["recommendations"],
                  actor="INSP", form_data=first_form, report_id=first["report_no"])

    after_first = db.get_tir(t)
    assert after_first["status"] == "O"
    assert after_first["stage"] == "SEND"
    assert after_first["reports"][0]["status"] == "SUBMITTED"
    assert after_first["reports"][1]["status"] == "DRAFT"
    assert after_first["reports"][1]["form"] == {}
    assert db.tir_view(after_first["stage"], "PLN", after_first) == "ACT"
    assert db.tir_view(after_first["stage"], "INSP", after_first) == "ACT"

    db.tir_send(t, "PLN", "First operation report", True, report_id=first["report_no"])
    after_first_send = db.get_tir(t)
    assert after_first_send["sent_at"] is None
    assert after_first_send["stage"] == "INSP"
    assert len(db.tir_sent_for_wr(wr)) == 1
    assert not db.wr_ready_for_requester_close(wr)

    wr2 = db.create_wr(today, "REF", "M", "Follow-up for first inspection report",
                       tag_no="V-1", actor="REF")
    db.link_wr_to_tir(wr2, t, "REF", report_no=first["report_no"])

    second_summary = tf.summarize(second_form)
    db.submit_tir(t, second_summary["findings"], second_summary["recommendations"],
                  actor="INSP", form_data=second_form, report_id=second["report_no"])
    assert db.get_tir(t)["status"] == "C"
    assert db.get_tir(t)["sent_at"] is None
    db.tir_send(t, "PLN", "Second operation report", True, report_id=second["report_no"])

    completed = db.get_tir(t)
    assert completed["stage"] == "SENT"
    assert completed["sent_at"]
    assert db.wr_ready_for_requester_close(wr)
    sent = db.tir_sent_for_wr(wr)
    assert {x["report_no"] for x in sent} == {
        first["report_no"], second["report_no"]
    }
    assert {x["report_form"]["paper_ref"] for x in sent} == {"57/26-A", "57/26-B"}



def test_historical_work_hierarchy_waits_for_every_report_to_be_sent(today):
    _, tir = _new_tir(today)
    db.tir_study(tir, [], "INSP")
    reports = db.get_tir(tir)["reports"]
    db.set_tir_status(tir, "O", actor="INSP")

    first_form = {"summary": "Visual findings", "verdict": "SATISFACTORY",
                  "prepared_by": "Inspector A"}
    db.submit_tir(tir, "Visual findings", actor="INSP",
                  form_data=first_form, report_id=reports[0]["report_no"])
    db.tir_send(tir, "PLN", has_recs=False, report_id=reports[0]["report_no"])

    docs = {tir: [{
        "kind": "TIR", "doc_no": tir, "status": "O", "progress": 0,
        "start_date": today.isoformat(), "end_date": None, "done_date": None,
        "closed": False, "report_count": 2,
    }]}
    db._apply_daily_historical_state(docs, today.isoformat(), db.timeline(tir))
    assert docs[tir][0]["status"] == "O"
    assert docs[tir][0]["closed"] is False

    second_form = {"summary": "Shutdown findings", "verdict": "SATISFACTORY",
                   "prepared_by": "Inspector B"}
    db.submit_tir(tir, "Shutdown findings", actor="INSP",
                  form_data=second_form, report_id=reports[1]["report_no"])
    docs = {tir: [{
        "kind": "TIR", "doc_no": tir, "status": "O", "progress": 0,
        "start_date": today.isoformat(), "end_date": None, "done_date": None,
        "closed": False, "report_count": 2,
    }]}
    db._apply_daily_historical_state(docs, today.isoformat(), db.timeline(tir))
    assert docs[tir][0]["status"] == "C"
    assert docs[tir][0]["closed"] is False
    assert docs[tir][0]["progress"] == 90

    db.tir_send(tir, "PLN", has_recs=False, report_id=reports[1]["report_no"])
    docs = {tir: [{
        "kind": "TIR", "doc_no": tir, "status": "O", "progress": 0,
        "start_date": today.isoformat(), "end_date": None, "done_date": None,
        "closed": False, "report_count": 2,
    }]}
    db._apply_daily_historical_state(docs, today.isoformat(), db.timeline(tir))
    assert docs[tir][0]["status"] == "C"
    assert docs[tir][0]["closed"] is True
    assert docs[tir][0]["done_date"] == today.isoformat()


def test_legacy_single_report_remains_readable_and_dispatchable(today):
    wr, tir = _new_tir(today, types=("VISUAL",))
    legacy_form = {
        "paper_ref": "OLD-17", "summary": "Legacy inspection findings",
        "verdict": "SATISFACTORY", "recommendations": "",
    }
    with db.tx() as conn:
        conn.execute(
            "UPDATE inspection_reports SET status='C', submitted_at=?, sent_at=?, "
            "sent_by='PLN', sent_with_recs=0, form_json=? WHERE doc_no=?",
            (f"{today.isoformat()} 10:00:00", f"{today.isoformat()} 11:00:00",
             __import__("json").dumps(legacy_form), tir),
        )

    loaded = db.get_tir(tir)
    assert len(loaded["reports"]) == 1
    assert loaded["reports"][0]["legacy"] is True
    assert loaded["reports"][0]["form"]["paper_ref"] == "OLD-17"
    assert loaded["stage"] == "SENT"
    sent = db.tir_sent_for_wr(wr)
    assert len(sent) == 1
    assert sent[0]["report_form"]["paper_ref"] == "OLD-17"


def test_started_inspection_operation_cannot_be_redefined(today):
    _, tir = _new_tir(today, types=("VISUAL",))
    db.tir_study(tir, [], "INSP")
    report = db.get_tir(tir)["reports"][0]
    db.save_tir_form(
        tir, {"summary": "Draft started"}, "INSP", report_id=report["report_no"]
    )
    with pytest.raises(ValueError, match="cannot be modified"):
        db.tir_study(
            tir, [], "INSP",
            inspection_requirements=[
                {"id": "I1", "type": "UT", "detail": "Different operation"}
            ],
        )


def test_validation_requires_verdict_and_inspector():
    errs, _ = tf.validate({"summary": "x"})
    assert any("verdict" in e.lower() for e in errs) and any("inspector" in e.lower() for e in errs)



def test_needs_action_and_in_progress_views_are_role_correct():
    # The current owner of the next action sees Needs my action; the other party sees In progress.
    assert db.tir_view("STUDY", "INSP") == "ACT"
    assert db.tir_view("STUDY", "PLN") == "WAIT"
    assert db.tir_view("ISSUE", "PLN") == "ACT"
    assert db.tir_view("ISSUE", "INSP") == "WAIT"
    assert db.tir_view("PREP", "PLN") == "WAIT"
    assert db.tir_view("PREP", "INSP") == "WAIT"
    assert db.tir_view("ACCEPT", "INSP") == "ACT"
    assert db.tir_view("ACCEPT", "PLN") == "WAIT"
    assert db.tir_view("READY", "INSP") == "ACT"
    assert db.tir_view("READY", "PLN") == "WAIT"
    assert db.tir_view("INSP", "INSP") == "ACT"
    assert db.tir_view("INSP", "PLN") == "WAIT"
    assert db.tir_view("SEND", "PLN") == "ACT"
    assert db.tir_view("SEND", "INSP") == "WAIT"
    assert db.tir_view("SENT", "PLN") == "DONE"
    assert db.tir_view("SENT", "INSP") == "DONE"



def test_started_inspection_waits_while_linked_service_requests_are_pending(today):
    wr, t = _new_tir(today, types=("VISUAL",))
    db.tir_study(t, [{"kind": "SCAFFOLD", "detail": "access"},
                     {"kind": "OTHER", "detail": "insulation support"}], "INSP")
    sr1 = db.create_sr(today, "SCAFFOLD", "Provide scaffold", "REF",
                       wr_no=wr, actor="PLN", executor="Vendor A")
    sr2 = db.create_sr(today, "INSUL", "Provide insulation", "REF",
                       wr_no=wr, actor="PLN", executor="Vendor B")
    db.tir_link_req(t, "R1", sr1, "PLN")
    db.tir_link_req(t, "R2", sr2, "PLN")
    db.set_tir_status(t, "O", actor="INSP")
    db.set_sr_status(sr1, "C", remarks="Scaffolding provided; no separate labor entry", actor="PLN", delay_evaluation="Service Delivered on Time")
    # One service is complete, the other is still pending: the inspection request
    # remains in progress, not in Inspection's Needs My Action.
    assert db.get_tir(t)["stage"] == "PREP"
    assert db.tir_view(db.get_tir(t)["stage"], "INSP") == "WAIT"
    assert db.tir_view(db.get_tir(t)["stage"], "PLN") == "WAIT"
    db.set_sr_status(sr2, "C", remarks="Insulation service completed; no separate labor entry", actor="PLN", delay_evaluation="Service Delivered on Time")
    assert db.get_tir(t)["stage"] == "ACCEPT"
    db.accept_sr(sr1, actor="INSP", accept=True)
    assert db.get_tir(t)["stage"] == "PREP"
    db.accept_sr(sr2, actor="INSP", accept=True)
    assert db.get_tir(t)["stage"] == "INSP"
    assert db.tir_view(db.get_tir(t)["stage"], "INSP") == "ACT"




def test_inspection_can_only_accept_service_requests_linked_to_its_requirements(today):
    wr, tir = _new_tir(today, types=("VISUAL",))
    db.tir_study(tir, [{"kind": "SCAFFOLD", "detail": "access"}], "INSP")
    linked_sr = db.create_sr(today, "SCAFFOLD", "Inspection access", "REF",
                             wr_no=wr, actor="PLN", executor="Vendor A")
    unrelated_sr = db.create_sr(today, "SCAFFOLD", "Other service", "REF",
                                 wr_no=wr, actor="PLN", executor="Vendor B")
    db.tir_link_req(tir, "R1", linked_sr, "PLN")
    sr_requesters = {
        row["doc_no"]: row["requesting_dept"]
        for row in db.query(
            "SELECT doc_no, requesting_dept FROM service_requests WHERE doc_no IN (?, ?)",
            (linked_sr, unrelated_sr),
        )
    }
    assert sr_requesters[linked_sr] == "INSP"
    assert sr_requesters[unrelated_sr] == "REF"
    for sr in (linked_sr, unrelated_sr):
        db.set_sr_status(
            sr, "C", remarks="Service completed; no separate labor entry", actor="PLN",
            delay_evaluation="Service Delivered on Time"
        )

    with pytest.raises(ValueError, match="Inspection may do so only"):
        db.accept_sr(unrelated_sr, actor="INSP", accept=True)
    with pytest.raises(ValueError, match="Only the requesting department"):
        db.accept_sr(linked_sr, actor="REF", accept=True)
    with pytest.raises(ValueError, match="Only the requesting department"):
        db.accept_sr(linked_sr, actor="PLN", accept=True)
    db.accept_sr(linked_sr, actor="INSP", accept=False,
                 note="Access platform needs additional handrails")
    returned = db.query(
        "SELECT status, accepted_date FROM service_requests WHERE doc_no=?",
        (linked_sr,),
    )[0]
    assert returned["status"] == "O" and returned["accepted_date"] is None
    db.set_sr_status(
        linked_sr, "C", remarks="Handrails installed; service complete", actor="PLN",
        delay_evaluation="Service Delivered on Time"
    )
    db.accept_sr(linked_sr, actor="INSP", accept=True)
    accepted = db.query(
        "SELECT status, accepted_date, accepted_by FROM service_requests WHERE doc_no=?",
        (linked_sr,),
    )[0]
    assert accepted["status"] == "C"
    assert accepted["accepted_date"] and accepted["accepted_by"] == "INSP"
    assert db.get_tir(tir)["stage"] == "READY"


def test_inspection_study_and_draft_updates_are_audited_once(today):
    wr, tir = _new_tir(today, types=("VISUAL",))
    requirements = [{"kind": "SCAFFOLD", "detail": "east side access"}]
    db.tir_study(tir, requirements, "INSP")
    first = [e for e in db.timeline(tir) if e["event"] == "TIR_STUDIED"]
    assert len(first) == 1
    assert "east side access" in first[0]["new_value"]

    db.tir_study(tir, requirements, "INSP")
    assert len([e for e in db.timeline(tir) if e["event"] == "TIR_STUDIED"]) == 1

    draft = {"summary": "Initial visual inspection", "verdict": "SATISFACTORY"}
    db.save_tir_form(tir, draft, "INSP")
    db.save_tir_form(tir, draft, "INSP")
    edited = dict(draft, summary="Visual inspection completed")
    db.save_tir_form(tir, edited, "INSP")
    events = [e for e in db.timeline(tir) if e["event"] == "TIR_FORM_SAVED"]
    assert len(events) == 2
    assert "summary" in events[-1]["note"].lower()


def test_inspection_report_records_recommendations_and_equipment_changes(today):
    wr, tir = _new_tir(today, types=("VISUAL",))
    db.tir_study(tir, [], "INSP")
    db.set_tir_status(tir, "O", "INSP")
    db.submit_tir(tir, "No visible corrosion", "Monitor during next shutdown",
                  actor="INSP", condition="FAIR", vibration=0,
                  form_data={"verdict": "SATISFACTORY"})

    events = db.timeline(tir)
    submitted = [e for e in events if e["event"] == "TIR_SUBMITTED"]
    assert submitted and "Monitor during next shutdown" in submitted[-1]["note"]
    assert submitted[-1]["old_value"] == "DRAFT" and submitted[-1]["new_value"] == "SUBMITTED"

    equipment_events = [e for e in events if e["event"] == "TIR_EQUIPMENT_UPDATED"]
    assert any(e["field"] == "Equipment condition" and e["new_value"] == "FAIR"
               for e in equipment_events)
    assert not any(e["field"] == "Vibration (mm/s)" for e in equipment_events)
    equipment = db.query("SELECT vibration FROM equipment WHERE tag_no=?", ("V-1",))
    assert equipment and equipment[0]["vibration"] is None


def test_inspection_source_request_links_full_chain_bidirectionally(today):
    original_wr, tir = _new_tir(today, types=("VISUAL",))
    second_original_wr, second_tir = _new_tir(today, types=("VISUAL",))
    for report in (tir, second_tir):
        db.tir_study(report, [], "INSP")
        db.set_tir_status(report, "O", "INSP")
        db.submit_tir(report, "Inspection findings", "Repair the damaged support",
                      actor="INSP")
        db.tir_send(report, "PLN", "Report sent", True)

    follow_up_wr = db.create_wr(today, "REF", "M", "Repair damaged support",
                                 tag_no="V-1", actor="REF")
    db.link_wr_to_tir(follow_up_wr, tir, "REF")
    db.link_wr_to_tir(follow_up_wr, tir, "REF")  # Repeating the same source link is a no-op.
    db.link_wr_to_tir(follow_up_wr, second_tir, "REF")

    related = db.related_docs(follow_up_wr)
    assert tir in related and second_tir in related
    assert original_wr in related and second_original_wr in related
    assert follow_up_wr in db.related_docs(tir)
    assert follow_up_wr in db.related_docs(second_tir)
    source_events = [e for e in db.timeline(follow_up_wr) if e["event"] == "WR_FROM_TIR"]
    assert [e["note"] for e in source_events] == [tir, second_tir]
    tir_events = db.timeline(tir)
    assert all(e["doc_no"] == tir for e in tir_events)
    assert not any(e["event"] == "WR_FROM_TIR" for e in tir_events)



def test_inspection_alone_accepts_work_orders_linked_to_its_requirements(today):
    wr, tir = _new_tir(today, types=("VISUAL",))
    db.tir_study(tir, [{"kind": "OPEN", "detail": "manway access"}], "INSP")
    wo = db.create_job(
        "WO", today, "M", "Open manway for inspection", wr_no=wr,
        actor="PLN", requesting_dept="REF", tag_no="V-1",
    )
    db.tir_link_req(tir, "R1", wo, "PLN")
    wo_requester = db.query(
        "SELECT requesting_dept FROM jobs WHERE doc_no=?", (wo,)
    )[0]["requesting_dept"]
    assert wo_requester == "INSP"
    db.set_stock_checked(wo, True, "M")
    db.set_job_status(
        wo, "C", 100,
        remarks="Manway opened; work completed", actor="M",
    )

    assert db.get_tir(tir)["stage"] == "ACCEPT"
    requirement = db.get_tir(tir)["reqs"][0]
    assert requirement["doc_type"] == "WO"
    assert requirement["state_ar"].endswith("Awaiting Inspection Acceptance")

    with pytest.raises(ValueError, match="Only Inspection"):
        db.accept_job(wo, actor="REF", accept=True)
    with pytest.raises(ValueError, match="Only Inspection"):
        db.accept_job(wo, actor="PLN", accept=True)

    db.accept_job(wo, actor="INSP", accept=True, note="Accepted for inspection")
    accepted = db.query(
        "SELECT accepted_date, accepted_by FROM jobs WHERE doc_no=?", (wo,)
    )[0]
    assert accepted["accepted_date"] and accepted["accepted_by"] == "INSP"
    assert db.get_tir(tir)["stage"] == "READY"


def test_annual_inspection_plan_item_uses_ordinary_wr_and_preserves_plan_link(today):
    preview = [{
        "executing_department": "INSP",
        "equipment_number": "V-PLAN-INSPECT-01",
        "location": "Unit 1",
        "inspection_type": "VISUAL",
        "month": today.month,
        "notes": "Annual inspection",
    }]
    db.inspection_plan_import(today.year, "REF", preview, actor="PLN")

    due = db.plan_due_items("REF", on_date=today, plan_type="INSPECTION")
    inspection_item = next(
        item for item in due if item["plan_type"] == "INSPECTION:VISUAL"
    )
    assert inspection_item["state"] == "DUE"
    assert inspection_item["code"].startswith("IP-")

    wr = db.plan_send_wr(inspection_item["ref"], "REF")
    request = db.query(
        "SELECT plan_ref, plan_code, need, exec_dept FROM work_requests WHERE doc_no=?",
        (wr,),
    )[0]
    assert request["plan_ref"] == inspection_item["ref"]
    assert request["plan_code"] == inspection_item["code"]
    assert not request["need"]
    assert not request["exec_dept"]

    tir = db.create_tir(
        today, wr, "Annual visual inspection", actor="PLN",
        types=["VISUAL"], reason="SHUTDOWN",
    )
    inspection = db.get_tir(tir)
    assert inspection["wr_no"] == wr
    assert inspection["plan_code"] == inspection_item["code"]
    assert db.plan_code_docs(inspection_item["code"])
