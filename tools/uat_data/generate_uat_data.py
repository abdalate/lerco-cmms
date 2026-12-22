# -*- coding: utf-8 -*-
"""Build a small, scenario-driven UAT database for LERCO CMMS.

Run from the repository root:
    python tools/uat_data/generate_uat_data.py
    python tools/uat_data/generate_uat_data.py --force
    python tools/uat_data/generate_uat_data.py --workdays 6,0,1,2,3

This creates cmms_uat.db, never cmms.db or the pytest database.
Only databases carrying this generator's ownership marker may be replaced.
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB = ROOT / "cmms_uat.db"
MARKER_TABLE = "_lerco_uat_metadata"
MARKER_VALUE = "lerco-cmms-uat-v1"


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default=str(DEFAULT_DB),
                        help="UAT database path (must not be cmms.db)")
    parser.add_argument("--force", action="store_true",
                        help="Recreate only a database previously made by this UAT generator")
    parser.add_argument("--workdays", default="6,0,1,2,3",
                        help="Working weekdays using Python numbering (Mon=0 ... Sun=6); default Sun-Thu")
    return parser.parse_args()


def parse_workdays(value: str) -> set[int]:
    try:
        result = {int(part.strip()) for part in value.split(",") if part.strip()}
    except ValueError as exc:
        raise SystemExit("--workdays must be comma-separated weekday numbers from 0 to 6") from exc
    if not result or any(day not in range(7) for day in result):
        raise SystemExit("--workdays must contain one or more weekday numbers from 0 to 6")
    return result


def prepare_output(path: Path, force: bool) -> Path:
    path = path.expanduser().resolve()
    if path.name.lower() == "cmms.db":
        raise SystemExit("Refusing to use cmms.db. Choose a separate UAT database filename.")
    if path.exists():
        if not force:
            raise SystemExit(
                f"Output already exists: {path}\n"
                "Use --force only to recreate a database made by this UAT generator."
            )
        try:
            with sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True) as con:
                row = con.execute(
                    f"SELECT value FROM {MARKER_TABLE} WHERE key='owner'"
                ).fetchone()
        except sqlite3.Error:
            row = None
        if not row or row[0] != MARKER_VALUE:
            raise SystemExit("Refusing to replace this file: UAT generator ownership marker was not found.")
        path.unlink()
        for suffix in ("-wal", "-shm"):
            sidecar = Path(str(path) + suffix)
            if sidecar.exists():
                sidecar.unlink()
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def date_range(start: date, end: date):
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)


def add_workdays(day: date, amount: int, workdays: set[int]) -> date:
    if amount == 0:
        return day
    step = 1 if amount > 0 else -1
    remaining = abs(amount)
    current = day
    while remaining:
        current += timedelta(days=step)
        if current.weekday() in workdays:
            remaining -= 1
    return current


def most_recent_workday(day: date, workdays: set[int]) -> date:
    current = day
    while current.weekday() not in workdays:
        current -= timedelta(days=1)
    return current


def main():
    args = parse_args()
    workdays = parse_workdays(args.workdays)
    output = prepare_output(Path(args.output), args.force)

    os.environ["CMMS_DB_PATH"] = str(output)
    sys.path.insert(0, str(ROOT))
    import database as db

    original_now_fn = db.NOW_FN
    today = date.today()
    calendar_start = today - timedelta(days=90)
    try:
        db.NOW_FN = lambda: datetime.combine(today, time(10, 0))
        db.init_db()

        with sqlite3.connect(output) as con:
            con.execute(
                f"CREATE TABLE {MARKER_TABLE}(key TEXT PRIMARY KEY, value TEXT NOT NULL)"
            )
            con.execute(f"INSERT INTO {MARKER_TABLE}(key,value) VALUES('owner',?)",
                        (MARKER_VALUE,))
            con.execute(f"INSERT INTO {MARKER_TABLE}(key,value) VALUES('created_for',?)",
                        ("UAT - synthetic workflow and maintenance home scenarios",))
            con.execute(f"INSERT INTO {MARKER_TABLE}(key,value) VALUES('created_on',?)",
                        (today.isoformat(),))
            con.execute(f"""
                CREATE TABLE uat_scenarios(
                    scenario_key TEXT PRIMARY KEY,
                    document_no TEXT NOT NULL,
                    expected_queue TEXT NOT NULL,
                    expected_reason TEXT NOT NULL,
                    scenario_note TEXT NOT NULL
                )
            """)

        # This UAT calendar is deliberately explicit and independently configurable.
        for day in date_range(calendar_start, today):
            day_type = "NORMAL" if day.weekday() in workdays else "NON_WORKING"
            db.set_daily_workday_type(day, day_type, "UAT_SETUP", "PLN")

        admin_user = "uat.admin"
        admin_password = "UAT-Admin-Only-2026!"
        dept_password = "UAT-User-Only-2026!"
        db.create_admin_account(admin_user, admin_password)
        admin_token = db.admin_login(admin_user, admin_password)
        if not admin_token:
            raise RuntimeError("Could not authenticate the newly created UAT administrator.")

        weekly_schedule = {weekday: weekday in workdays for weekday in range(7)}
        for dept in ("M", "E", "I", "PLN"):
            db.admin_set_department_work_calendar(
                admin_token, dept, weekly_schedule, calendar_start
            )

        priorities = {
            name: {"response_hours": 4, "processing_hours": 4}
            for name in ("Emergency", "Urgent", "Shutdown", "Normal")
        }
        db.admin_set_attention_sla_settings(admin_token, priorities)

        approved_headcount = {"M": 20, "E": 12, "I": 10}
        for dept, approved in approved_headcount.items():
            db.set_department_approved(dept, approved, admin_token)

        users = [
            ("uat.ref", "REF UAT User", "REF"),
            ("uat.om", "Oil Movement UAT User", "OM"),
            ("uat.m", "Mechanical UAT User", "M"),
            ("uat.e", "Electrical UAT User", "E"),
            ("uat.i", "Instrumentation UAT User", "I"),
            ("uat.pln", "Planning UAT User", "PLN"),
            ("uat.insp", "Inspection UAT User", "INSP"),
        ]
        for username, display_name, dept in users:
            db.create_department_user(
                admin_token, username, dept_password, dept, display_name
            )

        # Synthetic contractor names only; historical company/person names are not copied.
        contractors = (
            "UAT Mechanical Services",
            "UAT Thermal Insulation Services",
            "UAT Scaffolding Services",
        )
        with db.tx() as conn:
            for contractor in contractors:
                conn.execute("INSERT OR IGNORE INTO executors(name) VALUES(?)", (contractor,))

        # Seed recent attendance so maintenance labour entries can be validated against capacity.
        manpower_days = set()
        attendance_end = most_recent_workday(today, workdays)
        for offset in range(24, -1, -1):
            day = add_workdays(attendance_end, -offset, workdays)
            if day < calendar_start:
                continue
            for dept, values in {
                "M": dict(supervisors=3, technicians=14, leave_n=1, absent=1, sick=1, contract=2),
                "E": dict(supervisors=2, technicians=7, leave_n=1, absent=1, sick=1, contract=1),
                "I": dict(supervisors=2, technicians=6, leave_n=1, absent=1, sick=0, contract=1),
            }.items():
                accounted = sum(
                    values.get(field, 0)
                    for field in (
                        "supervisors", "technicians", "leave_n", "absent",
                        "sick", "in_train", "ex_train", "shift_rest", "other",
                    )
                )
                if accounted != approved_headcount[dept]:
                    raise RuntimeError(
                        f"UAT manpower profile for {dept} accounts for {accounted}, "
                        f"but approved headcount is {approved_headcount[dept]}."
                    )
                db.NOW_FN = lambda d=day: datetime.combine(d, time(9, 0))
                db.save_manpower(day, dept, actor_dept=dept, **values)
                manpower_days.add((day.isoformat(), dept))

        equipment = {
            "pump": ("UAT-P-101", "Process Transfer Pump", "Process Area A"),
            "motor": ("UAT-M-201", "Electric Motor", "Utilities"),
            "valve": ("UAT-XV-301", "Control Valve", "Tank Farm North"),
            "instrument": ("UAT-PT-401", "Pressure Transmitter", "Process Area B"),
            "fire": ("UAT-FAS-501", "Fire Alarm Panel", "Control Room"),
            "exchanger": ("UAT-HX-601", "Heat Exchanger", "Crude Unit"),
            "tank": ("UAT-T-701", "Storage Tank", "Tank Farm South"),
        }

        scenario_rows = []

        def set_clock(day: date, hour: int = 10, minute: int = 0):
            db.NOW_FN = lambda d=day, h=hour, m=minute: datetime.combine(
                d, time(h, m)
            )

        def make_wr(key, day, requester, executor, description, eq_key,
                    priority="Normal", hour=8, minute=0, expected_queue="Work Requests Follow-up",
                    expected_reason="Open request in the Planning cycle"):
            tag, name, location = equipment[eq_key]
            set_clock(day, hour, minute)
            wr_no = db.create_wr(
                day, requester, executor, description,
                tag_no=tag, equipment_name=name, location=location,
                priority=priority, actor=requester,
                notes=f"UAT scenario: {key}",
            )
            scenario_rows.append((key, wr_no, expected_queue, expected_reason,
                                  f"{requester} request to {executor or 'Planning'}"))
            return wr_no

        def issue_wo(wr_no, day, dept, description, priority="Normal"):
            set_clock(day, 9, 0)
            return db.create_job(
                "WO", day, dept, description, actor="PLN", wr_no=wr_no,
                category="CM", priority=priority, est_hours=8,
                notes="UAT synthetic work order",
            )

        def start_wo(wo_no, day, dept, tech_hours=6):
            set_clock(day, 10, 0)
            db.set_stock_checked(wo_no, True, actor=dept)
            db.set_job_status(
                wo_no, "O", progress=20, remarks="Execution started - UAT",
                on_date=day, actor=dept,
            )
            db.add_labor(
                wo_no, day, workers=3, spv_hours=1, tech_hours=tech_hours,
                ot_hours=0, cont_hours=0, note="UAT daily execution entry",
                actor=f"UAT-{dept}", actor_dept=dept,
            )

        def complete_wo(wo_no, day, dept, tech_hours=5):
            set_clock(day, 15, 0)
            db.add_labor(
                wo_no, day, workers=3, spv_hours=1, tech_hours=tech_hours,
                ot_hours=0, cont_hours=0, note="UAT completion-day labour",
                actor=f"UAT-{dept}", actor_dept=dept,
            )
            db.set_job_status(
                wo_no, "C", progress=100,
                remarks="Work completed - UAT scenario",
                on_date=day, actor=dept,
            )

        # Maintenance-originated requests: this populates M's own Planning follow-up.
        old_new_day = add_workdays(today, -4, workdays)
        wr_m_new_overdue = make_wr(
            "M_WR_NEW_OVERDUE", old_new_day, "M", "E",
            "Inspect abnormal vibration and verify coupling alignment on the transfer pump.",
            "pump", "Emergency", 8,
            expected_queue="Work Requests Follow-up + Needs Attention",
            expected_reason="Planning response overdue",
        )

        recent_day = most_recent_workday(today, workdays)
        recent_hour = max(0, datetime.now().hour - 2) if recent_day == today else 21
        review_hour = min(23, recent_hour + 1)

        wr_m_new_recent = make_wr(
            "M_WR_NEW_WITHIN_SLA", recent_day, "M", "E",
            "Check and calibrate the pressure control transmitter.",
            "instrument", "Normal", recent_hour,
            expected_reason="Within response SLA; should not appear in Needs Attention",
        )

        study_request_day = add_workdays(today, -9, workdays)
        wr_m_study_overdue = make_wr(
            "M_WR_STUDY_OVERDUE", study_request_day, "M", "I",
            "Investigate recurring motor trip indication and verify the control signal.",
            "motor", "Urgent", 8,
            expected_queue="Work Requests Follow-up + Needs Attention",
            expected_reason="Planning processing overdue after review",
        )
        set_clock(add_workdays(today, -8, workdays), 10, 0)
        db.wr_review(wr_m_study_overdue, "STUDY", actor="PLN")

        wr_m_study_recent = make_wr(
            "M_WR_STUDY_WITHIN_SLA", recent_day, "M", "I",
            "Inspect the control valve position feedback.",
            "valve", "Shutdown", recent_hour,
            expected_reason="Under Review within processing SLA; stays in Follow-up, not Needs Attention",
        )
        set_clock(recent_day, review_hour, 0)
        db.wr_review(wr_m_study_recent, "STUDY", actor="PLN")

        wr_m_returned = make_wr(
            "M_WR_RETURNED_FOR_CORRECTION", add_workdays(today, -7, workdays), "M", "E",
            "Review the lighting circuit in the workshop.",
            "motor", "Normal", 8,
            expected_queue="No active follow-up queue",
            expected_reason="Returned request; awaiting correction by the requesting department",
        )
        set_clock(add_workdays(today, -7, workdays), 10, 0)
        db.wr_review(
            wr_m_returned, "RETURN", actor="PLN",
            reason="Insufficient technical detail - UAT",
        )

        # Converted maintenance-originated request, with its execution assigned to another section.
        wr_m_converted = make_wr(
            "M_WR_CONVERTED_TO_WO", add_workdays(today, -6, workdays), "M", "I",
            "Carry out preventive checks on the fire alarm control panel.",
            "fire", "Normal", 9,
            expected_reason="Converted to a Work Order; original request remains traceable",
        )
        wo_m_request = issue_wo(
            wr_m_converted, add_workdays(today, -6, workdays), "I",
            "Preventive checks on the fire alarm control panel",
        )
        start_wo(wo_m_request, add_workdays(today, -5, workdays), "I", tech_hours=5)

        # A maintenance-originated request that Planning converts to a thermal-insulation service.
        wr_m_service = make_wr(
            "M_WR_THERMAL_INSULATION", add_workdays(today, -5, workdays), "M", "E",
            "Inspect damaged thermal insulation on the heat exchanger and arrange repair.",
            "exchanger", "Urgent", 9,
        )
        set_clock(add_workdays(today, -5, workdays), 11, 0)
        sr_no = db.create_sr(
            add_workdays(today, -5, workdays), "INSUL",
            "Repair damaged thermal insulation around the heat exchanger.",
            requesting_dept="M", wr_no=wr_m_service,
            tag_no=equipment["exchanger"][0],
            equipment_name=equipment["exchanger"][1],
            location=equipment["exchanger"][2],
            actor="PLN", executor=contractors[1],
            est_hours=16, category="CM", priority="Urgent",
        )
        set_clock(add_workdays(today, -3, workdays), 13, 0)
        db.set_sr_status(sr_no, "O", remarks="Contractor mobilized - UAT",
                         actor="PLN", progress=45)
        set_clock(add_workdays(today, -2, workdays), 15, 0)
        db.set_sr_status(sr_no, "C", remarks="Thermal insulation repair completed - awaiting requester acceptance",
                         actor="PLN")
        scenario_rows.append((
            "M_SR_THERMAL_INSULATION_AWAITING_ACCEPTANCE", sr_no,
            "Planning Service Requests", "Completed service awaiting requester acceptance",
            "Thermal Insulation from historical work pattern",
        ))

        # Production-originated WOs assigned to M: each attention reason is isolated.
        wo_stock_wr = make_wr(
            "REF_WR_FOR_STOCK_CHECK", add_workdays(today, -6, workdays), "REF", "M",
            "Inspect pump seal leakage and identify the required corrective work.",
            "pump", "Urgent", 8, expected_queue="Maintenance Work Orders",
        )
        wo_stock = issue_wo(
            wo_stock_wr, add_workdays(today, -6, workdays), "M",
            "Inspect pump seal leakage and determine corrective maintenance",
            "Urgent",
        )
        scenario_rows.append((
            "M_WO_INITIAL_STOCK_CHECK_OVERDUE", wo_stock,
            "Needs Attention", "Initial Stock Check Overdue",
            "Pending WO with no preliminary stock check",
        ))

        wo_ready_wr = make_wr(
            "OM_WR_FOR_READY_WO", add_workdays(today, -7, workdays), "OM", "M",
            "Inspect the motor feeder and verify electrical termination condition.",
            "motor", "Normal", 8, expected_queue="Maintenance Work Orders",
        )
        wo_ready = issue_wo(
            wo_ready_wr, add_workdays(today, -7, workdays), "M",
            "Inspect motor feeder and verify electrical termination condition",
        )
        set_clock(add_workdays(today, -7, workdays), 10, 0)
        db.set_stock_checked(wo_ready, True, actor="M")
        scenario_rows.append((
            "M_WO_READY_NOT_STARTED", wo_ready, "Needs Attention",
            "Ready for Execution — Not Started",
            "Stock check passed, but execution has not started",
        ))

        wo_return_wr = make_wr(
            "REF_WR_FOR_RETURNED_WO", add_workdays(today, -12, workdays), "REF", "M",
            "Correct abnormal vibration on the process transfer pump.",
            "pump", "Emergency", 8, expected_queue="Maintenance Work Orders",
        )
        wo_returned = issue_wo(
            wo_return_wr, add_workdays(today, -12, workdays), "M",
            "Correct abnormal vibration and check pump alignment",
            "Emergency",
        )
        start_wo(wo_returned, add_workdays(today, -12, workdays), "M", tech_hours=6)
        complete_wo(wo_returned, add_workdays(today, -8, workdays), "M", tech_hours=5)
        set_clock(recent_day, 10, 0)
        db.accept_job(
            wo_returned, actor="REF", accept=False,
            note="Vibration remains above the expected operating condition - UAT",
        )
        scenario_rows.append((
            "M_WO_RETURNED_BY_REQUESTER", wo_returned, "Needs Attention",
            "Returned by Requester — Action Required",
            "Completed work returned by its requesting department",
        ))

        wo_accept_wr = make_wr(
            "OM_WR_FOR_AWAITING_ACCEPTANCE", add_workdays(today, -10, workdays), "OM", "M",
            "Inspect and repair the transfer pump coupling guard.",
            "pump", "Normal", 8, expected_queue="Maintenance Work Orders",
        )
        wo_awaiting = issue_wo(
            wo_accept_wr, add_workdays(today, -10, workdays), "M",
            "Inspect and repair transfer pump coupling guard",
        )
        start_wo(wo_awaiting, add_workdays(today, -10, workdays), "M", tech_hours=5)
        complete_wo(wo_awaiting, add_workdays(today, -4, workdays), "M", tech_hours=5)
        scenario_rows.append((
            "M_WO_AWAITING_REQUESTER_ACCEPTANCE", wo_awaiting, "Needs Attention",
            "Awaiting Requester Acceptance — Overdue",
            "Completed WO not yet accepted after the configured acceptance period",
        ))

        wo_active_wr = make_wr(
            "REF_WR_FOR_ACTIVE_WO", add_workdays(today, -2, workdays), "REF", "M",
            "Check exchanger condition and clean the accessible strainer.",
            "exchanger", "Normal", 8, expected_queue="Maintenance Work Orders",
        )
        wo_active = issue_wo(
            wo_active_wr, add_workdays(today, -2, workdays), "M",
            "Check exchanger condition and clean the accessible strainer",
        )
        start_wo(wo_active, add_workdays(today, -2, workdays), "M", tech_hours=6)
        scenario_rows.append((
            "M_WO_ACTIVE", wo_active, "Open Work Orders",
            "In Progress; should not appear in Needs Attention",
            "Normal ongoing execution",
        ))

        wo_suspended_wr = make_wr(
            "REF_WR_FOR_SUSPENDED_WO", add_workdays(today, -22, workdays), "REF", "M",
            "Repair a leak on the storage tank level instrument connection.",
            "tank", "Shutdown", 8, expected_queue="Maintenance Work Orders",
        )
        wo_suspended = issue_wo(
            wo_suspended_wr, add_workdays(today, -22, workdays), "M",
            "Repair leak at storage tank level instrument connection",
            "Shutdown",
        )
        start_wo(wo_suspended, add_workdays(today, -22, workdays), "M", tech_hours=5)
        set_clock(add_workdays(today, -18, workdays), 11, 0)
        db.set_job_status(
            wo_suspended, "P", progress=30,
            remarks="Suspended pending operational isolation and access permit - UAT",
            on_date=add_workdays(today, -18, workdays), actor="M",
        )
        scenario_rows.append((
            "M_WO_LONG_SUSPENDED", wo_suspended, "Open Work Orders",
            "Pending with a documented suspension reason; backlog-age example",
            "Long suspension kept separate from the SLA attention triggers",
        ))

        wo_closed_wr = make_wr(
            "OM_WR_FOR_ACCEPTED_WO", add_workdays(today, -15, workdays), "OM", "M",
            "Inspect and replace a damaged local pressure gauge.",
            "instrument", "Normal", 8, expected_queue="Maintenance Work Orders",
        )
        wo_accepted = issue_wo(
            wo_closed_wr, add_workdays(today, -15, workdays), "M",
            "Inspect and replace damaged local pressure gauge",
        )
        start_wo(wo_accepted, add_workdays(today, -15, workdays), "M", tech_hours=5)
        complete_wo(wo_accepted, add_workdays(today, -13, workdays), "M", tech_hours=5)
        set_clock(recent_day, 10, 0)
        db.accept_job(wo_accepted, actor="OM", accept=True,
                      note="Work accepted by requester - UAT")
        scenario_rows.append((
            "M_WO_ACCEPTED", wo_accepted, "Completed history",
            "Accepted work; should not appear in Needs Attention",
            "Closed execution example",
        ))

        # Inspection requests: one awaiting inspection and one fully sent to the requester.
        wr_tir_pending = make_wr(
            "OM_WR_FOR_PENDING_INSPECTION", add_workdays(today, -3, workdays), "OM", "M",
            "Inspect the storage tank shell condition and identify any maintenance observations.",
            "tank", "Normal", 8, expected_queue="Work Requests Follow-up",
        )
        set_clock(add_workdays(today, -3, workdays), 11, 0)
        tir_pending = db.create_tir(
            add_workdays(today, -3, workdays), wr_tir_pending, "VISUAL",
            tag_no=equipment["tank"][0], equipment_name=equipment["tank"][1],
            location=equipment["tank"][2], actor="PLN",
            types=["VISUAL"], reason="PERIODIC", priority="Normal",
        )
        scenario_rows.append((
            "INSP_REQUEST_AWAITING_INSPECTION", tir_pending,
            "Inspection", "Awaiting Inspection", "Open inspection request",
        ))

        wr_tir_sent = make_wr(
            "OM_WR_FOR_SENT_INSPECTION", add_workdays(today, -11, workdays), "OM", "M",
            "Measure the heat exchanger wall thickness and issue findings.",
            "exchanger", "Urgent", 8, expected_queue="Work Requests Follow-up",
        )
        set_clock(add_workdays(today, -11, workdays), 11, 0)
        tir_sent = db.create_tir(
            add_workdays(today, -11, workdays), wr_tir_sent, "UT",
            tag_no=equipment["exchanger"][0], equipment_name=equipment["exchanger"][1],
            location=equipment["exchanger"][2], actor="PLN",
            types=["UT"], reason="PERIODIC", priority="Urgent",
        )
        db.tir_study(tir_sent, [], actor="INSP")
        db.set_tir_status(tir_sent, "O", actor="INSP")
        db.submit_tir(
            tir_sent, "Thickness measurements completed - synthetic UAT findings",
            recommendations="Continue periodic thickness monitoring.",
            actor="INSP",
        )
        set_clock(recent_day, 10, 0)
        db.tir_send(tir_sent, actor="PLN",
                    note="Inspection report issued to requesting department - UAT",
                    has_recs=True)
        scenario_rows.append((
            "INSP_REPORT_SENT", tir_sent, "Inspection",
            "Report completed and sent to requester",
            "Completed inspection workflow",
        ))

        # A single one-day Job Card demonstrates the distinct JC workflow.
        jc_day = recent_day
        jc_eq = equipment["fire"]
        set_clock(jc_day, min(20, recent_hour), 0)
        jc_no = db.create_job(
            "JC", jc_day, "M", "Check a minor fire alarm panel indication",
            actor="REF", requesting_dept="REF",
            tag_no=jc_eq[0], equipment_name=jc_eq[1], location=jc_eq[2],
            category="CM", priority="Normal",
        )
        db.add_labor(
            jc_no, jc_day, workers=2, spv_hours=0, tech_hours=4,
            note="UAT one-day Job Card", actor="UAT-M", actor_dept="M",
        )
        db.set_job_status(
            jc_no, "C", progress=100, remarks="One-day task completed - UAT",
            on_date=jc_day, actor="M",
        )
        scenario_rows.append((
            "M_JOB_CARD_ONE_DAY", jc_no, "Completed history",
            "Completed on issue date",
            "One-day Job Card example",
        ))

        # Anchor the two "within SLA" examples close to the real execution time,
        # so they remain within the four-hour threshold even if the generator is
        # run at a different hour on another day.
        if recent_day == today:
            now_for_sla = datetime.now().replace(microsecond=0)
            recent_submit_at = (now_for_sla - timedelta(hours=1)).isoformat(sep=" ")
            recent_review_at = (now_for_sla - timedelta(minutes=30)).isoformat(sep=" ")
        else:
            recent_submit_at = datetime.combine(recent_day, time(21, 0)).isoformat(sep=" ")
            recent_review_at = datetime.combine(recent_day, time(22, 0)).isoformat(sep=" ")
        scenario_keys = [row[0] for row in scenario_rows]
        duplicate_keys = sorted({key for key in scenario_keys if scenario_keys.count(key) > 1})
        if duplicate_keys:
            raise RuntimeError(f"Duplicate UAT scenario keys: {duplicate_keys}")

        with db.tx() as conn:
            conn.execute(
                "UPDATE work_requests SET submitted_at=? WHERE doc_no=?",
                (recent_submit_at, wr_m_new_recent),
            )
            conn.execute(
                "UPDATE work_requests SET submitted_at=?, reviewed_at=? WHERE doc_no=?",
                (recent_submit_at, recent_review_at, wr_m_study_recent),
            )
            conn.executemany(
                "INSERT INTO uat_scenarios(scenario_key,document_no,expected_queue,expected_reason,scenario_note) "
                "VALUES(?,?,?,?,?)",
                scenario_rows,
            )

        # Restore the real clock before reporting and closing the generator.
        db.NOW_FN = original_now_fn
        with sqlite3.connect(output) as con:
            con.row_factory = sqlite3.Row
            integrity = con.execute("PRAGMA integrity_check").fetchone()[0]
            foreign_key_errors = con.execute("PRAGMA foreign_key_check").fetchall()
            counts = {}
            for table in (
                "work_requests", "jobs", "service_requests", "inspection_reports",
                "equipment", "labor_log", "manpower_daily", "department_work_calendar",
                "daily_workday_types", "department_users", "uat_scenarios",
            ):
                counts[table] = con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            scenario_report = [
                dict(row) for row in con.execute(
                    "SELECT scenario_key,document_no,expected_queue,expected_reason,scenario_note "
                    "FROM uat_scenarios ORDER BY scenario_key"
                ).fetchall()
            ]

        if integrity != "ok" or foreign_key_errors:
            raise RuntimeError(
                f"UAT database validation failed: integrity={integrity}, "
                f"foreign_key_violations={len(foreign_key_errors)}"
            )

        report = {
            "database": str(output),
            "database_type": "Independent synthetic UAT database",
            "date_created": today.isoformat(),
            "weekly_calendar": {
                "python_weekdays_working": sorted(workdays),
                "shared_non_working_override": True,
            },
            "defaults": {
                "work_request_sla_hours": 4,
                "acceptance_target_days": 3,
                "technician_hours_per_day": 5,
            },
            "generated_counts": counts,
            "validation": {
                "integrity_check": integrity,
                "foreign_key_violations": len(foreign_key_errors),
            },
            "department_login_users": [u[0] for u in users],
            "scenario_matrix": scenario_report,
        }
        summary_path = output.with_suffix(".summary.json")
        summary_path.write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(json.dumps(report, indent=2, ensure_ascii=False))
        print("\nUAT administrator: uat.admin")
        print("UAT administrator password: UAT-Admin-Only-2026!")
        print("Department user password (all listed UAT departments): UAT-User-Only-2026!")
        print(f"Summary: {summary_path}")

    finally:
        db.NOW_FN = original_now_fn


if __name__ == "__main__":
    main()
