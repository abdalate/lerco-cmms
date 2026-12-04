# -*- coding: utf-8 -*-
"""Create a deterministic, synthetic LERCO CMMS performance-test dataset.

Run with CMMS_DB_PATH pointing to a NEW database file:
    set CMMS_DB_PATH=cmms_performance_test.db
    python seed_demo_data.py

The script never deletes existing records. It refuses to seed a database that
already contains business data. All people, equipment, contractors and records
created here are fictional.
"""
import os
import random
import sqlite3
from datetime import date, timedelta

import database as db

RNG = random.Random(20261204)
TODAY = date.today()
START = date(2025, 1, 1)

PROD = ["REF", "OM"]
MAINT = ["M", "E", "I"]
DEPTS = ["REF", "OM", "M", "E", "I", "PLN", "INSP"]
LOCATIONS = [
    "Process Area A", "Process Area B", "Tank Farm North", "Tank Farm South",
    "Utilities", "Offsites", "Loading Terminal", "Workshop Area",
]
EQUIPMENT = [
    ("PUMP", "Centrifugal Pump"), ("MOTOR", "Electric Motor"),
    ("COMPRESSOR", "Gas Compressor"), ("VALVE", "Isolation Valve"),
    ("CONTROL_VALVE", "Control Valve"), ("HEX", "Heat Exchanger"),
    ("TANK", "Storage Tank"), ("SAFETY_VALVE", "Pressure Safety Valve"),
    ("INSTR", "Pressure Transmitter"), ("PUMP", "Transfer Pump"),
]
CONTRACTORS = [
    "Al Waha Industrial Services", "North Coast Mechanical Works",
    "Libya Technical Inspection", "Desert Electrical Services",
    "Coastal Scaffolding Company", "United Thermal Insulation",
]
DESCRIPTIONS = [
    "Inspect equipment condition and verify operating parameters",
    "Correct abnormal vibration and check coupling alignment",
    "Replace worn gasket and verify flange tightness",
    "Inspect electrical connections and test motor operation",
    "Check instrument calibration and verify signal response",
    "Clean strainer and inspect associated piping",
    "Repair minor leakage and perform operational checks",
    "Complete scheduled preventive maintenance activities",
]
PRIORITIES = ["Normal", "Normal", "Normal", "Urgent", "Shut down", "Emergency"]
STATUSES = ["P", "O", "C"]


def random_day():
    span = max(1, (TODAY - START).days + 1)
    return START + timedelta(days=RNG.randrange(span))


def doc_date(d):
    return d.isoformat()


def ensure_empty(conn):
    tables = [
        "work_requests", "jobs", "service_requests", "inspection_reports",
        "equipment", "work_groups", "labor_log", "sr_labor_log",
        "manpower_daily", "plan_items", "pm_schedule",
    ]
    counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables}
    nonempty = {t: n for t, n in counts.items() if n}
    if nonempty:
        raise SystemExit(
            "Database already contains records; nothing was changed. "
            f"Choose a new CMMS_DB_PATH. Existing counts: {nonempty}"
        )


def main():
    db.init_db()
    conn = db.get_conn()
    try:
        ensure_empty(conn)
        conn.execute("BEGIN IMMEDIATE")

        # Master data and equipment register
        equipment_ids = []
        for i in range(1, 161):
            eq_class, eq_name = RNG.choice(EQUIPMENT)
            location = RNG.choice(LOCATIONS)
            tag = f"{RNG.choice(['P','M','V','E','C','T','XV','PT'])}-{i:04d}"
            name = f"{eq_name} {i:03d}"
            maint_dept = RNG.choice(MAINT)
            cur = conn.execute(
                """INSERT INTO equipment
                (tag_no,name,location,cost_center,description,eq_class,maint_dept,
                 run_hours,overhaul_interval,last_overhaul_hours,last_overhaul_date,
                 vibration,condition,readings_date,op_dept)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (tag, name, location, f"CC-{RNG.randint(100,499)}",
                 f"Synthetic test equipment record {i}", eq_class, maint_dept,
                 RNG.randint(1000, 42000), RNG.choice([4000, 6000, 8000]),
                 RNG.randint(500, 20000), random_day().isoformat(),
                 round(RNG.uniform(1.0, 8.5), 2), RNG.choice(["GOOD","FAIR","POOR"]),
                 TODAY.isoformat(), RNG.choice(PROD)),
            )
            equipment_ids.append((cur.lastrowid, tag, name, location, maint_dept))
            for category, value in (("TAG", tag), ("EQUIPMENT_NAME", name), ("LOCATION", location)):
                conn.execute(
                    "INSERT OR IGNORE INTO master_data(category,value,created_by,created_dept) VALUES(?,?,?,?)",
                    (category, value, "DEMO_DATA", "SYSTEM"),
                )

        for contractor in CONTRACTORS:
            conn.execute("INSERT OR IGNORE INTO executors(name) VALUES(?)", (contractor,))
            conn.execute(
                "INSERT OR IGNORE INTO master_data(category,value,created_by,created_dept) VALUES('EXECUTOR',?,'DEMO_DATA','SYSTEM')",
                (contractor,),
            )

        # Combined work groups
        group_ids = []
        for i in range(1, 121):
            d = random_day()
            eq = RNG.choice(equipment_ids)
            group_no = f"WG-{d.year % 100:02d}-{i:04d}"
            status = RNG.choice(STATUSES)
            conn.execute(
                """INSERT INTO work_groups
                (group_no,title,doc_date,requesting_dept,tag_no,equipment_name,location,
                 status,start_date,end_date,remarks)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (group_no, f"Multi-discipline maintenance activity {i}", doc_date(d),
                 RNG.choice(PROD), eq[1], eq[2], eq[3], status,
                 doc_date(d) if status != "P" else None,
                 doc_date(d + timedelta(days=RNG.randint(0, 8))) if status == "C" else None,
                 "Synthetic work group for application testing"),
            )
            group_ids.append(group_no)

        # 500 work requests
        wr_numbers = []
        wr_link_map = {}
        for i in range(1, 501):
            d = random_day()
            eq = RNG.choice(equipment_ids)
            req = RNG.choice(PROD)
            status = RNG.choices(["NEW", "STUDY", "CONVERTED", "SERVICE", "REJECTED"],
                                 weights=[18, 14, 48, 12, 8])[0]
            exec_dept = RNG.choice(MAINT)
            wr_no = f"WR-{req}-{d.year % 100:02d}-{i:05d}"
            wr_numbers.append(wr_no)
            wr_link_map[wr_no] = status
            conn.execute(
                """INSERT INTO work_requests
                (doc_no,doc_date,requesting_dept,requesting_entity,exec_dept,tag_no,
                 equipment_name,location,description,priority,contact,status,linked_wo,
                 linked_sr,submitted_at,reviewed_at,reject_reason,group_no,cost_center,created_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (wr_no, doc_date(d), req, None, exec_dept, eq[1], eq[2], eq[3],
                 RNG.choice(DESCRIPTIONS), RNG.choice(PRIORITIES), f"21891{RNG.randint(10000,99999)}",
                 status, None, None, f"{d.isoformat()} 08:00",
                 f"{d.isoformat()} 10:00" if status != "NEW" else None,
                 "Insufficient technical justification" if status == "REJECTED" else None,
                 RNG.choice(group_ids), f"CC-{RNG.randint(100,499)}",
                 f"{d.isoformat()} 08:00:00"),
            )

        # 1,000 work orders and 300 one-day job cards
        wo_numbers = []
        job_numbers = []
        for i in range(1, 1301):
            is_wo = i <= 1000
            d = random_day()
            eq = RNG.choice(equipment_ids)
            dept = RNG.choice(MAINT)
            status = RNG.choices(STATUSES, weights=[22, 28, 50])[0]
            doc_type = "WO" if is_wo else "JC"
            doc_no = f"{doc_type}-{dept}-{d.year % 100:02d}-{i:05d}"
            wr_no = wr_numbers[(i - 1) % len(wr_numbers)] if is_wo and i <= 500 else None
            start = d + timedelta(days=RNG.randint(0, 2)) if status != "P" else None
            end = start + timedelta(days=RNG.randint(0, 12)) if status == "C" and start else None
            progress = 100 if status == "C" else (RNG.randint(5, 95) if status == "O" else 0)
            group_no = RNG.choice(group_ids)
            conn.execute(
                """INSERT INTO jobs
                (doc_no,doc_type,doc_date,wr_no,requesting_dept,exec_dept,cost_center,
                 tag_no,equipment_name,location,description,category,priority,est_hours,
                 contact,planning_note,need_crane,need_forklift,need_scaffold,need_transport,
                 stock_checked,status,start_date,end_date,completed_at,progress,remarks,
                 group_no,cat_set,close_reason,close_note,created_at,updated_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (doc_no, doc_type, doc_date(d), wr_no, RNG.choice(PROD), dept,
                 f"CC-{RNG.randint(100,499)}", eq[1], eq[2], eq[3],
                 RNG.choice(DESCRIPTIONS), RNG.choice(["CM","CM","PM","PD"]),
                 RNG.choice(PRIORITIES), round(RNG.uniform(2, 40), 1),
                 f"21891{RNG.randint(10000,99999)}", "Synthetic planning note",
                 RNG.randint(0,1), RNG.randint(0,1), RNG.randint(0,1), RNG.randint(0,1),
                 RNG.randint(0,1), status, doc_date(start) if start else None,
                 doc_date(end) if end else None, f"{end.isoformat()} 15:00" if end else None,
                 progress, "Synthetic test record", group_no, 1,
                 "PARTS" if doc_type == "JC" and status == "C" and RNG.random() < .08 else None,
                 None, f"{d.isoformat()} 08:00:00", f"{d.isoformat()} 15:00:00"),
            )
            job_numbers.append(doc_no)
            if is_wo:
                wo_numbers.append(doc_no)
                if wr_no:
                    conn.execute("UPDATE work_requests SET linked_wo=? WHERE doc_no=?", (doc_no, wr_no))

        # 2,000 daily labor records; job cards stay on one calendar day
        for i in range(2000):
            job_no = RNG.choice(job_numbers)
            job = conn.execute("SELECT doc_type,doc_date FROM jobs WHERE doc_no=?", (job_no,)).fetchone()
            work_day = date.fromisoformat(job["doc_date"]) if job["doc_type"] == "JC" else random_day()
            workers = RNG.randint(1, 12)
            conn.execute(
                """INSERT INTO labor_log
                (job_no,work_date,workers,spv_hours,tech_hours,ot_hours,cont_hours,note)
                VALUES(?,?,?,?,?,?,?,?)""",
                (job_no, work_day.isoformat(), workers, round(RNG.uniform(0, 5), 1),
                 round(workers * RNG.uniform(2, 5), 1), round(RNG.uniform(0, 3), 1),
                 round(RNG.uniform(0, 20), 1), "Synthetic daily labor entry"),
            )

        # 200 service requests, linked to jobs and WRs
        sr_numbers = []
        service_types = list(db.SERVICE_TYPES)
        for i in range(1, 201):
            d = random_day()
            eq = RNG.choice(equipment_ids)
            status = RNG.choice(STATUSES)
            sr_no = f"SR-PLN-{d.year % 100:02d}-{i:05d}"
            sr_numbers.append(sr_no)
            conn.execute(
                """INSERT INTO service_requests
                (doc_no,doc_date,requesting_dept,job_no,tag_no,equipment_name,location,
                 service_type,description,from_date,to_date,est_hours,category,contact,
                 planning_note,status,progress,accepted_date,accepted_by,remarks,wr_no,
                 executor,created_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (sr_no, doc_date(d), RNG.choice(PROD), RNG.choice(wo_numbers),
                 eq[1], eq[2], eq[3], RNG.choice(service_types),
                 "External service required: " + RNG.choice(DESCRIPTIONS),
                 doc_date(d + timedelta(days=1)), doc_date(d + timedelta(days=4)),
                 round(RNG.uniform(4, 80), 1), RNG.choice(["CM","PM","PD"]),
                 f"21891{RNG.randint(10000,99999)}", "Synthetic service planning note",
                 status, 100 if status == "C" else RNG.randint(0, 90),
                 doc_date(d + timedelta(days=5)) if status == "C" else None,
                 "Demo Requester" if status == "C" else None,
                 "Synthetic service request", RNG.choice(wr_numbers),
                 RNG.choice(CONTRACTORS), f"{d.isoformat()} 09:00:00"),
            )
            for _ in range(RNG.randint(1, 3)):
                conn.execute(
                    "INSERT INTO sr_labor_log(sr_no,work_date,workers,hours,note) VALUES(?,?,?,?,?)",
                    (sr_no, doc_date(d + timedelta(days=RNG.randint(0, 5))),
                     RNG.randint(1, 6), round(RNG.uniform(2, 30), 1), "Synthetic service labor"),
                )
            conn.execute(
                "INSERT INTO sr_materials(sr_no,stock_no,description,unit,qty,returned) VALUES(?,?,?,?,?,?)",
                (sr_no, f"MAT-{RNG.randint(1000,9999)}", "Synthetic consumable", "EA",
                 RNG.randint(1, 10), 0),
            )

        # 100 inspection reports
        scopes = list(db.TIR_SCOPE)
        for i in range(1, 101):
            d = random_day()
            eq = RNG.choice(equipment_ids)
            status = RNG.choice(STATUSES)
            tir_no = f"TIR-PLN-{d.year % 100:02d}-{i:04d}"
            conn.execute(
                """INSERT INTO inspection_reports
                (doc_no,doc_date,wr_no,job_no,tag_no,equipment_name,location,scope,
                 requesting_note,wps_spec,coating_system,findings,recommendations,status,
                 reason,insp_types,priority,due_date,equip_state,submitted_at,created_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (tir_no, doc_date(d), RNG.choice(wr_numbers), RNG.choice(wo_numbers),
                 eq[1], eq[2], eq[3], RNG.choice(scopes), "Synthetic inspection request",
                 "ASME / API applicable code", "Industrial coating system",
                 "Synthetic inspection findings" if status == "C" else None,
                 "Continue periodic monitoring" if status == "C" else None,
                 status, RNG.choice(list(db.TIR_REASONS)), "VISUAL,UT,NDT",
                 RNG.choice(PRIORITIES), doc_date(d + timedelta(days=14)),
                 RNG.choice(["IN_SERVICE","SHUTDOWN"]),
                 f"{d.isoformat()} 14:00:00" if status == "C" else None,
                 f"{d.isoformat()} 08:00:00"),
            )

        # Annual plan records (2025 and 2026)
        for year in (2025, 2026):
            for prod_dept in PROD:
                conn.execute(
                    "INSERT OR IGNORE INTO plan_headers(year,prod_dept,approved_on,minutes_no,imported_at,imported_by) VALUES(?,?,?,?,?,?)",
                    (year, prod_dept, f"{year}-01-15", f"MIN-{year}-{prod_dept}",
                     TODAY.isoformat(), "DEMO_DATA"),
                )
        for i, eq in enumerate(equipment_ids[:120], 1):
            year = 2025 if i % 2 else 2026
            prod_dept = RNG.choice(PROD)
            dept = RNG.choice(MAINT)
            month = (i % 12) + 1
            plan_type = "PM" if i % 3 else "OVERHAUL"
            item_key = f"{year}-{prod_dept}-{dept}-{eq[0]}-{month:02d}"
            plan_code = f"AP-{year}-{prod_dept}-{dept}-{i:04d}"
            conn.execute(
                """INSERT OR IGNORE INTO plan_items
                (year,prod_dept,dept,plan_type,equipment_id,month,notes,decision,
                 eq_type,item_key,plan_code)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (year, prod_dept, dept, plan_type, eq[0], month,
                 "Synthetic annual maintenance plan item", RNG.choice(["PENDING","APPROVED","REJECTED"]),
                 "Equipment", item_key, plan_code),
            )
            conn.execute(
                """INSERT OR IGNORE INTO pm_schedule
                (year,dept,plan_type,eq_class,equipment_id,month,score,reason,note)
                VALUES(?,?,?,?,?,?,?,?,?)""",
                (year, dept, plan_type, "PUMP", eq[0], month,
                 round(RNG.uniform(0.2, 1.0), 3), "Synthetic condition-based priority",
                 "Synthetic preventive maintenance schedule"),
            )

        # Daily manpower for all maintenance departments throughout 2026
        day = date(2026, 1, 1)
        end = min(TODAY, date(2026, 12, 31))
        while day <= end:
            for dept in MAINT:
                approved = {"M": 42, "E": 28, "I": 22}[dept]
                supervisors = RNG.randint(2, 5)
                technicians = max(0, approved - RNG.randint(0, 5))
                conn.execute(
                    """INSERT OR REPLACE INTO manpower_daily
                    (report_date,dept,approved,supervisors,technicians,leave_n,absent,
                     sick,in_train,ex_train,shift_rest,other,contract)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (day.isoformat(), dept, approved, supervisors, technicians,
                     RNG.randint(0, 3), RNG.randint(0, 2), RNG.randint(0, 1),
                     RNG.randint(0, 1), 0, RNG.randint(0, 3), 0, RNG.randint(0, 12)),
                )
            day += timedelta(days=1)

        conn.execute("COMMIT")
        conn.execute("PRAGMA optimize")
        print("Synthetic LERCO CMMS dataset created successfully.")
        print(f"Database: {db.DB_PATH}")
        for table in ("equipment", "work_requests", "jobs", "service_requests",
                      "inspection_reports", "labor_log", "sr_labor_log",
                      "manpower_daily", "plan_items", "pm_schedule"):
            count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            print(f"{table}: {count:,}")
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    main()
