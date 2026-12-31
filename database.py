# -*- coding: utf-8 -*-
"""
LERCO CMMS - طبقة قاعدة البيانات (SQLite + WAL)
قسم التخطيط والبرمجة
"""
import json
import math
import os
import re
import sqlite3
import sys
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime, timedelta

# Authenticated department identity for timeline event attribution.
# ContextVar keeps concurrent Streamlit user sessions isolated.
_EVENT_ACTOR_IDENTITY = ContextVar("lerco_event_actor_identity", default=None)


def set_event_actor_identity(display_name=None, dept=None, username=None):
    """Set the authenticated account identity used when writing timeline events."""
    name = " ".join((display_name or "").split())
    code = (dept or "").strip()
    account = (username or "").strip().lower()
    _EVENT_ACTOR_IDENTITY.set((name, account, code) if name and code else None)


DB_PATH = os.environ.get(
    "CMMS_DB_PATH",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "cmms.db"),
)

# ----------------------------------------------------------------------------
# الثوابت المعتمدة
# ----------------------------------------------------------------------------
# (الرمز, الاسم المعروض EN, الاسم AR, النوع)
DEPARTMENTS = [
    ("REF", "Refinery", "التكرير", "PRODUCTION"),
    ("OM", "Oil Movement", "حركة الزيت", "PRODUCTION"),
    ("M", "Mechanical", "الصيانة الميكانيكية", "MAINTENANCE"),
    ("E", "Electrical", "الصيانة الكهربائية", "MAINTENANCE"),
    ("I", "Instrumentation", "الآلات الدقيقة", "MAINTENANCE"),
    ("PLN", "Planning", "التخطيط والبرمجة", "SUPPORT"),
    ("INSP", "Inspection", "التفتيش الفني", "SUPPORT"),
]

# الرمز الذي يظهر داخل رقم المستند. لتغييره إلى MECH/ELEC/INST عدّل هنا فقط.
NUM_CODE = {"REF": "REF", "OM": "OM", "M": "M", "E": "E", "I": "I",
            "PLN": "PLN", "INSP": "INSP"}

STATUS = {"P": "Pending", "O": "In Progress", "C": "Completed"}
EXECUTION_READINESS_CATEGORIES = (
    "Materials / Spare Parts", "Tools / Equipment", "Manpower",
    "Permits / Safety", "Operating Conditions / Isolation",
    "External Support", "Other",
)
# سبب إغلاق بطاقة العمل السريع قبل إنجازها (يغلقها قسم الصيانة، أو النظام آخر اليوم)
JC_CLOSE_REASONS = {"PARTS": "Spare parts needed", "WELD": "Welding / hot work needed",
                    "EQUIP": "Crane / special equipment needed", "SCAFFOLD": "Scaffolding needed",
                    "EXTERNAL": "Contractor / external service needed",
                    "OTHER": "Other (needs Planning)",
                    "AUTO": "Closed automatically — not completed by end of day"}
# إعدادات التقارير الشهرية: المفتاح → (القيمة الافتراضية, الوصف)
SETTINGS_DEFAULT = {
    "backlog_age_days": ("14", "Open Work Order age considered overdue (days)"),
    "suspension_alert_days": ("14", "Long Work Order suspension threshold (days)"),
    "response_target_h": ("24", "Planning response target to a Work Request (hours)"),
    "shift_hours": ("5", "Productive hours per worker per day (utilization)"),
    "supervisor_admin_min_hours": ("2", "Minimum daily administrative hours per supervisor"),
    "util_target": ("80", "Manpower utilization target (%)"),
    "planned_target": ("40", "Planned work (PM+PD) target (% of hours)"),
    "accept_target_days": ("3", "Requester acceptance target after completion (days)"),
    "study_target_days": ("2", "Inspection study target after issue (days)"),
    "insp_target_days": ("10", "Inspection report target after issue (days)"),
    "dispatch_target_days": ("2", "Planning dispatch target after report submission (days)"),
}

# Plant-wide labor controls belong to the system administrator, not Planning.
ADMIN_ONLY_SETTING_KEYS = frozenset({
    "shift_hours", "supervisor_admin_min_hours", "util_target", "suspension_alert_days",
})

# Priority-based Work Request SLA defaults. Values are administrator-controlled.
ATTENTION_SLA_DEFAULTS = {
    "Emergency": {"response_hours": 4, "processing_hours": 4},
    "Urgent": {"response_hours": 4, "processing_hours": 4},
    "Shutdown": {"response_hours": 4, "processing_hours": 4},
    "Normal": {"response_hours": 4, "processing_hours": 4},
}
CATEGORY = {"CM": "Corrective (CM)", "PM": "Preventive (PM)", "PD": "Predictive (PD)"}
PRIORITY = {"Normal": "Normal", "Urgent": "Urgent",
            "Shut down": "Shutdown", "Emergency": "Emergency"}
SERVICE_TYPES = {"CRANE": "Crane", "FORKLIFT": "Forklift",
                 "SCAFFOLD": "Scaffolding", "TRANSPORT": "Transport",
                 "PAINT": "Painting", "WELD": "Welding",
                 "INSUL": "Thermal Insulation", "OTHER": "Other"}
WR_STATUS = {"NEW": "New", "STUDY": "Under Review", "CONVERTED": "Converted to Work Order",
             "SERVICE": "Converted to Service Request", "RETURNED": "Returned for Correction",
             "CANCELLED": "Cancelled", "REJECTED": "Rejected",
             "CLOSED": "Closed"}
TIR_SCOPE = {"VISUAL": "Visual Inspection", "THICKNESS": "Thickness Measurement",
             "NDT": "Non-Destructive Testing (NDT)", "HYDRO": "Hydrostatic Pressure Test",
             "GENERAL": "General Inspection", "OTHER": "Other"}
TIR_STATUS = {"P": "Awaiting Inspection", "O": "Inspection in Progress", "C": "All Reports Submitted"}
# نموذج طلب/تقرير تفتيش عام: أنواع الفحص تُحدد أقسام التقرير الظاهرة
INSP_TYPES = {"VISUAL": "General visual inspection", "UT": "Thickness measurement (UT)",
              "NDT": "Non-destructive testing (NDT)", "CUI": "CUI inspection",
              "WELD": "Welding method / weld inspection", "COATING": "Coating specification / inspection",
              "HYDRO": "Hydrostatic test", "PSV": "Safety valve test",
              "SHUTDOWN": "Shutdown / final inspection",
              "OTHER": "Other / general inspection"}
TIR_SCOPE.update(INSP_TYPES)
TIR_REASONS = {"PERIODIC": "Periodic inspection", "AFTER_REPAIR": "After repair",
               "SHUTDOWN": "During shutdown", "FFP": "Fitness for purpose",
               "PLAN": "Annual plan item", "OTHER": "Other"}
EQUIP_STATES = {"IN_SERVICE": "In service", "SHUTDOWN": "Shut down / isolated"}
# متطلبات يحددها التفتيش بعد دراسة الطلب ويصدر التخطيط مستنداتها (SR أو WO)
REQ_KINDS = {"SCAFFOLD": "Scaffolding", "OPEN": "Open tank / vessel / manway",
             "CLEAN": "Surface cleaning", "INSUL": "Remove thermal insulation",
             "ISOLATE": "Operational isolation (blinds / draining)", "OTHER": "Other"}
TIR_STAGES = {"STUDY": "Awaiting Inspection study", "ISSUE": "Awaiting Planning documents",
              "ACCEPT": "Awaiting Inspection Acceptance",
              "PREP": "Preparations in progress", "READY": "Ready for inspection",
              "INSP": "Inspection in progress", "SEND": "Awaiting dispatch to requester",
              "SENT": "Sent to requester"}

MONTHS_EN = ["January", "February", "March", "April", "May", "June",
             "July", "August", "September", "October", "November", "December"]
# Legacy month names retained for importing older Arabic Excel templates.
MONTHS_AR = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
             "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]
# تسميات عربية للأنواع القديمة فقط؛ نوع المعدة الآن نص حر (يكتبه الفني عند تنزيل القالب)
EQ_CLASSES = {"PUMP": "Pumps", "SAFETY_VALVE": "Safety Valves", "CONTROL_VALVE": "Control Valves",
              "MOTOR": "Electric Motors", "COMPRESSOR": "Compressors", "VALVE": "Valves",
              "HEX": "Heat Exchangers", "TANK": "Tanks", "INSTR": "Instrumentation",
              "OTHER": "Other"}
CONDITION = {"GOOD": "Good", "FAIR": "Fair", "POOR": "Poor"}
PLAN_TYPES = {"OVERHAUL": "Overhaul", "PM": "Preventive Maintenance (PM)", "INSPECTION": "Inspection"}
# معيار اختيار المعدات للخطة: ساعات التشغيل منذ آخر عمرة + الاهتزاز + حالة التفتيش
PM_WEIGHTS = {"hours": 0.5, "vib": 0.3, "cond": 0.2}
VIB_ALARM = 7.1   # mm/s: حد الإنذار الافتراضي للاهتزاز (يُعدَّل هنا)
PM_SYMBOL = {"PLANNED": "🟦", "REQ": "📨", "RETURNED": "↩️", "WO": "📋",
             "O": "🔧", "C": "✅", "REJ": "⛔"}
PM_STATUS_AR = {"PLANNED": "Planned", "REQ": "Work Request Sent",
                "RETURNED": "Returned for Correction", "WO": "Work Order Issued",
                "O": "In Progress", "C": "Completed", "REJ": "Legacy Rejected Request"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS departments(
    code TEXT PRIMARY KEY, name_en TEXT NOT NULL,
    name_ar TEXT NOT NULL, kind TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS sequences(
    doc_type TEXT NOT NULL, dept TEXT NOT NULL, yy INTEGER NOT NULL,
    last_no INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (doc_type, dept, yy));

-- المعدة إما برقم (Tag) أو باسمها الهندسي/الصناعي مع موقعها
CREATE TABLE IF NOT EXISTS equipment(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tag_no TEXT UNIQUE, name TEXT DEFAULT '', location TEXT DEFAULT '',
    cost_center TEXT DEFAULT '', description TEXT DEFAULT '',
    eq_class TEXT, maint_dept TEXT, run_hours REAL, overhaul_interval REAL,
    last_overhaul_hours REAL, last_overhaul_date TEXT, vibration REAL,
    condition TEXT, readings_date TEXT, op_dept TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS ux_equipment_name_loc
    ON equipment(name, location) WHERE tag_no IS NULL;

CREATE TABLE IF NOT EXISTS work_requests(
    doc_no TEXT PRIMARY KEY, doc_date TEXT NOT NULL,
    requesting_dept TEXT NOT NULL, requesting_entity TEXT, exec_dept TEXT NOT NULL,
    tag_no TEXT, equipment_name TEXT, location TEXT,
    description TEXT NOT NULL, priority TEXT DEFAULT 'Normal',
    contact TEXT, status TEXT NOT NULL DEFAULT 'NEW', linked_wo TEXT, linked_sr TEXT,
    parent_job TEXT, need TEXT, plan_ref TEXT, plan_code TEXT,
    legacy_no TEXT, paper_request_date TEXT, submitted_at TEXT, reviewed_at TEXT, reject_reason TEXT,
    accepted_date TEXT, accepted_by TEXT,
    group_no TEXT, src_tir TEXT, src_jc TEXT,
    cost_center TEXT, materials TEXT, special_equip TEXT, notes TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP);

-- بطاقات العمل السريع وأوامر العمل في جدول واحد (التقرير اليومي يعرضهما معاً)
CREATE TABLE IF NOT EXISTS jobs(
    doc_no TEXT PRIMARY KEY,
    doc_type TEXT NOT NULL CHECK (doc_type IN ('JC','WO')),
    doc_date TEXT NOT NULL, wr_no TEXT,
    requesting_dept TEXT, exec_dept TEXT NOT NULL,
    cost_center TEXT, tag_no TEXT, equipment_name TEXT, location TEXT,
    description TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'CM' CHECK (category IN ('CM','PM','PD')),
    priority TEXT DEFAULT 'Normal', est_hours REAL, contact TEXT,
    planning_note TEXT,
    need_crane INTEGER DEFAULT 0, need_forklift INTEGER DEFAULT 0,
    need_scaffold INTEGER DEFAULT 0, need_transport INTEGER DEFAULT 0,
    stock_checked INTEGER DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'P' CHECK (status IN ('P','O','C')),
    start_date TEXT, end_date TEXT, completed_at TEXT, progress INTEGER DEFAULT 0,
    remarks TEXT, notes TEXT, legacy_no TEXT, accepted_date TEXT, accepted_by TEXT,
    auto_closed_at TEXT,
    group_no TEXT, cat_set INTEGER DEFAULT 1, plan_code TEXT,
    close_reason TEXT, close_note TEXT,   -- إغلاق بطاقة سريعة لحاجتها للتخطيط أو تلقائياً
    created_at TEXT DEFAULT CURRENT_TIMESTAMP, updated_at TEXT);
CREATE INDEX IF NOT EXISTS ix_jobs_dept_status ON jobs(exec_dept, status);
CREATE INDEX IF NOT EXISTS ix_jobs_group ON jobs(group_no);

-- العمل الرئيسي: يجمع طلبات وأوامر تخص نفس العمل (قد تنفذها عدة أقسام)
CREATE TABLE IF NOT EXISTS work_groups(
    group_no TEXT PRIMARY KEY, title TEXT NOT NULL, doc_date TEXT NOT NULL,
    requesting_dept TEXT, tag_no TEXT, equipment_name TEXT, location TEXT,
    status TEXT NOT NULL DEFAULT 'P' CHECK (status IN ('P','O','C')),
    start_date TEXT, end_date TEXT, remarks TEXT, notes TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP);

-- تسجيل ساعات العمل اليومية (أعداد وساعات بدون أسماء حالياً)
CREATE TABLE IF NOT EXISTS labor_log(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_no TEXT NOT NULL REFERENCES jobs(doc_no),
    work_date TEXT NOT NULL, workers INTEGER DEFAULT 0,
    spv_hours REAL DEFAULT 0, tech_hours REAL DEFAULT 0,
    ot_hours REAL DEFAULT 0, cont_hours REAL DEFAULT 0, note TEXT, notes TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS ix_labor_job_date ON labor_log(job_no, work_date);

CREATE TABLE IF NOT EXISTS spare_parts(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_no TEXT NOT NULL REFERENCES jobs(doc_no),
    stock_no TEXT, description TEXT, unit TEXT,
    qty REAL DEFAULT 0, returned REAL DEFAULT 0);

CREATE TABLE IF NOT EXISTS service_requests(
    doc_no TEXT PRIMARY KEY, doc_date TEXT NOT NULL,
    requesting_dept TEXT, job_no TEXT, tag_no TEXT,
    equipment_name TEXT, location TEXT,
    service_type TEXT NOT NULL, description TEXT NOT NULL,
    from_date TEXT, to_date TEXT, est_hours REAL, category TEXT,
    contact TEXT, planning_note TEXT,
    status TEXT NOT NULL DEFAULT 'P' CHECK (status IN ('P','O','C')),
    progress INTEGER NOT NULL DEFAULT 0,
    accepted_date TEXT, accepted_by TEXT,
    remarks TEXT, notes TEXT, legacy_no TEXT, wr_no TEXT, plan_code TEXT, executor TEXT,
    priority TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP);

-- تقارير التفتيش الفني TIR: يصدرها التخطيط (PLN) بناءً على WR ويُكملها التفتيش (INSP)
CREATE TABLE IF NOT EXISTS inspection_reports(
    doc_no TEXT PRIMARY KEY, doc_date TEXT NOT NULL,
    wr_no TEXT,              -- طلب العمل المرتبط (اختياري)
    job_no TEXT,             -- أمر العمل المرتبط (اختياري)
    tag_no TEXT, equipment_name TEXT DEFAULT '', location TEXT DEFAULT '',
    scope TEXT,              -- نطاق التفتيش (VISUAL/NDT/HYDRO/THICKNESS/GENERAL/OTHER)
    requesting_note TEXT,    -- ملاحظة التخطيط عند الإصدار
    wps_spec TEXT,           -- المواصفات التقنية (يملؤها INSP)
    coating_system TEXT,     -- نظام الطلاء (يملؤها INSP)
    findings TEXT,           -- الملاحظات والنتائج (يملؤها INSP)
    recommendations TEXT,    -- التوصيات (يملؤها INSP)
    status TEXT NOT NULL DEFAULT 'P' CHECK(status IN ('P','O','C')),
    form_json TEXT,          -- النموذج الهندسي المنظم (JSON) - انظر tir_form.py
    reason TEXT, insp_types TEXT,   -- سبب التفتيش وأنواع الفحص المطلوبة (رموز مفصولة بفاصلة)
    priority TEXT, due_date TEXT, equip_state TEXT,
    reqs_json TEXT,          -- Inspection operations and separate preparation requirements
    studied_at TEXT,         -- وقت دراسة التفتيش للطلب وإرساله المتطلبات
    sent_at TEXT, sent_by TEXT, sent_with_recs INTEGER,   -- إرسال التخطيط للتقرير للجهة الطالبة
    submitted_at TEXT,       -- توقيت رفع التقرير من INSP
    plan_code TEXT,          -- كود بند الخطة السنوية (إن نشأ منها)
    notes TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS ix_tir_wr ON inspection_reports(wr_no);

-- ساعات العمل اليومية لطلبات الخدمة (إجمالي ساعات اليوم لكل طلب)
CREATE TABLE IF NOT EXISTS sr_labor_log(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sr_no TEXT NOT NULL REFERENCES service_requests(doc_no),
    work_date TEXT NOT NULL, workers INTEGER DEFAULT 0,
    hours REAL DEFAULT 0, note TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS ix_srlabor ON sr_labor_log(sr_no, work_date);

-- المخزون / المواد المستهلكة في طلبات الخدمة
CREATE TABLE IF NOT EXISTS sr_materials(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sr_no TEXT NOT NULL REFERENCES service_requests(doc_no),
    stock_no TEXT, description TEXT, unit TEXT,
    qty REAL DEFAULT 0, returned REAL DEFAULT 0);

-- الخطة السنوية للصيانة الشاملة / الوقائية: صف لكل معدة وشهر تنفيذها
CREATE TABLE IF NOT EXISTS pm_schedule(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    year INTEGER NOT NULL, dept TEXT NOT NULL, plan_type TEXT NOT NULL,
    eq_class TEXT, equipment_id INTEGER NOT NULL REFERENCES equipment(id),
    month INTEGER NOT NULL CHECK (month BETWEEN 1 AND 12),
    score REAL, reason TEXT, wr_no TEXT, note TEXT, notes TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(year, plan_type, equipment_id));
CREATE INDEX IF NOT EXISTS ix_pm_plan ON pm_schedule(year, dept, plan_type);

-- الخطة السنوية المعتمدة (تُستورد من قالب Excel): رأس الخطة لكل (سنة، قسم إنتاج)
CREATE TABLE IF NOT EXISTS plan_headers(
    year INTEGER NOT NULL, prod_dept TEXT NOT NULL,
    approved_on TEXT, minutes_no TEXT, imported_at TEXT, imported_by TEXT,
    PRIMARY KEY (year, prod_dept));
-- بنود الخطة: صف لكل (معدة، شهر) ولكل قسم صيانة ونوع خطة
CREATE TABLE IF NOT EXISTS plan_items(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    year INTEGER NOT NULL, prod_dept TEXT NOT NULL, dept TEXT NOT NULL,
    plan_type TEXT NOT NULL, equipment_id INTEGER NOT NULL REFERENCES equipment(id),
    month INTEGER NOT NULL CHECK (month BETWEEN 1 AND 12),
    notes TEXT, wr_no TEXT, decision TEXT, decision_note TEXT, eq_type TEXT,
    item_key TEXT, plan_code TEXT,
    UNIQUE(year, prod_dept, dept, plan_type, equipment_id, month));
CREATE INDEX IF NOT EXISTS ix_plan_items ON plan_items(year, prod_dept, dept, plan_type);

-- الجهات المنفذة لطلبات الخدمة (شركات ومقاولون وورش): قائمة تتسع بالإضافة في آخرها
CREATE TABLE IF NOT EXISTS executors(
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP);

-- Shared reference data maintained by departments and reviewed by administrators.
CREATE TABLE IF NOT EXISTS master_data(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category TEXT NOT NULL CHECK(category IN ('LOCATION','EQUIPMENT_NAME','TAG','EXECUTOR')),
    value TEXT NOT NULL COLLATE NOCASE,
    active INTEGER NOT NULL DEFAULT 1,
    created_by TEXT, created_dept TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_by TEXT, updated_dept TEXT, updated_at TEXT,
    UNIQUE(category,value));
CREATE INDEX IF NOT EXISTS ix_master_data_category ON master_data(category,active,value);

-- سجل زمني لكل إجراء على أي مستند (يظهر للجهة الطالبة)
CREATE TABLE IF NOT EXISTS events(
    id INTEGER PRIMARY KEY AUTOINCREMENT, doc_no TEXT NOT NULL, ts TEXT NOT NULL,
    actor TEXT, event TEXT NOT NULL, note TEXT);
CREATE INDEX IF NOT EXISTS ix_events_doc ON events(doc_no, id);

-- إعدادات يضبطها المخطط (أهداف وحدود التقارير الشهرية ووقت الإغلاق التلقائي)
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);

-- القوى العاملة اليومية لكل قسم (أعداد فقط)
CREATE TABLE IF NOT EXISTS manpower_daily(
    report_date TEXT NOT NULL, dept TEXT NOT NULL,
    approved INTEGER DEFAULT 0, supervisors INTEGER DEFAULT 0,
    technicians INTEGER DEFAULT 0, rent INTEGER DEFAULT 0, leave_n INTEGER DEFAULT 0,
    absent INTEGER DEFAULT 0, sick INTEGER DEFAULT 0,
    in_train INTEGER DEFAULT 0, ex_train INTEGER DEFAULT 0,
    shift_rest INTEGER DEFAULT 0, other INTEGER DEFAULT 0,
    contract INTEGER DEFAULT 0,
    PRIMARY KEY (report_date, dept));

-- Department-specific weekly calendars with effective dating.
CREATE TABLE IF NOT EXISTS department_work_calendar(
    dept TEXT NOT NULL,
    weekday INTEGER NOT NULL CHECK(weekday BETWEEN 0 AND 6),
    is_workday INTEGER NOT NULL CHECK(is_workday IN (0,1)),
    effective_from TEXT NOT NULL,
    updated_by TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (dept, weekday, effective_from));
CREATE INDEX IF NOT EXISTS ix_department_work_calendar_lookup
    ON department_work_calendar(dept, weekday, effective_from);

-- Explicit department rest-day exceptions override the weekly calendar.
CREATE TABLE IF NOT EXISTS department_calendar_exceptions(
    dept TEXT NOT NULL,
    exception_date TEXT NOT NULL,
    reason TEXT NOT NULL,
    updated_by TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (dept, exception_date));
CREATE INDEX IF NOT EXISTS ix_department_calendar_exceptions_date
    ON department_calendar_exceptions(dept, exception_date);
"""


# ----------------------------------------------------------------------------
# الاتصال والمعاملات
# ----------------------------------------------------------------------------
INDEXES = """
CREATE INDEX IF NOT EXISTS ix_wr_status   ON work_requests(status, doc_date);
CREATE INDEX IF NOT EXISTS ix_wr_date     ON work_requests(doc_date);
CREATE INDEX IF NOT EXISTS ix_wr_req      ON work_requests(requesting_dept, doc_date);
CREATE INDEX IF NOT EXISTS ix_wr_group    ON work_requests(group_no);
CREATE INDEX IF NOT EXISTS ix_wr_parent   ON work_requests(parent_job);
CREATE INDEX IF NOT EXISTS ix_wr_plancode ON work_requests(plan_code);
CREATE INDEX IF NOT EXISTS ix_jobs_wr     ON jobs(wr_no);
CREATE INDEX IF NOT EXISTS ix_jobs_type   ON jobs(doc_type, status);
CREATE INDEX IF NOT EXISTS ix_jobs_req    ON jobs(doc_type, requesting_dept);
CREATE INDEX IF NOT EXISTS ix_jobs_dept_date ON jobs(exec_dept, doc_date);
CREATE INDEX IF NOT EXISTS ix_jobs_plan   ON jobs(plan_code);
CREATE INDEX IF NOT EXISTS ix_sr_wr       ON service_requests(wr_no);
CREATE INDEX IF NOT EXISTS ix_sr_job      ON service_requests(job_no, status);
CREATE INDEX IF NOT EXISTS ix_sr_status   ON service_requests(status);
CREATE INDEX IF NOT EXISTS ix_sr_plan     ON service_requests(plan_code);
CREATE INDEX IF NOT EXISTS ix_tir_status  ON inspection_reports(status);
CREATE INDEX IF NOT EXISTS ix_tir_plan    ON inspection_reports(plan_code);
CREATE INDEX IF NOT EXISTS ix_labor_date  ON labor_log(work_date);
CREATE INDEX IF NOT EXISTS ix_srlabor_dt  ON sr_labor_log(work_date);
CREATE INDEX IF NOT EXISTS ix_spare_job   ON spare_parts(job_no);
CREATE INDEX IF NOT EXISTS ix_srmat_sr    ON sr_materials(sr_no);
CREATE INDEX IF NOT EXISTS ix_pi_code     ON plan_items(plan_code);
CREATE INDEX IF NOT EXISTS ix_pi_wr       ON plan_items(wr_no);
CREATE INDEX IF NOT EXISTS ix_pi_eq       ON plan_items(equipment_id);
CREATE INDEX IF NOT EXISTS ix_events_ev   ON events(event, doc_no);
"""

PROFILE = os.environ.get("CMMS_PROFILE") == "1"   # CMMS_PROFILE=1 يطبع الاستعلامات الأبطأ من 50ms


def get_conn():
    # وضع WAL يُحفظ داخل ملف القاعدة، ويُفعَّل مرة واحدة في init_db()
    conn = sqlite3.connect(DB_PATH, timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=30000")
    conn.execute("PRAGMA cache_size=-65536")        # 64MB لكل اتصال
    conn.execute("PRAGMA temp_store=MEMORY")
    conn.execute("PRAGMA mmap_size=268435456")      # 256MB
    return conn


@contextmanager
def tx():
    """معاملة كتابة ذرّية (BEGIN IMMEDIATE) تمنع تكرار الأرقام التسلسلية."""
    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.execute("COMMIT")
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


_tl = threading.local()   # اتصال قراءة واحد لكل خيط بدل فتح اتصال جديد لكل استعلام


def query(sql, params=()):
    conn = getattr(_tl, "conn", None)
    if conn is None:
        conn = _tl.conn = get_conn()
    t0 = time.perf_counter() if PROFILE else 0
    try:
        rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
    except sqlite3.Error:
        try:
            conn.close()
        except sqlite3.Error:
            pass
        _tl.conn = None
        raise
    if PROFILE:
        ms = (time.perf_counter() - t0) * 1000
        if ms > 50:
            print(f"[SLOW] {ms:.0f} ms  {' '.join(sql.split())[:110]}")
    return rows


_ver_lock = threading.Lock()
_ver_conn = None


def data_version():
    """رقم يتغير عند أي كتابة على القاعدة (من أي مستخدم). يُستخدم كمفتاح للتخزين المؤقت."""
    global _ver_conn
    with _ver_lock:
        if _ver_conn is None:
            _ver_conn = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False,
                                        isolation_level=None)
        return _ver_conn.execute("PRAGMA data_version").fetchone()[0]


def _cols(conn, table):
    return [r["name"] for r in conn.execute(f"PRAGMA table_info({table})")]


def _migrate(conn):
    """ترقية قاعدة بيانات قديمة (قبل دعم المعدات بدون رقم) دون فقدان بيانات."""
    eq = _cols(conn, "equipment")
    if eq and "id" not in eq:
        conn.execute("ALTER TABLE equipment RENAME TO equipment_old")
        conn.execute("""CREATE TABLE equipment(
            id INTEGER PRIMARY KEY AUTOINCREMENT, tag_no TEXT UNIQUE,
            name TEXT DEFAULT '', location TEXT DEFAULT '',
            cost_center TEXT DEFAULT '', description TEXT DEFAULT '')""")
        conn.execute("""INSERT INTO equipment(tag_no,description,cost_center,location)
            SELECT NULLIF(TRIM(tag_no),''), COALESCE(description,''),
                   COALESCE(cost_center,''), COALESCE(location,'')
            FROM equipment_old""")
        conn.execute("DROP TABLE equipment_old")
    have = _cols(conn, "equipment")
    for c, t in (("eq_class", "TEXT"), ("maint_dept", "TEXT"), ("run_hours", "REAL"),
                 ("overhaul_interval", "REAL"), ("last_overhaul_hours", "REAL"),
                 ("last_overhaul_date", "TEXT"), ("vibration", "REAL"),
                 ("condition", "TEXT"), ("readings_date", "TEXT"),
                 ("op_dept", "TEXT")):
        if have and c not in have:
            conn.execute(f"ALTER TABLE equipment ADD COLUMN {c} {t}")
    legacy_sr_acceptance = False
    for table, extra in (("jobs", ["equipment_name", "accepted_date", "accepted_by", "auto_closed_at", "completed_at", "group_no",
                                   "plan_code", "close_reason", "close_note"]),
                         ("work_requests", ["equipment_name", "location", "submitted_at",
                                            "reviewed_at", "reject_reason", "accepted_date", "accepted_by",
                                            "group_no", "linked_sr", "parent_job", "need", "plan_ref",
                                            "plan_code", "src_tir", "src_jc", "cost_center", "materials",
                                            "special_equip", "requesting_entity", "paper_request_date"]),
                         ("service_requests", ["equipment_name", "location", "wr_no", "plan_code",
                              "executor", "accepted_date", "accepted_by", "priority"])):
        have = _cols(conn, table)
        if table == "service_requests" and have and "accepted_date" not in have:
            legacy_sr_acceptance = True
        if have:
            for c in extra:
                if c not in have:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {c} TEXT")
    have = _cols(conn, "service_requests")
    if have and "priority" in have:
        conn.execute(
            "UPDATE service_requests SET priority=(SELECT priority FROM work_requests "
            "WHERE work_requests.doc_no=service_requests.wr_no) "
            "WHERE (priority IS NULL OR TRIM(priority)='') AND wr_no IS NOT NULL"
        )
    if have and "progress" not in have:
        conn.execute("ALTER TABLE service_requests ADD COLUMN progress INTEGER NOT NULL DEFAULT 0")
        conn.execute("UPDATE service_requests SET progress=100 WHERE status='C'")
    if legacy_sr_acceptance:
        conn.execute("UPDATE service_requests SET accepted_date=COALESCE(accepted_date,doc_date),"
                     " accepted_by=COALESCE(accepted_by,'LEGACY') WHERE status='C'")
    have = _cols(conn, "jobs")
    if have and "cat_set" not in have:   # الموجود سابقاً يُعتبر مصنَّفاً
        conn.execute("ALTER TABLE jobs ADD COLUMN cat_set INTEGER DEFAULT 1")
    # ترقية جدول inspection_reports إلى الهيكل الجديد
    have = _cols(conn, "inspection_reports")
    if have:
        for c in ["wr_no", "equipment_name", "location", "recommendations",
                  "requesting_note", "submitted_at", "plan_code", "form_json", "reason",
                  "insp_types", "priority", "due_date", "equip_state", "reqs_json",
                  "studied_at", "sent_at", "sent_by", "sent_with_recs"]:
            if c not in have:
                conn.execute(f"ALTER TABLE inspection_reports ADD COLUMN {c} TEXT")
        if "status" not in have:
            conn.execute("ALTER TABLE inspection_reports ADD COLUMN status TEXT DEFAULT 'C'")
            conn.execute(
                "UPDATE inspection_reports SET status=CASE"
                " WHEN findings IS NOT NULL THEN 'C' ELSE 'P' END")



def _migrate_event_details(conn):
    """Extend the immutable activity log with field-level change details."""
    have = _cols(conn, "events")
    for column in ("field", "old_value", "new_value"):
        if column not in have:
            conn.execute(f"ALTER TABLE events ADD COLUMN {column} TEXT")


def _migrate_notes(conn):
    """Add a common notes field while preserving legacy remarks/note values."""
    tables = {
        "work_requests": ("notes", None),
        "jobs": ("notes", "remarks"),
        "work_groups": ("notes", "remarks"),
        "labor_log": ("notes", "note"),
        "service_requests": ("notes", "remarks"),
        "inspection_reports": ("notes", None),
        "sr_labor_log": ("notes", "note"),
        "pm_schedule": ("notes", "note"),
    }
    for table, (column, legacy) in tables.items():
        have = _cols(conn, table)
        if not have:
            continue
        if column not in have:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT")
            have.append(column)
        if legacy and legacy in have:
            conn.execute(
                f"UPDATE {table} SET {column}=NULLIF(TRIM({legacy}),'') "
                f"WHERE ({column} IS NULL OR TRIM({column})='') "
                f"AND {legacy} IS NOT NULL AND TRIM({legacy})<>''"
            )


def _migrate_plans(conn):
    have = _cols(conn, "plan_items")
    if have and "eq_type" not in have:
        conn.execute("ALTER TABLE plan_items ADD COLUMN eq_type TEXT")
    if have and "item_key" not in have:
        conn.execute("ALTER TABLE plan_items ADD COLUMN item_key TEXT")
    if have and "plan_code" not in have:
        conn.execute("ALTER TABLE plan_items ADD COLUMN plan_code TEXT")


def _migrate_admin(conn):
    """Create isolated admin authentication, sessions, approvals and audit tables."""
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS admin_accounts(
        username TEXT PRIMARY KEY, salt BLOB NOT NULL, password_hash BLOB NOT NULL,
        iterations INTEGER NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS admin_sessions(
        token_hash TEXT PRIMARY KEY, username TEXT NOT NULL REFERENCES admin_accounts(username),
        expires_at TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        revoked_at TEXT);
    CREATE TABLE IF NOT EXISTS department_approvals(
        dept TEXT PRIMARY KEY, approved INTEGER NOT NULL CHECK(approved >= 0),
        updated_by TEXT NOT NULL, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS admin_audit_log(
        id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL,
        action TEXT NOT NULL, dept TEXT, old_value TEXT, new_value TEXT,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS daily_workday_types(
        work_date TEXT PRIMARY KEY,
        day_type TEXT NOT NULL CHECK(day_type IN ('NORMAL','NON_WORKING')),
        created_by TEXT NOT NULL, created_dept TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS daily_workday_type_history(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        work_date TEXT NOT NULL, old_type TEXT, new_type TEXT NOT NULL,
        action TEXT NOT NULL, actor TEXT NOT NULL, actor_dept TEXT NOT NULL,
        reason TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE INDEX IF NOT EXISTS ix_workday_type_history_date
        ON daily_workday_type_history(work_date, id);
    CREATE TABLE IF NOT EXISTS daily_workday_type_change_requests(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        work_date TEXT NOT NULL, current_type TEXT NOT NULL, requested_type TEXT NOT NULL,
        reason TEXT NOT NULL, requested_by TEXT NOT NULL, requested_dept TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'PENDING'
            CHECK(status IN ('PENDING','APPROVED','REJECTED','SUPERSEDED')),
        reviewed_by TEXT, review_note TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        reviewed_at TEXT);
    CREATE INDEX IF NOT EXISTS ix_workday_type_requests_status
        ON daily_workday_type_change_requests(status, work_date, id);
    CREATE TABLE IF NOT EXISTS daily_workday_type_settings(
        setting_key TEXT PRIMARY KEY, setting_value TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS daily_workday_auto_suspend_log(
        work_date TEXT PRIMARY KEY,
        suspended_count INTEGER NOT NULL DEFAULT 0,
        processed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS department_users(
        username TEXT PRIMARY KEY, display_name TEXT NOT NULL,
        dept TEXT NOT NULL REFERENCES departments(code),
        salt BLOB NOT NULL, password_hash BLOB NOT NULL, iterations INTEGER NOT NULL,
        active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS department_user_sessions(
        token_hash TEXT PRIMARY KEY, username TEXT NOT NULL REFERENCES department_users(username),
        expires_at TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        revoked_at TEXT);
    CREATE INDEX IF NOT EXISTS ix_admin_audit_created ON admin_audit_log(created_at);
    CREATE INDEX IF NOT EXISTS ix_department_users_dept ON department_users(dept, active);
    """)


def _migrate_labor_extensions(conn):
    """Add workforce fields and immutable audit/archive tables without losing data."""
    # The previous per-supervisor technical-hours ceiling is no longer an active setting.
    conn.execute("DELETE FROM settings WHERE key='supervisor_hours_per_day'")
    manpower_cols = _cols(conn, "manpower_daily")
    if manpower_cols and "rent" not in manpower_cols:
        conn.execute("ALTER TABLE manpower_daily ADD COLUMN rent INTEGER NOT NULL DEFAULT 0")
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS daily_data_correction_audit(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        data_type TEXT NOT NULL CHECK(data_type IN ('MANPOWER','LABOR')),
        dept TEXT NOT NULL,
        work_date TEXT NOT NULL,
        record_key TEXT NOT NULL,
        old_values TEXT,
        new_values TEXT,
        reason TEXT NOT NULL,
        admin_username TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    CREATE INDEX IF NOT EXISTS ix_daily_correction_date
        ON daily_data_correction_audit(work_date, dept, id);
    CREATE TABLE IF NOT EXISTS report_archive(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        report_type TEXT NOT NULL CHECK(report_type IN ('DAILY','MONTHLY')),
        dept TEXT NOT NULL,
        period_start TEXT NOT NULL,
        period_end TEXT NOT NULL,
        version INTEGER NOT NULL,
        file_name TEXT NOT NULL,
        content BLOB NOT NULL,
        created_by TEXT NOT NULL,
        note TEXT,
        source_data_version TEXT,
        correction_audit_id INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(report_type, dept, period_start, period_end, version)
    );
    CREATE INDEX IF NOT EXISTS ix_report_archive_period
        ON report_archive(report_type, dept, period_start, period_end, version);
    """)
    archive_cols = _cols(conn, "report_archive")
    if archive_cols and "correction_audit_id" not in archive_cols:
        conn.execute(
            "ALTER TABLE report_archive ADD COLUMN correction_audit_id INTEGER NOT NULL DEFAULT 0"
        )


def init_db():
    conn = get_conn()
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        _migrate(conn)
        _migrate_plans(conn)
        _migrate_admin(conn)
        conn.execute(
            "INSERT OR IGNORE INTO daily_workday_type_settings(setting_key,setting_value) "
            "VALUES('activation_date',?)",
            (NOW_FN().date().isoformat(),),
        )
        conn.executescript(SCHEMA)
        _migrate_labor_extensions(conn)
        _migrate_event_details(conn)
        _migrate_notes(conn)
        # Backfill shared catalogs from existing records without altering or deleting legacy data.
        conn.execute(
            "INSERT OR IGNORE INTO master_data(category,value,created_by,created_dept) "
            "SELECT 'TAG',tag_no,'MIGRATION','SYSTEM' FROM equipment "
            "WHERE tag_no IS NOT NULL AND TRIM(tag_no)<>''")
        conn.execute(
            "INSERT OR IGNORE INTO master_data(category,value,created_by,created_dept) "
            "SELECT 'EQUIPMENT_NAME',name,'MIGRATION','SYSTEM' FROM equipment "
            "WHERE name IS NOT NULL AND TRIM(name)<>''")
        conn.execute(
            "INSERT OR IGNORE INTO master_data(category,value,created_by,created_dept) "
            "SELECT 'LOCATION',location,'MIGRATION','SYSTEM' FROM equipment "
            "WHERE location IS NOT NULL AND TRIM(location)<>''")
        conn.execute(
            "INSERT OR IGNORE INTO master_data(category,value,created_by,created_dept) "
            "SELECT 'EXECUTOR',name,'MIGRATION','SYSTEM' FROM executors "
            "WHERE name IS NOT NULL AND TRIM(name)<>''")
        # Preserve the latest legacy Approved value when migrating existing daily manpower records.
        if _cols(conn, "manpower_daily"):
            conn.execute(
                "INSERT OR IGNORE INTO department_approvals(dept,approved,updated_by) "
                "SELECT m.dept, m.approved, 'MIGRATION' FROM manpower_daily m WHERE m.report_date=(SELECT MAX(m2.report_date) FROM manpower_daily m2 WHERE m2.dept=m.dept)")
        conn.executescript(INDEXES)
        conn.execute("BEGIN IMMEDIATE")
        try:
            _backfill_plan_codes(conn)
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        conn.execute("UPDATE service_requests SET service_type='OTHER'"
                     " WHERE service_type='CONTRACTOR'")
        conn.executemany(
            "INSERT OR IGNORE INTO departments VALUES (?,?,?,?)", DEPARTMENTS)
        conn.execute("PRAGMA optimize")
    finally:
        conn.close()


# ساعة النظام (قابلة للاستبدال في سكربت البيانات التجريبية)
NOW_FN = datetime.now


def _stamp():
    return NOW_FN().strftime("%Y-%m-%d %H:%M")


# ----------------------------------------------------------------------------
# الأقسام
# ----------------------------------------------------------------------------
def dept_codes(kind=None):
    return [d[0] for d in DEPARTMENTS if kind is None or d[3] == kind]


def dept_label(code):
    if code == "OTH":
        return "Other"
    for c, en, ar, _ in DEPARTMENTS:
        if c == code:
            return en
    return code or ""


def plan_dept_en(code):
    """اسم القسم المنفذ في الخطة: M/E/I أو OTH (جهات خارجية: شركات أخرى غير أقسام الصيانة)."""
    return "Other" if code == "OTH" else dept_en(code)


def plan_dept_label(code):
    return "Other - External Contractor" if code == "OTH" else dept_label(code)


def dept_en(code):
    if code == "OTH":
        return "Other"
    for c, en, _, _ in DEPARTMENTS:
        if c == code:
            return en
    return code or ""


# ----------------------------------------------------------------------------
# الترقيم الذكي: [النوع]-[الجهة المنفذة]-[السنة]-[التسلسل]
# ----------------------------------------------------------------------------
def _next_number(conn, doc_type, dept, doc_date):
    yy = doc_date.year % 100
    conn.execute(
        "INSERT OR IGNORE INTO sequences(doc_type,dept,yy,last_no) VALUES(?,?,?,0)",
        (doc_type, dept, yy))
    conn.execute(
        "UPDATE sequences SET last_no=last_no+1 WHERE doc_type=? AND dept=? AND yy=?",
        (doc_type, dept, yy))
    n = conn.execute(
        "SELECT last_no FROM sequences WHERE doc_type=? AND dept=? AND yy=?",
        (doc_type, dept, yy)).fetchone()[0]
    return f"{doc_type}-{NUM_CODE.get(dept, dept)}-{yy:02d}-{n:03d}"


def _clean(x):
    return (x or "").strip()


def validate_equipment(tag, name, location):
    """المعدة تُحدَّد برقمها (Tag No.)، أو باسمها الهندسي/الصناعي مع موقعها."""
    tag, name, location = _clean(tag), _clean(name), _clean(location)
    if not tag and not (name and location):
        raise ValueError("Specify the equipment by Tag No. or by equipment name and location")
    return tag, name, location


def equipment_label(tag, name, location):
    tag, name, location = _clean(tag), _clean(name), _clean(location)
    if tag:
        return f"{tag} - {name}" if name else tag
    return f"{name} ({location})" if location else name


def _upsert_equipment(conn, tag, name="", location="", cost_center=""):
    tag, name, location, cost_center = map(_clean, (tag, name, location, cost_center))
    if tag:
        if conn.execute("SELECT 1 FROM equipment WHERE tag_no=?", (tag,)).fetchone():
            conn.execute(
                "UPDATE equipment SET name=COALESCE(NULLIF(?,''),name),"
                " location=COALESCE(NULLIF(?,''),location),"
                " cost_center=COALESCE(NULLIF(?,''),cost_center) WHERE tag_no=?",
                (name, location, cost_center, tag))
        else:
            conn.execute("INSERT INTO equipment(tag_no,name,location,cost_center)"
                         " VALUES(?,?,?,?)", (tag, name, location, cost_center))
    elif name and location:
        conn.execute("INSERT OR IGNORE INTO equipment(tag_no,name,location,cost_center)"
                     " VALUES(NULL,?,?,?)", (name, location, cost_center))


def save_equipment(tag, name, location, cost_center="", actor=None, **extra):
    """يحفظ تعريف المعدة؛ أي حقول تصنيف إضافية تتطلب منفذ Planning."""
    tag, name, location = validate_equipment(tag, name, location)
    with tx() as conn:
        _upsert_equipment(conn, tag, name, location, cost_center)
        row = (conn.execute("SELECT id FROM equipment WHERE tag_no=?", (tag,)).fetchone() if tag
               else conn.execute("SELECT id FROM equipment WHERE tag_no IS NULL AND name=?"
                                 " AND location=?", (name, location)).fetchone())
    if extra and row:
        update_equipment_data(row["id"], actor=actor, **extra)
    return row["id"] if row else None


def list_equipment():
    rows = query("SELECT * FROM equipment ORDER BY COALESCE(tag_no,''), name")
    for r in rows:
        r["label"] = equipment_label(r["tag_no"], r["name"], r["location"])
    return rows


def log_event(conn, doc_no, event, actor=None, note=None, field=None,
              old_value=None, new_value=None):
    identity = _EVENT_ACTOR_IDENTITY.get()
    if identity:
        display_name, username, dept = identity
        account_label = f"{display_name} [{username}]" if username else display_name
        if actor is None or actor in (display_name, dept):
            actor = f"{account_label} — {dept}"
    # Self-heal older Streamlit-cached sessions whose init_db() ran before this migration.
    # SQLite permits these additive ALTER TABLE operations inside the caller's transaction.
    _migrate_event_details(conn)
    conn.execute(
        "INSERT INTO events(doc_no,ts,actor,event,note,field,old_value,new_value) "
        "VALUES(?,?,?,?,?,?,?,?)",
        (doc_no, _stamp(), actor, event, note, field,
         None if old_value is None else str(old_value),
         None if new_value is None else str(new_value)))


def _today():
    """تاريخ الإصدار: دائماً تاريخ النظام الحالي (لا يقبل أي تاريخ من المستخدم)."""
    return NOW_FN().date()


def _iso(d):
    return d.isoformat() if isinstance(d, date) else d


def _as_date(d):
    return d if isinstance(d, date) else date.fromisoformat(d)


# ----------------------------------------------------------------------------
# طلبات العمل WR
# ----------------------------------------------------------------------------
def create_wr(doc_date, requesting_dept, exec_dept, description, tag_no=None,
              priority="Normal", contact=None, legacy_no=None,
              equipment_name=None, location=None, actor=None, parent_job=None,
              need=None, plan_ref=None, plan_code=None, cost_center=None, materials=None,
              special_equip=None, requesting_entity=None, notes=None, paper_request_date=None):
    """طلب عمل من أي قسم في الشركة. الجهة المنفذة اختيارية (فارغة = غير محددة)،
    و need = المطلوب (نص يصف ما هو مطلوب).
    طلب الخدمة (SR) نفسه يصدره التخطيط وحده لأن الخدمات تأتي من خارج الشركة."""
    doc_date = _today()   # تاريخ الإصدار مثبّت على تاريخ اليوم ولا يُعدَّل
    _require_daily_workday_type(doc_date, actor, "registering or processing Work Requests")
    maint = dept_codes("MAINTENANCE")
    exec_dept = exec_dept or ""
    requesting_entity = _clean(requesting_entity) or None
    if requesting_dept == "OTH" and actor != "PLN":
        raise ValueError("Only Planning can register external paper Work Requests")
    if paper_request_date:
        try:
            paper_request_date = _iso(_as_date(paper_request_date))
        except (TypeError, ValueError):
            raise ValueError("Paper request date must be a valid date") from None
    if requesting_dept == "OTH":
        if not requesting_entity:
            raise ValueError("Requesting department / entity is required for Other requests")
        legacy_no = _clean(legacy_no) or None
        if not legacy_no:
            raise ValueError("Paper request number is required for external requests")
        if not paper_request_date:
            raise ValueError("Paper request date is required for external requests")
    else:
        requesting_entity = None
        paper_request_date = None
    if exec_dept:
        if exec_dept not in maint:
            raise ValueError("Executing department must be M, E, or I")
        if requesting_dept in maint and requesting_dept == exec_dept:
            raise ValueError("A Work Request between Maintenance departments must be directed to another Maintenance department")
    need = (need or "").strip() or None
    if not (description or "").strip():
        if need:
            description = need
        else:
            raise ValueError("Description is required")
    group_no = None
    if parent_job:   # طلب ناشئ أثناء تنفيذ أمر قائم: يرث المعدة والعمل الرئيسي
        p = query("SELECT * FROM jobs WHERE doc_no=?", (parent_job,))
        if not p:
            raise ValueError("Parent job does not exist")
        p = p[0]
        if p["doc_type"] != "WO":
            raise ValueError(
                "Job Cards cannot be parent documents for Work Requests; submit an independent Work Request"
            )
        if p.get("plan_code") and requesting_dept in maint:
            # العمل المخطط من الخطة السنوية: التخطيط مسؤول عن كل أوامره وخدماته وتفتيشه
            raise ValueError(
                f"This job is scheduled in the Annual Plan (item code {p['plan_code']}): Planning & Programming "
                "is responsible for all required Work Orders, Service Requests, and Inspections. Maintenance departments must not submit requests for this item "
                "— inform Planning of your requirements")
        tag_no = tag_no or p["tag_no"]
        equipment_name = equipment_name or p["equipment_name"]
        location = location or p["location"]
        group_no = p["group_no"]
    tag_no, equipment_name, location = validate_equipment(tag_no, equipment_name, location)
    with tx() as conn:
        no = _next_number(conn, "WR", requesting_dept, _as_date(doc_date))
        conn.execute(
            "INSERT INTO work_requests(doc_no,doc_date,requesting_dept,requesting_entity,exec_dept,"
            "tag_no,equipment_name,location,description,priority,contact,legacy_no,paper_request_date,"
            "parent_job,group_no,need,plan_ref,plan_code,notes) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (no, _iso(doc_date), requesting_dept, requesting_entity, exec_dept, tag_no or None,
             equipment_name, location, description.strip(), priority, contact, legacy_no, paper_request_date,
             parent_job or None, group_no, need or None, plan_ref or None,
             plan_code or None, _clean(notes) or None))
        if not plan_ref:     # طلب الخطة قد يضم عدة معدات: لا نعدّل بيانات المعدة المسجلة
            _upsert_equipment(conn, tag_no, equipment_name, location)
        conn.execute("UPDATE work_requests SET submitted_at=?, cost_center=?, materials=?,"
                     " special_equip=? WHERE doc_no=?",
                     (_stamp(), _clean(cost_center) or None, _clean(materials) or None,
                      _clean(special_equip) or None, no))
        log_event(conn, no, "WR_CREATED", actor or requesting_dept,
                  f"Regarding {parent_job}" if parent_job else None)
    return no


# ----------------------------------------------------------------------------
# حالات الغلق والقفل النهائي للمستندات
# ----------------------------------------------------------------------------
def is_job_closed(doc_no):
    """Return whether a Work Order is finally accepted or a Job Card is manually closed."""
    j = query("SELECT doc_type, status, accepted_date, auto_closed_at FROM jobs WHERE doc_no=?", (doc_no,))
    if not j or j[0]["status"] != "C":
        return False
    if j[0]["doc_type"] == "JC":
        return True
    return bool(j[0].get("accepted_date") or j[0].get("auto_closed_at"))


def is_sr_closed(doc_no):
    """طلب الخدمة يعتبر مقفلاً عند اكتماله."""
    s = query("SELECT status FROM service_requests WHERE doc_no=?", (doc_no,))
    return bool(s and s[0]["status"] == "C")


def is_tir_closed(doc_no):
    """An Inspection Request is closed only after every required report is sent."""
    t = query("SELECT status, sent_at FROM inspection_reports WHERE doc_no=?", (doc_no,))
    return bool(t and t[0]["status"] == "C" and t[0].get("sent_at"))


def _wr_inspection_documents(wr_no, conn=None):
    """Inspection reports issued directly for a WR or against one of its Work Orders."""
    sql = (
        "SELECT ir.* FROM inspection_reports ir "
        "WHERE ir.wr_no=? OR ir.job_no IN "
        "(SELECT doc_no FROM jobs WHERE wr_no=?) ORDER BY ir.doc_no"
    )
    if conn is not None:
        return conn.execute(sql, (wr_no, wr_no)).fetchall()
    return query(sql, (wr_no, wr_no))


def _wr_documents_ready_for_requester_close(jobs, srs, tirs):
    """All issued child documents are finished; an inspection report still needs WR closure."""
    return (
        bool(tirs)
        and all(j["status"] == "C" and
                (j.get("accepted_date") or j.get("auto_closed_at")) for j in jobs)
        and all(s["status"] == "C" and bool(s.get("accepted_date")) for s in srs)
        and all(t["status"] == "C" and bool(t.get("sent_at")) for t in tirs)
    )


def wr_ready_for_requester_close(wr_no):
    """Whether the requester can close a WR after all associated reports are dispatched."""
    if not wr_no:
        return False
    rows = query(
        "SELECT status, accepted_date FROM work_requests WHERE doc_no=?",
        (wr_no,),
    )
    if not rows or rows[0]["status"] == "REJECTED" or rows[0].get("accepted_date"):
        return False
    jobs, srs = wr_children(wr_no)
    tirs = _wr_inspection_documents(wr_no)
    return _wr_documents_ready_for_requester_close(jobs, srs, tirs)


def is_wr_closed(wr_no):
    """A WR is closed when rejected, or after all documents are closed and the requester closes any inspection-based WR."""
    if not wr_no:
        return False
    rows = query(
        "SELECT status, accepted_date FROM work_requests WHERE doc_no=?",
        (wr_no,),
    )
    if not rows:
        return False
    work_request = rows[0]
    if work_request["status"] in ("REJECTED", "CLOSED"):
        return True
    jobs, srs = wr_children(wr_no)
    tirs = _wr_inspection_documents(wr_no)
    if not (jobs or srs or tirs):
        return False
    all_jobs_done = all(
        j["status"] == "C" and (j.get("accepted_date") or j.get("auto_closed_at"))
        for j in jobs
    )
    all_srs_done = all(
        s["status"] == "C" and bool(s.get("accepted_date")) for s in srs
    )
    all_tirs_sent = all(
        t["status"] == "C" and bool(t.get("sent_at")) for t in tirs
    )
    # Sending a report is not requester acceptance. Inspection-based WRs remain
    # open until the requesting department explicitly closes the parent request.
    requester_closed_inspection = not tirs or bool(work_request.get("accepted_date"))
    return all_jobs_done and all_srs_done and all_tirs_sent and requester_closed_inspection


def accept_wr(wr_no, actor=None, note=None):
    """The requesting department explicitly accepts and closes an inspection-based Work Request."""
    _require_daily_workday_type(_today(), actor, "closing Work Requests")
    with tx() as conn:
        work_request = conn.execute(
            "SELECT status, requesting_dept, accepted_date FROM work_requests WHERE doc_no=?",
            (wr_no,),
        ).fetchone()
        if not work_request:
            raise ValueError("Work Request does not exist")
        if work_request["status"] == "REJECTED":
            raise ValueError("Rejected Work Requests are already closed")
        if work_request["accepted_date"]:
            raise ValueError("Work Request is already accepted and closed")
        authorized_requester = (
            actor == "PLN" if work_request["requesting_dept"] == "OTH"
            else actor == work_request["requesting_dept"]
        )
        if not actor or not authorized_requester:
            raise ValueError("Only the requesting department can close this Work Request")
        jobs = [dict(row) for row in conn.execute(
            "SELECT * FROM jobs WHERE wr_no=? ORDER BY doc_no", (wr_no,)
        ).fetchall()]
        srs = [dict(row) for row in conn.execute(
            "SELECT * FROM service_requests WHERE wr_no=? ORDER BY doc_no", (wr_no,)
        ).fetchall()]
        tirs = [dict(row) for row in _wr_inspection_documents(wr_no, conn=conn)]
        if not _wr_documents_ready_for_requester_close(jobs, srs, tirs):
            raise ValueError(
                "All related Work Orders and Service Requests must be accepted, "
                "and all Inspection Reports must be completed and sent before closing the Work Request"
            )
        closed_date = _today().isoformat()
        conn.execute(
            "UPDATE work_requests SET status='CLOSED', accepted_date=?, accepted_by=? WHERE doc_no=?",
            (closed_date, actor, wr_no),
        )
        log_event(
            conn, wr_no, "WR_ACCEPTED", actor,
            (note or "Work Request accepted and closed by the requesting department").strip(),
            field="Status", old_value="Awaiting requester closure", new_value="Closed",
        )


def set_wr_status(doc_no, status, actor=None, note=None):
    if actor != "PLN":
        raise ValueError("Only Planning can change a Work Request status")
    _require_daily_workday_type(_today(), actor, "updating Work Requests")
    if status not in ("NEW", "STUDY"):
        raise ValueError("Work Request status must be NEW or STUDY; use the dedicated workflow action")
    if is_wr_closed(doc_no):
        raise ValueError("Work Request is closed; its status cannot be changed")
    with tx() as conn:
        row = conn.execute("SELECT status FROM work_requests WHERE doc_no=?", (doc_no,)).fetchone()
        if not row:
            raise ValueError("Work Request does not exist")
        old = row["status"]
        if old not in ("NEW", "STUDY"):
            raise ValueError("Only an unprocessed Work Request can have its review status changed")
        if old == status:
            return
        conn.execute("UPDATE work_requests SET status=? WHERE doc_no=?", (status, doc_no))
        log_event(conn, doc_no, "WR_STATUS", actor, note or f"{old} → {status}",
                  field="Status", old_value=old, new_value=status)


# ----------------------------------------------------------------------------
# بطاقات العمل السريع JC وأوامر العمل WO
# ----------------------------------------------------------------------------
JOB_FIELDS = ["wr_no", "requesting_dept", "cost_center", "tag_no",
              "equipment_name", "location",
              "category", "priority", "est_hours", "contact", "planning_note",
              "need_crane", "need_forklift", "need_scaffold", "need_transport",
              "legacy_no", "group_no", "plan_code"]


def create_job(doc_type, doc_date, exec_dept, description, **data):
    doc_date = _today()   # تاريخ الإصدار مثبّت على تاريخ اليوم ولا يُعدَّل
    actor = data.pop("actor", None)
    if doc_type not in ("JC", "WO"):
        raise ValueError("Type must be JC or WO")
    if doc_type == "WO" and not data.get("wr_no"):
        raise ValueError("Cannot issue a Work Order without a Work Request")
    if doc_type == "WO" and actor != "PLN":
        raise ValueError("Only Planning can issue Work Orders")
    if doc_type == "WO":
        _require_daily_workday_type(doc_date, actor, "issuing Work Orders")
    elif doc_type == "JC":
        _require_daily_workday_type(doc_date, actor, "issuing Job Cards")
    if doc_type == "JC" and data.get("wr_no"):
        raise ValueError("Job Cards are independent records. Production must issue a separate Work Request for any additional scope.")
    if exec_dept not in dept_codes("MAINTENANCE"):
        raise ValueError("Executing department must be M, E, or I")
    if doc_type == "JC":
        requesting_dept = data.get("requesting_dept")
        if (not actor or requesting_dept not in dept_codes("PRODUCTION")
                or actor != requesting_dept):
            raise ValueError("Only the requesting Production department can issue its Job Card")
    if not (description or "").strip():
        raise ValueError("Description is required")
    vals = {k: data.get(k) for k in JOB_FIELDS}
    notes = _clean(data.get('notes')) or None
    if vals.get("wr_no") and not (vals.get("tag_no") or vals.get("equipment_name")):
        w = query("SELECT tag_no, equipment_name, location FROM work_requests WHERE doc_no=?", (vals["wr_no"],))
        if w:
            vals["tag_no"] = vals["tag_no"] or w[0]["tag_no"]
            vals["equipment_name"] = vals["equipment_name"] or w[0]["equipment_name"]
            vals["location"] = vals["location"] or w[0]["location"]
    tag, name, loc = validate_equipment(vals["tag_no"], vals["equipment_name"],
                                        vals["location"])
    vals["tag_no"], vals["equipment_name"], vals["location"] = tag or None, name, loc
    vals["category"] = vals["category"] or "CM"
    vals["priority"] = vals["priority"] or "Normal"
    for k in ("need_crane", "need_forklift", "need_scaffold", "need_transport"):
        vals[k] = 1 if vals[k] else 0
    # بطاقة العمل السريع لا تحتاج فحص مخزون (أعطال بسيطة بدون قطع غيار معقدة)
    stock_checked = 1 if doc_type == "JC" else 0
    with tx() as conn:
        if vals["wr_no"]:
            if is_wr_closed(vals["wr_no"]):
                raise ValueError("Work Request is fully accepted and closed; no additional Work Order can be issued")
            r = conn.execute("SELECT group_no, status, plan_code, requesting_dept"
                             " FROM work_requests WHERE doc_no=?", (vals["wr_no"],)).fetchone()
            if not r:
                raise ValueError("Work Request does not exist")
            if r["status"] in ("REJECTED", "RETURNED", "CANCELLED"):
                raise ValueError("This Work Request is not eligible for additional documents")
            # Keep the original requester from the WR; Planning may change the executing department.
            vals["requesting_dept"] = r["requesting_dept"]
            vals["plan_code"] = r["plan_code"]
            if not vals["group_no"]:   # يرث العمل الرئيسي من الطلب
                vals["group_no"] = r["group_no"]
        vals["group_no"] = vals["group_no"] or None
        no = _next_number(conn, doc_type, exec_dept, _as_date(doc_date))
        # نوع الصيانة يحدده التخطيط: البطاقة الصادرة من الإنتاج تبقى «غير مصنفة»
        cat_set = 1 if (doc_type == "WO" or actor == "PLN") else 0
        cols = ["doc_no", "doc_type", "doc_date", "exec_dept", "description",
                "stock_checked", "cat_set"] + JOB_FIELDS + ["notes"]
        desc_final = description.strip()
        if vals.get("plan_code") and vals["plan_code"] not in desc_final:
            desc_final = f"{vals['plan_code']} — {desc_final}"
        row = [no, doc_type, _iso(doc_date), exec_dept, desc_final,
               stock_checked, cat_set] + [vals[k] for k in JOB_FIELDS] + [notes]
        conn.execute(
            f"INSERT INTO jobs({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
            row)
        _upsert_equipment(conn, tag, name, loc, vals["cost_center"])
        if vals["wr_no"]:
            conn.execute(
                "UPDATE work_requests SET status=CASE WHEN status IN ('NEW','STUDY')"
                " THEN 'CONVERTED' ELSE status END, linked_wo=COALESCE(linked_wo,?),"
                " reviewed_at=COALESCE(reviewed_at,?),"
                " exec_dept=CASE WHEN exec_dept='' THEN ? ELSE exec_dept END WHERE doc_no=?",
                (no, _stamp(), exec_dept, vals["wr_no"]))
            log_event(conn, vals["wr_no"], "WR_CONVERTED", actor or "PLN", no)
            if doc_type == "WO":
                log_event(conn, no, "WO_ISSUED", actor or "PLN",
                          f"Regarding {vals['wr_no']}")
        else:
            log_event(conn, no, f"{doc_type}_ISSUED",
                      actor or vals["requesting_dept"] or "PLN")
    return no


def set_job_category(doc_no, category, actor=None):
    """تصنيف نوع الصيانة (CM/PM/PD) — من صلاحية التخطيط والبرمجة فقط."""
    _require_daily_workday_type(_today(), actor, "classifying Work Orders")
    if actor != "PLN":
        raise ValueError("Only Planning can classify Work Orders")
    if category not in CATEGORY:
        raise ValueError("Invalid maintenance category")
    with tx() as conn:
        job = conn.execute(
            "SELECT doc_type, category, cat_set, accepted_date, auto_closed_at FROM jobs WHERE doc_no=?",
            (doc_no,)).fetchone()
        if not job:
            raise ValueError("Document does not exist")
        if job["doc_type"] != "WO":
            raise ValueError("Maintenance category classification applies to Work Orders only")
        if job["accepted_date"] or job["auto_closed_at"]:
            raise ValueError("Work Order is finally closed; its classification cannot be changed")
        old_category = CATEGORY.get(job["category"], job["category"]) if job["cat_set"] else "Unclassified"
        if job["cat_set"] and job["category"] == category:
            return
        conn.execute("UPDATE jobs SET category=?, cat_set=1 WHERE doc_no=?", (category, doc_no))
        log_event(conn, doc_no, "JOB_CLASSIFIED", actor, CATEGORY[category],
                  field="Maintenance category", old_value=old_category,
                  new_value=CATEGORY[category])


def unclassified_jobs():
    rows = query("SELECT * FROM jobs WHERE doc_type='WO' AND cat_set=0 ORDER BY doc_date, doc_no")
    for r in rows:
        r["equip"] = equipment_label(r["tag_no"], r["equipment_name"], r["location"])
    return rows


def get_job(doc_no):
    r = query("SELECT * FROM jobs WHERE doc_no=?", (doc_no,))
    return r[0] if r else None


def confirm_work_order_materials(doc_no, available, reason=None, actor=None, category=None):
    """Record execution readiness (legacy function name retained for compatibility)."""
    _require_daily_workday_type(_today(), actor, "confirming Work Order execution readiness")
    reason = (reason or "").strip()
    category = (category or "Materials / Spare Parts").strip()
    if category not in EXECUTION_READINESS_CATEGORIES:
        raise ValueError("Select a valid execution-readiness category")
    if not available and not reason:
        raise ValueError("A reason with details is required to explain why the Work Order is not ready")
    with tx() as conn:
        job = conn.execute("SELECT * FROM jobs WHERE doc_no=?", (doc_no,)).fetchone()
        if not job:
            raise ValueError("Work Order does not exist")
        if job["doc_type"] != "WO":
            raise ValueError("Execution readiness confirmation applies to Work Orders only")
        if not actor or actor != job["exec_dept"]:
            raise ValueError("Only the assigned maintenance department can confirm execution readiness")
        if job["accepted_date"] or job["auto_closed_at"] or job["status"] == "C":
            raise ValueError("Completed or finally accepted Work Orders cannot be modified")
        old_status = job["status"]
        old_stock_checked = int(job["stock_checked"] or 0)
        who = actor
        if available:
            if old_stock_checked and old_status == "O":
                return
            on_date = _today().isoformat()
            conn.execute(
                "UPDATE jobs SET stock_checked=1,status='O',start_date=COALESCE(start_date,?),"
                " remarks=NULL, updated_at=datetime('now') WHERE doc_no=?",
                (on_date, doc_no),
            )
            log_event(
                conn, doc_no, "WO_MATERIALS_AVAILABLE", who,
                "Execution readiness confirmed: " + category,
                field="Execution readiness: " + category,
                old_value="Not ready" if not old_stock_checked else "Pending",
                new_value="Ready",
            )
            if old_status != "O":
                log_event(conn, doc_no, "JOB_STATUS", who, "Execution readiness confirmed — execution started",
                          field="Status", old_value=old_status, new_value="O")
                log_event(conn, doc_no, "JOB_STARTED", who, "Execution readiness confirmed — execution started",
                          field="Status", old_value=old_status, new_value="O")
        else:
            conn.execute(
                "UPDATE jobs SET stock_checked=0,status='P',remarks=?,"
                " updated_at=datetime('now') WHERE doc_no=?",
                (reason, doc_no),
            )
            if old_status != "P" or old_stock_checked:
                log_event(conn, doc_no, "JOB_STATUS", who, reason,
                          field="Status", old_value=old_status, new_value="P")
            log_event(conn, doc_no, "JOB_PENDING", who, reason,
                      field="Execution readiness: " + category,
                      old_value="Ready" if old_stock_checked else old_status,
                      new_value="Pending — execution not ready")


def set_stock_checked(doc_no, flag, actor=None):
    """Legacy compatibility for existing integrations; the UI uses the combined decision."""
    _require_daily_workday_type(_today(), actor, "performing the preliminary stock check")
    with tx() as conn:
        job = conn.execute("SELECT * FROM jobs WHERE doc_no=?", (doc_no,)).fetchone()
        if not job:
            raise ValueError("Document does not exist")
        if job["doc_type"] != "WO":
            raise ValueError("Stock confirmation applies to Work Orders only")
        if not actor or actor != job["exec_dept"]:
            raise ValueError("Only the assigned maintenance department can update the stock check")
        if job["accepted_date"] or job["auto_closed_at"] or job["status"] == "C":
            raise ValueError("Completed or finally accepted Work Orders cannot be modified")
        new_flag = 1 if flag else 0
        old_flag = int(job["stock_checked"] or 0)
        if new_flag == old_flag:
            return
        conn.execute("UPDATE jobs SET stock_checked=?, updated_at=datetime('now') "
                     "WHERE doc_no=?", (new_flag, doc_no))
        log_event(conn, doc_no, "WO_INSPECTED" if new_flag else "WO_STOCK_CHECK_REVOKED",
                  actor, "Legacy stock-check flag updated",
                  field="Theoretical stock check", old_value=old_flag, new_value=new_flag)


def set_job_status(doc_no, new_status, progress=None, remarks=None, on_date=None,
                   actor=None):
    if new_status not in STATUS:
        raise ValueError("Invalid status")
    if progress is not None and not 0 <= int(progress) <= 100:
        raise ValueError("Progress must be between 0 and 100")
    on_date = _iso(on_date or date.today())
    _require_daily_workday_type(on_date, actor, "updating Work Order status or progress")
    with tx() as conn:
        job = conn.execute("SELECT * FROM jobs WHERE doc_no=?", (doc_no,)).fetchone()
        if not job:
            raise ValueError("Document does not exist")
        if job["doc_type"] == "JC":
            raise ValueError("Job Cards do not use status or progress updates; Production closes the card with an outcome note")
        if not actor or actor != job["exec_dept"]:
            raise ValueError("Only the assigned maintenance department can update this Work Order")
        if job["status"] == "C" and (job["accepted_date"] or job["auto_closed_at"]):
            raise ValueError("Work Order is finally closed; its status cannot be changed or reopened")
        if job["doc_type"] == "JC" and on_date != job["doc_date"]:
            raise ValueError("A Job Card can only be updated on its issue date. Close it and raise a Work Request if more work is needed.")
        old = job["status"]
        reason = (remarks or "").strip()
        if new_status == "P" and not reason:
            raise ValueError("Enter a reason when a Work Order is set to Pending")
        if new_status == "C":
            hours_row = conn.execute(
                "SELECT COALESCE(SUM(spv_hours+tech_hours+ot_hours+cont_hours),0) AS total "
                "FROM labor_log WHERE job_no=? AND work_date=?", (doc_no, on_date)).fetchone()
            if not float(hours_row["total"] or 0) and not reason:
                raise ValueError("Enter a reason when completing a Work Order without recorded work hours on the completion date")
        if new_status == "O" and job["doc_type"] == "WO" and not job["stock_checked"]:
            raise ValueError("Execution cannot start before confirming execution readiness")
        start = job["start_date"] or (on_date if new_status in ("O", "C") else None)
        end = on_date if new_status == "C" else None
        if new_status == "C":
            prog = 100
        elif progress is not None:
            prog = int(progress)
        else:
            prog = job["progress"] or 0
        reopen = 1 if (old == "C" and new_status != "C") else 0
        if reopen:
            completed_on = (job["completed_at"] or job["end_date"] or "")[:10]
            today = NOW_FN().date().isoformat()
            if completed_on != today:
                raise ValueError(
                    "Maintenance can only reopen a completed Work Order on the day it was completed; "
                    "after that, the requesting department must return it"
                )
            if not reason:
                raise ValueError("Enter a reason when reopening a completed Work Order")
        completed_at = (NOW_FN().isoformat(timespec="seconds")
                        if new_status == "C" and old != "C" else job["completed_at"])
        if reopen:
            completed_at = None
        conn.execute(
            "UPDATE jobs SET status=?, start_date=?, end_date=?, completed_at=?, progress=?,"
            " remarks=CASE WHEN ?='O' AND status='P' THEN NULL ELSE COALESCE(?,remarks) END,"
            " accepted_date=CASE WHEN ?=1 THEN NULL ELSE accepted_date END,"
            " accepted_by=CASE WHEN ?=1 THEN NULL ELSE accepted_by END,"
            " updated_at=datetime('now') WHERE doc_no=?",
            (new_status, start, end, completed_at, prog, new_status, remarks, reopen, reopen, doc_no))
        who = actor or job["exec_dept"]
        old_remarks = job["remarks"] or ""
        remarks_changed = remarks is not None and reason != old_remarks
        if new_status != old:
            log_event(conn, doc_no, "JOB_STATUS", who, reason or f"{old} → {new_status}",
                      field="Status", old_value=old, new_value=new_status)
        if prog != (job["progress"] or 0):
            log_event(conn, doc_no, "JOB_PROGRESS", who, f"{prog}%",
                      field="Progress %", old_value=job["progress"] or 0, new_value=prog)
        if new_status == "C" and old != "C":
            log_event(conn, doc_no, "JOB_COMPLETED", who, reason or None,
                      field="Status", old_value=old, new_value=new_status)
        elif new_status == "P" and (old != "P" or remarks_changed):
            log_event(conn, doc_no, "JOB_PENDING", who, reason,
                      field="Status" if old != new_status else "Pending reason",
                      old_value=old if old != new_status else old_remarks,
                      new_value=new_status if old != new_status else reason)
        elif new_status == "O" and old != "O":
            if old == "C":
                log_event(conn, doc_no, "JOB_REOPENED", who, reason or None,
                          field="Status", old_value=old, new_value=new_status)
            else:
                # Starting from a newly issued or Pending WO is a start, not a reopen.
                # The previous Pending reason remains in JOB_PENDING history.
                start_note = reason or f"{prog}%"
                log_event(conn, doc_no, "JOB_STARTED", who, start_note,
                          field="Status", old_value=old, new_value=new_status)
        # A reason entered as part of a status transition belongs to that transition.
        # Otherwise, record an independent remarks edit (including clearing the field).
        reason_recorded_with_transition = (
            (new_status != old and bool(reason))
            or (new_status == "P" and bool(reason))
        )
        if remarks_changed and not reason_recorded_with_transition:
            log_event(conn, doc_no, "JOB_REMARKS_UPDATED", who,
                      reason or "Remarks cleared", field="Remarks",
                      old_value=old_remarks, new_value=reason)


def accept_job(doc_no, actor=None, accept=True, note=None):
    """تأكيد الجهة الطالبة لاستلام العمل المكتمل (إغلاق) أو إعادته للصيانة."""
    _require_daily_workday_type(_today(), actor, "accepting or returning Work Orders")
    with tx() as conn:
        job = conn.execute("SELECT * FROM jobs WHERE doc_no=?", (doc_no,)).fetchone()
        if not job:
            raise ValueError("Document does not exist")
        if job["doc_type"] == "JC":
            raise ValueError("Job Cards are closed by the requesting Production department with an outcome note; requester acceptance does not apply")
        if job["accepted_date"] or job["auto_closed_at"]:
            raise ValueError("This job is already finally closed; it cannot be modified")
        if job["status"] != "C":
            raise ValueError("The job is not yet complete")
        inspection_linked = False
        for inspection_row in conn.execute(
            "SELECT reqs_json FROM inspection_reports WHERE reqs_json IS NOT NULL"
        ).fetchall():
            if any(
                req.get("doc_no") == doc_no
                for req in _parse_reqs(dict(inspection_row))
            ):
                inspection_linked = True
                break
        authorized_requester = (
            actor == "INSP" if inspection_linked else (
                actor == "PLN" if job["requesting_dept"] == "OTH"
                else actor == job["requesting_dept"]
            )
        )
        if not actor or not authorized_requester:
            raise ValueError(
                ("Only Inspection can accept or return a Work Order linked to an Inspection requirement"
                 if inspection_linked else
                 "Only the requesting department can accept or return this Work Order; "
                 "Planning may do so for external requests")
            )
        who = actor
        if accept:
            conn.execute("UPDATE jobs SET accepted_date=?, accepted_by=?,"
                         " updated_at=datetime('now') WHERE doc_no=?",
                         (NOW_FN().date().isoformat(), who, doc_no))
            log_event(conn, doc_no, "JOB_ACCEPTED", who, note)
        else:
            if not (note or "").strip():
                raise ValueError("Enter a reason for returning the job to Maintenance")
            conn.execute("UPDATE jobs SET status='O', end_date=NULL, completed_at=NULL,"
                         " progress=MIN(COALESCE(progress,0),90), accepted_date=NULL,"
                         " accepted_by=NULL, updated_at=datetime('now') WHERE doc_no=?",
                         (doc_no,))
            log_event(conn, doc_no, "JOB_RETURNED", who, note.strip())



def auto_close_unaccepted_jobs(now=None):
    """Deprecated no-op: completed Work Orders remain open until requester acceptance."""
    return 0


def _wr_has_child_documents(conn, doc_no):
    """Return True when any WO, SR or TIR exists in the WR document chain."""
    return bool(
        conn.execute("SELECT 1 FROM jobs WHERE wr_no=? LIMIT 1", (doc_no,)).fetchone()
        or conn.execute("SELECT 1 FROM service_requests WHERE wr_no=? LIMIT 1", (doc_no,)).fetchone()
        or conn.execute(
            "SELECT 1 FROM inspection_reports WHERE wr_no=? OR job_no IN "
            "(SELECT doc_no FROM jobs WHERE wr_no=?) LIMIT 1",
            (doc_no, doc_no),
        ).fetchone()
    )


def wr_review(doc_no, action, actor=None, reason=None):
    """Planning may study or return a new/studied, unconverted request for correction."""
    if actor == "PLN":
        _require_daily_workday_type(_today(), actor, "reviewing Work Requests")
    if is_wr_closed(doc_no):
        raise ValueError("Work Request is closed and cannot be reviewed or modified")
    with tx() as conn:
        w = conn.execute("SELECT * FROM work_requests WHERE doc_no=?", (doc_no,)).fetchone()
        if not w:
            raise ValueError("Request does not exist")
        if actor != "PLN":
            raise ValueError("Only Planning can review a Work Request")
        if action == "STUDY":
            if w["status"] != "NEW":
                raise ValueError("Only a new request can be moved to study")
            conn.execute("UPDATE work_requests SET status='STUDY', reviewed_at=COALESCE(reviewed_at,?) WHERE doc_no=?",
                         (_stamp(), doc_no))
            log_event(conn, doc_no, "WR_STUDY", actor)
        elif action in ("RETURN", "RETURN_FOR_CORRECTION"):
            if not (reason or "").strip():
                raise ValueError("Return reason is required")
            if _wr_has_child_documents(conn, doc_no):
                raise ValueError("A Work Request with issued supporting documents cannot be returned")
            if w["status"] not in ("NEW", "STUDY"):
                raise ValueError("Only a new or studied Work Request can be returned for correction")
            conn.execute(
                "UPDATE work_requests SET status='RETURNED', reject_reason=?, reviewed_at=? WHERE doc_no=?",
                (reason.strip(), _stamp(), doc_no),
            )
            log_event(conn, doc_no, "WR_RETURNED_FOR_CORRECTION", actor, reason.strip())
        elif action == "REJECT":
            raise ValueError("Rejection is no longer available. Return the new request for correction instead.")
        else:
            raise ValueError("Unknown action")


WR_EDITABLE_FIELDS = (
    "exec_dept", "tag_no", "equipment_name", "location", "description",
    "priority", "contact", "need", "cost_center", "materials",
    "special_equip", "notes", "requesting_entity", "legacy_no", "paper_request_date",
)


def update_returned_wr(doc_no, data, actor):
    """Requester edits a returned WR and resubmits it under the same document number."""
    if not isinstance(data, dict):
        raise ValueError("Request data is invalid")
    with tx() as conn:
        w = conn.execute("SELECT * FROM work_requests WHERE doc_no=?", (doc_no,)).fetchone()
        if not w:
            raise ValueError("Work Request does not exist")
        if actor != w["requesting_dept"]:
            raise ValueError("Only the original requesting department can edit this request")
        if w["status"] != "RETURNED":
            raise ValueError("Only a returned Work Request can be edited and resubmitted")
        if _wr_has_child_documents(conn, doc_no):
            raise ValueError("A request with issued supporting documents cannot be edited here")
        values = {}
        for field in WR_EDITABLE_FIELDS:
            if field in data:
                values[field] = data[field]
        description = _clean(values.get("description", w["description"]))
        if not description:
            raise ValueError("Description is required")
        exec_dept = values.get("exec_dept", w["exec_dept"])
        if exec_dept and exec_dept not in dept_codes("MAINTENANCE"):
            raise ValueError("Executing department must be M, E, or I")
        tag, name, loc = validate_equipment(
            values.get("tag_no", w["tag_no"]),
            values.get("equipment_name", w["equipment_name"]),
            values.get("location", w["location"]),
        )
        values.update(tag_no=tag or None, equipment_name=name, location=loc)
        values["description"] = description
        if w["requesting_dept"] == "OTH":
            values["requesting_entity"] = _clean(values.get("requesting_entity", w["requesting_entity"])) or None
            values["legacy_no"] = _clean(values.get("legacy_no", w["legacy_no"])) or None
            if not values["requesting_entity"] or not values["legacy_no"]:
                raise ValueError("External entity name and paper request number are required")
            paper_date = values.get("paper_request_date", w["paper_request_date"])
            if not paper_date:
                raise ValueError("External paper request date is required")
            try:
                values["paper_request_date"] = _iso(_as_date(paper_date))
            except (TypeError, ValueError):
                raise ValueError("Paper request date must be a valid date") from None
        else:
            values.pop("requesting_entity", None)
            values.pop("legacy_no", None)
            values.pop("paper_request_date", None)
        assignments = ", ".join(f"{field}=?" for field in values)
        if assignments:
            conn.execute(
                f"UPDATE work_requests SET {assignments}, status='NEW', reviewed_at=NULL, reject_reason=NULL WHERE doc_no=?",
                tuple(values.values()) + (doc_no,),
            )
        log_event(conn, doc_no, "WR_RESUBMITTED", actor,
                  "Returned Work Request edited and resubmitted")
    return doc_no


def cancel_returned_wr(doc_no, actor, reason):
    """Original requester may cancel only a returned, unconverted Work Request."""
    if not (reason or "").strip():
        raise ValueError("Cancellation reason is required")
    with tx() as conn:
        w = conn.execute("SELECT * FROM work_requests WHERE doc_no=?", (doc_no,)).fetchone()
        if not w:
            raise ValueError("Work Request does not exist")
        if actor != w["requesting_dept"]:
            raise ValueError("Only the original requesting department can cancel this request")
        if w["status"] != "RETURNED":
            raise ValueError("Only a returned Work Request can be cancelled")
        if _wr_has_child_documents(conn, doc_no):
            raise ValueError("A request with issued supporting documents cannot be cancelled")
        conn.execute(
            "UPDATE work_requests SET status='CANCELLED', reject_reason=? WHERE doc_no=?",
            (reason.strip(), doc_no),
        )
        # Release only the active document pointer. The cancelled WR and its
        # permanent plan_code remain intact in the document history.
        conn.execute("UPDATE plan_items SET wr_no=NULL WHERE wr_no=?", (doc_no,))
        log_event(conn, doc_no, "WR_CANCELLED", actor, reason.strip())


# القيمة الافتراضية محفوظة للتوافق؛ القيمة الفعلية تُقرأ دائماً من Report Settings.
TECH_HOURS_PER_DAY = 5


def _shift_hours_per_day():
    """ساعات الفني اليومية من الإعدادات؛ نفس المصدر المستخدم في التقارير الشهرية."""
    return float(get_setting("shift_hours"))


def _is_normal_working_day(conn, work_date):
    """Only an explicitly classified NORMAL date carries ordinary work capacity."""
    row = conn.execute(
        "SELECT day_type FROM daily_workday_types WHERE work_date=?",
        (_iso(work_date),),
    ).fetchone()
    return bool(row and row["day_type"] == "NORMAL")


def _validate_daily_tech_hours(conn, job_no, work_date, new_tech_hours,
                               replacing=False):
    """يتحقق من مجموع ساعات الفنيين العادية مقابل حضور فنيي القسم في اليوم."""
    job = conn.execute("SELECT exec_dept FROM jobs WHERE doc_no=?", (job_no,)).fetchone()
    if not job:
        raise ValueError("Document does not exist")
    dept = job["exec_dept"]
    day = _iso(work_date)
    if not _is_normal_working_day(conn, work_date):
        return

    totals = conn.execute(
        """SELECT COALESCE(SUM(l.tech_hours), 0) AS used,
                  COALESCE(SUM(CASE WHEN l.job_no=? THEN l.tech_hours ELSE 0 END), 0) AS current_job
           FROM labor_log l
           JOIN jobs j ON j.doc_no=l.job_no
           WHERE j.exec_dept=? AND l.work_date=?""",
        (job_no, dept, day)).fetchone()
    used = float(totals["used"] or 0)
    if replacing:
        used -= float(totals["current_job"] or 0)
    proposed = used + float(new_tech_hours or 0)

    manpower = conn.execute(
        "SELECT technicians, rent FROM manpower_daily WHERE report_date=? AND dept=?",
        (day, dept)).fetchone()
    if not manpower:
        if proposed > 0:
            raise ValueError(
                f"Daily manpower has not been entered for {dept} on {day}. "
                "Save the attendance record before recording regular technician hours."
            )
        capacity = 0
    else:
        shift_hours = _shift_hours_per_day()
        own_technicians = int(manpower["technicians"] or 0)
        rent_technicians = int(manpower["rent"] or 0)
        capacity = (own_technicians + rent_technicians) * shift_hours

    if proposed > capacity:
        raise ValueError(
            f"Regular technician hours exceed daily capacity for {dept} on {day}: "
            f"{proposed:g} h recorded / {capacity:g} h available "
            f"({(int(manpower['technicians'] or 0) + int(manpower['rent'] or 0)) if manpower else 0} technicians, "
            f"{_shift_hours_per_day():g} h)."
        )


def _validate_daily_contract_hours(conn, job_no, work_date, new_cont_hours,
                                   replacing=False):
    """Validate contractor hours against the daily contractor headcount."""
    job = conn.execute("SELECT exec_dept FROM jobs WHERE doc_no=?", (job_no,)).fetchone()
    if not job:
        raise ValueError("Document does not exist")
    dept = job["exec_dept"]
    day = _iso(work_date)
    if not _is_normal_working_day(conn, work_date):
        return
    totals = conn.execute(
        """SELECT COALESCE(SUM(l.cont_hours), 0) AS used,
                  COALESCE(SUM(CASE WHEN l.job_no=? THEN l.cont_hours ELSE 0 END), 0) AS current_job
           FROM labor_log l JOIN jobs j ON j.doc_no=l.job_no
           WHERE j.exec_dept=? AND l.work_date=?""",
        (job_no, dept, day)).fetchone()
    used = float(totals["used"] or 0)
    if replacing:
        used -= float(totals["current_job"] or 0)
    proposed = used + float(new_cont_hours or 0)
    manpower = conn.execute(
        "SELECT contract FROM manpower_daily WHERE report_date=? AND dept=?",
        (day, dept)).fetchone()
    contractors = int(manpower["contract"] or 0) if manpower else 0
    capacity = contractors * _shift_hours_per_day()
    if proposed > capacity:
        raise ValueError(
            f"Contractor hours exceed daily capacity for {dept} on {day}: "
            f"{proposed:g} h recorded / {capacity:g} h available "
            f"({contractors} contractors × {_shift_hours_per_day():g} h). "
            "Save the contractor attendance before recording contractor hours."
        )


def _validate_daily_supervisor_hours(conn, job_no, work_date, new_spv_hours,
                                        replacing=False):
    """Validate supervisor hours against the department's configured daily limit."""
    job = conn.execute("SELECT exec_dept FROM jobs WHERE doc_no=?", (job_no,)).fetchone()
    if not job:
        raise ValueError("Document does not exist")
    dept = job["exec_dept"]
    day = _iso(work_date)
    if not _is_normal_working_day(conn, work_date):
        return
    totals = conn.execute(
        """SELECT COALESCE(SUM(l.spv_hours), 0) AS used,
                  COALESCE(SUM(CASE WHEN l.job_no=? THEN l.spv_hours ELSE 0 END), 0) AS current_job
           FROM labor_log l JOIN jobs j ON j.doc_no=l.job_no
           WHERE j.exec_dept=? AND l.work_date=?""",
        (job_no, dept, day)).fetchone()
    used = float(totals["used"] or 0)
    if replacing:
        used -= float(totals["current_job"] or 0)
    manpower = conn.execute(
        "SELECT supervisors FROM manpower_daily WHERE report_date=? AND dept=?",
        (day, dept)).fetchone()
    supervisors = int(manpower["supervisors"] or 0) if manpower else 0
    # A supervisor's standard workday is the same as a technician's. SPV hours
    # are technical participation and cannot exceed the regular shift capacity.
    supervisor_daily_limit = _shift_hours_per_day()
    supervisor_limit = supervisors * supervisor_daily_limit
    proposed = used + float(new_spv_hours or 0)
    if proposed > supervisor_limit:
        raise ValueError(
            f"Supervisor hours exceed the daily limit for {dept} on {day}: "
            f"{proposed:g} h recorded / {supervisor_limit:g} h available "
            f"({supervisors} supervisors × {supervisor_daily_limit:g} h standard shift). "
            "Save the supervisor attendance before recording supervisor hours."
        )


def get_daily_labor_capacity(report_date, dept):
    """Available and consumed daily hours for technicians, contractors and supervisors."""
    day = _iso(report_date)
    manpower = query(
        "SELECT technicians, rent, contract, supervisors FROM manpower_daily WHERE report_date=? AND dept=?",
        (day, dept))
    mp = manpower[0] if manpower else {}
    own_technicians = int(mp.get("technicians") or 0)
    rent_technicians = int(mp.get("rent") or 0)
    technicians = own_technicians + rent_technicians
    contractors = int(mp.get("contract") or 0)
    supervisors = int(mp.get("supervisors") or 0)
    used = query(
        """SELECT COALESCE(SUM(l.tech_hours), 0) AS tech_used,
                  COALESCE(SUM(l.cont_hours), 0) AS contractor_used,
                  COALESCE(SUM(l.spv_hours), 0) AS supervisor_used
           FROM labor_log l JOIN jobs j ON j.doc_no=l.job_no
           WHERE j.exec_dept=? AND l.work_date=?""", (dept, day))
    totals = used[0] if used else {}
    shift = _shift_hours_per_day()
    tech_capacity = technicians * shift
    contractor_capacity = contractors * shift
    supervisor_capacity = supervisors * shift
    supervisor_min_admin_hours = float(get_setting("supervisor_admin_min_hours"))
    supervisor_admin_target = supervisors * supervisor_min_admin_hours
    tech_used = float(totals.get("tech_used") or 0)
    contractor_used = float(totals.get("contractor_used") or 0)
    supervisor_used = float(totals.get("supervisor_used") or 0)
    day_type = get_daily_workday_type(report_date)
    normal_day = bool(day_type and day_type["day_type"] == "NORMAL")
    non_working = bool(day_type and day_type["day_type"] == "NON_WORKING")
    # No classification is treated like a non-working day for ordinary capacity.
    if not normal_day:
        tech_capacity = 0.0
        contractor_capacity = 0.0
        supervisor_capacity = 0.0
    supervisor_admin_hours = max(0.0, supervisor_capacity - supervisor_used)
    supervisor_admin_status = None
    if normal_day:
        if not manpower:
            supervisor_admin_status = "INCOMPLETE"
        elif supervisor_admin_hours >= supervisor_admin_target:
            supervisor_admin_status = "MET"
        else:
            supervisor_admin_status = "BELOW_MINIMUM"
    return {
        "day_type": day_type["day_type"] if day_type else None,
        "is_non_working_day": non_working,
        # Manpower is required and reconciled every day, regardless of calendar type.
        "attendance_required": True,
        "has_manpower": bool(manpower), "shift_hours": shift,
        "technicians": technicians, "own_technicians": own_technicians,
        "rent_technicians": rent_technicians, "capacity": tech_capacity,
        "used": tech_used, "remaining": tech_capacity - tech_used,
        "contractors": contractors, "contractor_capacity": contractor_capacity,
        "contractor_used": contractor_used,
        "contractor_remaining": contractor_capacity - contractor_used,
        "supervisors": supervisors,
        "supervisor_capacity": supervisor_capacity,
        "supervisor_limit": supervisor_capacity,
        "supervisor_used": supervisor_used,
        "supervisor_remaining": supervisor_capacity - supervisor_used,
        "supervisor_admin_hours": supervisor_admin_hours,
        "supervisor_admin_min_hours": supervisor_min_admin_hours,
        "supervisor_admin_target": supervisor_admin_target,
        "supervisor_admin_status": supervisor_admin_status,
    }


def add_labor(job_no, work_date, workers=0, spv_hours=0, tech_hours=0,
              ot_hours=0, cont_hours=0, note=None, actor=None, actor_dept=None):
    _require_daily_workday_type(work_date, actor_dept, "recording today's work hours")
    for v in (workers, spv_hours, tech_hours, ot_hours, cont_hours):
        if v is None or v < 0:
            raise ValueError("Values cannot be negative")
    with tx() as conn:
        job = conn.execute("SELECT doc_type, doc_date, exec_dept, status, accepted_date, auto_closed_at FROM jobs WHERE doc_no=?", (job_no,)).fetchone()
        if not job:
            raise ValueError("Document does not exist")
        if not actor_dept or actor_dept != job["exec_dept"]:
            raise ValueError("Only the assigned maintenance department can record work hours")
        if job["doc_type"] == "JC" and job["status"] == "C":
            raise ValueError("This Job Card is closed by Production; work hours can no longer be changed")
        if job["accepted_date"] or job["auto_closed_at"]:
            raise ValueError("Work Order is finally closed; hours cannot be recorded")
        if job["doc_type"] == "JC" and _iso(work_date) != job["doc_date"]:
            raise ValueError("A Job Card is valid for its issue date only. Raise a Work Request if execution must continue on another day.")
        if job["doc_type"] == "JC" and float(cont_hours or 0) > 0:
            raise ValueError("Contractor hours cannot be recorded against a Job Card. Raise a Work Request for a Work Order and Service Request.")
        day_type = conn.execute(
            "SELECT day_type FROM daily_workday_types WHERE work_date=?",
            (_iso(work_date),),
        ).fetchone()
        if not day_type and any(float(value or 0) > 0 for value in
                                (workers, spv_hours, tech_hours, ot_hours, cont_hours)):
            raise ValueError(
                "No work can be recorded for an unclassified date. The administrator must "
                "review and classify the day first."
            )
        _validate_daily_tech_hours(conn, job_no, work_date, tech_hours, replacing=True)
        _validate_daily_contract_hours(conn, job_no, work_date, cont_hours, replacing=True)
        _validate_daily_supervisor_hours(conn, job_no, work_date, spv_hours, replacing=True)
        # One daily labor row exists per job/date. Treat a changed resubmission as
        # an update, and do not create another event when the saved values are identical.
        day = _iso(work_date)
        previous = conn.execute(
            "SELECT workers,spv_hours,tech_hours,ot_hours,cont_hours,note "
            "FROM labor_log WHERE job_no=? AND work_date=?", (job_no, day)).fetchone()
        new_values = (int(workers), float(spv_hours or 0), float(tech_hours or 0),
                      float(ot_hours or 0), float(cont_hours or 0), note or None)
        old_values = ((int(previous["workers"] or 0), float(previous["spv_hours"] or 0),
                       float(previous["tech_hours"] or 0), float(previous["ot_hours"] or 0),
                       float(previous["cont_hours"] or 0), previous["note"])
                      if previous else None)
        if old_values == new_values:
            return
        conn.execute("DELETE FROM labor_log WHERE job_no=? AND work_date=?",
                     (job_no, day))
        conn.execute(
            "INSERT INTO labor_log(job_no,work_date,workers,spv_hours,tech_hours,"
            "ot_hours,cont_hours,note) VALUES(?,?,?,?,?,?,?,?)",
            (job_no, day, *new_values))
        def labor_summary(values):
            return (f"workers {values[0]}; supervisor {values[1]:g} h; "
                    f"technicians {values[2]:g} h; overtime {values[3]:g} h; "
                    f"contractors {values[4]:g} h"
                    + (f"; note: {values[5]}" if values[5] else ""))
        event = "LABOR_RECORDED" if old_values is None else "LABOR_UPDATED"
        old_summary = "No previous entry" if old_values is None else labor_summary(old_values)
        new_summary = labor_summary(new_values)
        log_event(conn, job_no, event, actor, f"Date {day}; {old_summary} → {new_summary}",
                  field="Daily labor", old_value=old_summary, new_value=new_summary)


def set_daily_labor(job_no, work_date, workers=0, spv_hours=0, tech_hours=0,
                    ot_hours=0, cont_hours=0, actor=None, actor_dept=None):
    """يحفظ ساعات يوم واحد لعمل واحد: يستبدل ما سُجّل لنفس العمل والتاريخ
    (وإذا كانت كل القيم صفراً يحذف السجل)."""
    vals = (workers, spv_hours, tech_hours, ot_hours, cont_hours)
    if any(v is None or v < 0 for v in vals):
        raise ValueError("Values cannot be negative")
    with tx() as conn:
        job = conn.execute("SELECT doc_type, doc_date, exec_dept, status, accepted_date, auto_closed_at FROM jobs WHERE doc_no=?", (job_no,)).fetchone()
        if not job:
            raise ValueError("Document does not exist")
        if not actor_dept or actor_dept != job["exec_dept"]:
            raise ValueError("Only the assigned maintenance department can modify work hours")
        if job["doc_type"] == "JC" and job["status"] == "C":
            raise ValueError("This Job Card is closed by Production; work hours can no longer be changed")
        if job["accepted_date"] or job["auto_closed_at"]:
            raise ValueError("Work Order is finally closed; its hours cannot be modified")
        if job["doc_type"] == "JC" and _iso(work_date) != job["doc_date"]:
            raise ValueError("A Job Card is valid for its issue date only. Raise a Work Request if execution must continue on another day.")
        if job["doc_type"] == "JC" and float(cont_hours or 0) > 0:
            raise ValueError("Contractor hours cannot be recorded against a Job Card. Raise a Work Request for a Work Order and Service Request.")
        day = _iso(work_date)
        _require_daily_workday_type(work_date, actor_dept, "recording today's work hours")
        day_type = get_daily_workday_type(work_date)
        normal_day = bool(day_type and day_type["day_type"] == "NORMAL")
        if not day_type and any(float(value or 0) > 0 for value in vals):
            raise ValueError(
                "No work can be recorded for an unclassified date. The administrator must "
                "review and classify the day first."
            )
        if normal_day:
            _validate_daily_tech_hours(conn, job_no, work_date, tech_hours, replacing=True)
            _validate_daily_contract_hours(conn, job_no, work_date, cont_hours, replacing=True)
            _validate_daily_supervisor_hours(conn, job_no, work_date, spv_hours, replacing=True)
        previous = conn.execute(
            "SELECT workers,spv_hours,tech_hours,ot_hours,cont_hours,note FROM labor_log "
            "WHERE job_no=? AND work_date=?", (job_no, day)).fetchone()
        old_values = ((int(previous["workers"] or 0), float(previous["spv_hours"] or 0),
                       float(previous["tech_hours"] or 0), float(previous["ot_hours"] or 0),
                       float(previous["cont_hours"] or 0), previous["note"])
                      if previous else None)
        has_new_entry = any(v > 0 for v in vals)
        new_values = (int(workers), float(spv_hours or 0), float(tech_hours or 0),
                      float(ot_hours or 0), float(cont_hours or 0),
                      previous["note"] if previous else None)
        if old_values == (new_values if has_new_entry else None):
            return
        if not previous and not has_new_entry:
            return

        conn.execute("DELETE FROM labor_log WHERE job_no=? AND work_date=?", (job_no, day))
        if has_new_entry:
            conn.execute(
                "INSERT INTO labor_log(job_no,work_date,workers,spv_hours,tech_hours,"
                "ot_hours,cont_hours,note) VALUES(?,?,?,?,?,?,?,?)",
                (job_no, day, *new_values))

        def labor_summary(values):
            if values is None:
                return "No previous entry"
            return (f"workers={values[0]}, supervisor={values[1]:g}h, "
                    f"technicians={values[2]:g}h, overtime={values[3]:g}h, "
                    f"contractors={values[4]:g}h"
                    + (f"; note: {values[5]}" if values[5] else ""))

        old_summary = labor_summary(old_values)
        new_summary = labor_summary(new_values) if has_new_entry else "Entry removed"
        event = ("LABOR_RECORDED" if old_values is None else
                 "LABOR_UPDATED" if has_new_entry else "LABOR_REMOVED")
        log_event(conn, job_no, event, actor,
                  f"Date {day}; {old_summary} → {new_summary}",
                  field="Daily labor", old_value=old_summary, new_value=new_summary)


def add_spare(job_no, stock_no, description, unit, qty, returned=0, actor=None, actor_dept=None):
    _require_daily_workday_type(_today(), actor_dept, "recording spare-part usage")
    with tx() as conn:
        job = conn.execute("SELECT doc_type, exec_dept, accepted_date, auto_closed_at FROM jobs WHERE doc_no=?", (job_no,)).fetchone()
        if not job:
            raise ValueError("Document does not exist")
        if job["doc_type"] == "JC":
            raise ValueError("Spare parts cannot be recorded against a Job Card. Production must issue a separate Work Request for additional scope.")
        if not actor_dept or actor_dept != job["exec_dept"]:
            raise ValueError("Only the assigned maintenance department can record spare parts")
        if job["accepted_date"] or job["auto_closed_at"]:
            raise ValueError("Work Order is finally closed; spare parts cannot be added")
        conn.execute(
            "INSERT INTO spare_parts(job_no,stock_no,description,unit,qty,returned)"
            " VALUES(?,?,?,?,?,?)",
            (job_no, stock_no, description, unit, qty, returned))
        spare_summary = (f"Part: {description}; Stock No.: {stock_no or '—'}; "
                         f"Issued: {qty:g} {unit or ''}; Returned: {returned:g} {unit or ''}")
        log_event(conn, job_no, "SPARE_ADDED", actor, spare_summary,
                  field="Spare part", new_value=spare_summary)


# ----------------------------------------------------------------------------
# طلبات الخدمة SR  (الرقم: SR-PLN-yy-nnn لأن التخطيط هو الجهة المصدرة/المنفذة)
# ----------------------------------------------------------------------------
def _executor_name(conn, name):
    """يُرجع الاسم المعتمد للجهة المنفذة؛ وإن لم تكن في القائمة تُضاف في آخرها."""
    name = " ".join((name or "").split())
    if not name:
        raise ValueError("Executing party is required — select one from the list or add a new party")
    if len(name) > 80:
        raise ValueError("Executing party name is too long (maximum 80 characters)")
    row = conn.execute("SELECT name FROM executors WHERE name=?", (name,)).fetchone()
    if row:
        return row["name"]
    conn.execute("INSERT INTO executors(name) VALUES(?)", (name,))
    return name



def _master_clean(value):
    value = " ".join((value or "").split())
    if not value:
        raise ValueError("Master data value is required")
    if len(value) > 120:
        raise ValueError("Master data value is too long (maximum 120 characters)")
    return value


def list_master_data(category=None, include_inactive=False):
    allowed = {"LOCATION", "EQUIPMENT_NAME", "TAG", "EXECUTOR"}
    if category is not None and category not in allowed:
        raise ValueError("Invalid master data category")
    sql = "SELECT * FROM master_data WHERE 1=1"
    args = []
    if category:
        sql += " AND category=?"
        args.append(category)
    if not include_inactive:
        sql += " AND active=1"
    sql += " ORDER BY category,value COLLATE NOCASE"
    return query(sql, tuple(args))


def add_master_data(category, value, actor, dept):
    allowed = {"LOCATION", "EQUIPMENT_NAME", "TAG", "EXECUTOR"}
    if category not in allowed:
        raise ValueError("Invalid master data category")
    value = _master_clean(value)
    if dept not in dept_codes():
        raise ValueError("A valid department is required")
    actor = (actor or "").strip()
    if not actor:
        raise ValueError("Authenticated username is required")
    with tx() as conn:
        row = conn.execute("SELECT id,active FROM master_data WHERE category=? AND value=?",
                           (category, value)).fetchone()
        if row:
            if row["active"]:
                raise ValueError("This value already exists in the shared list")
            raise ValueError("This value is inactive; ask an administrator to reactivate it")
        cur = conn.execute(
            "INSERT INTO master_data(category,value,created_by,created_dept) VALUES(?,?,?,?)",
            (category, value, actor, dept))
        conn.execute(
            "INSERT INTO admin_audit_log(username,action,dept,old_value,new_value) VALUES(?,?,?,?,?)",
            (actor, "MASTER_DATA_ADDED", dept, None, f"{category}:{value}"))
        return cur.lastrowid


def admin_update_master_data(admin_token, record_id, value):
    value = _master_clean(value)
    with tx() as conn:
        admin = _admin_session_row(conn, admin_token)
        if not admin:
            raise PermissionError("A valid administrator session is required")
        row = conn.execute("SELECT category,value FROM master_data WHERE id=?", (int(record_id),)).fetchone()
        if not row:
            raise ValueError("Master data record does not exist")
        duplicate = conn.execute(
            "SELECT 1 FROM master_data WHERE category=? AND value=? AND id<>?",
            (row["category"], value, int(record_id))).fetchone()
        if duplicate:
            raise ValueError("Another record with this value already exists in the same category")
        if row["value"] != value:
            conn.execute("UPDATE master_data SET value=?,updated_by=?,updated_dept='ADMIN',updated_at=? WHERE id=?",
                         (value, admin["username"], NOW_FN().strftime("%Y-%m-%d %H:%M:%S"), int(record_id)))
            conn.execute(
                "INSERT INTO admin_audit_log(username,action,dept,old_value,new_value) VALUES(?,?,?,?,?)",
                (admin["username"], "MASTER_DATA_CORRECTED", "ADMIN",
                 f"{row['category']}:{row['value']}", f"{row['category']}:{value}"))


def admin_set_master_data_active(admin_token, record_id, active):
    with tx() as conn:
        admin = _admin_session_row(conn, admin_token)
        if not admin:
            raise PermissionError("A valid administrator session is required")
        row = conn.execute("SELECT category,value,active FROM master_data WHERE id=?", (int(record_id),)).fetchone()
        if not row:
            raise ValueError("Master data record does not exist")
        active = 1 if active else 0
        if int(row["active"]) != active:
            conn.execute("UPDATE master_data SET active=?,updated_by=?,updated_dept='ADMIN',updated_at=? WHERE id=?",
                         (active, admin["username"], NOW_FN().strftime("%Y-%m-%d %H:%M:%S"), int(record_id)))
            conn.execute(
                "INSERT INTO admin_audit_log(username,action,dept,old_value,new_value) VALUES(?,?,?,?,?)",
                (admin["username"], "MASTER_DATA_STATUS_CHANGED", "ADMIN",
                 f"{row['category']}:{row['value']}:{row['active']}",
                 f"{row['category']}:{row['value']}:{active}"))


def list_executors():
    """الجهات المنفذة بترتيب إضافتها (الجديدة في آخر القائمة)."""
    return [r["name"] for r in query("SELECT name FROM executors ORDER BY id")]


def executor_usage():
    """كل جهة وعدد طلبات الخدمة المسندة إليها وما فُتح منها."""
    use = {r["executor"]: r for r in query(
        "SELECT executor, COUNT(*) n, SUM(status!='C') open_n FROM service_requests"
        " WHERE executor IS NOT NULL GROUP BY executor")}
    return [{"id": i, "name": n, "total": (use.get(n) or {}).get("n", 0),
             "open": (use.get(n) or {}).get("open_n", 0) or 0}
            for i, n in enumerate(list_executors(), 1)]


def create_sr(doc_date, service_type, description, requesting_dept=None,
              job_no=None, tag_no=None, from_date=None, to_date=None,
              est_hours=None, category=None, contact=None, planning_note=None,
              legacy_no=None, equipment_name=None, location=None, actor=None,
              wr_no=None, executor=None, priority=None, notes=None):
    doc_date = _today()   # تاريخ الإصدار مثبّت على تاريخ اليوم ولا يُعدَّل
    if actor != "PLN":
        raise ValueError("Service Requests are issued by Planning only — submit a Work Request for Planning review")
    _require_daily_workday_type(doc_date, actor, "issuing Service Requests")
    if not wr_no:
        raise ValueError("Cannot issue a Service Request without a Work Request")
    if service_type not in SERVICE_TYPES:
        raise ValueError("Invalid service type")
    if job_no:
        linked_job = get_job(job_no)
        if not linked_job:
            raise ValueError("Linked Work Order or Job Card does not exist")
        if linked_job["doc_type"] == "JC":
            raise ValueError("A Service Request cannot be linked to a Job Card. Raise a Work Request and issue a Work Order instead.")
    if not (description or "").strip():
        raise ValueError("Description is required")
    if not _clean(executor):
        raise ValueError("Executing party is required — select one from the list or add a new party")
    with tx() as conn:
        executor = _executor_name(conn, executor)
        if wr_no:
            if is_wr_closed(wr_no):
                raise ValueError("Work Request is fully accepted and closed; no Service Request can be issued")
            w = conn.execute("SELECT status, plan_code, requesting_dept FROM work_requests"
                             " WHERE doc_no=?", (wr_no,)).fetchone()
            if not w:
                raise ValueError("Work Request does not exist")
            if w["status"] in ("REJECTED", "RETURNED", "CANCELLED"):
                raise ValueError("This Work Request is not eligible for a Service Request")
            # The original requester is authoritative; Planning selects the executing party separately.
            requesting_dept = w["requesting_dept"]
        code = w["plan_code"] if wr_no else None
        desc_final = description.strip()
        if code and code not in desc_final:
            desc_final = f"{code} — {desc_final}"
        no = _next_number(conn, "SR", "PLN", _as_date(doc_date))
        conn.execute(
            "INSERT INTO service_requests(doc_no,doc_date,requesting_dept,job_no,"
            "tag_no,equipment_name,location,service_type,description,from_date,to_date,"
            "est_hours,category,contact,planning_note,legacy_no,wr_no,plan_code,executor,priority,notes)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (no, _iso(doc_date), requesting_dept, job_no, _clean(tag_no) or None,
             _clean(equipment_name), _clean(location), service_type,
             desc_final, _iso(from_date), _iso(to_date), est_hours,
             category, contact, planning_note, legacy_no, wr_no or None, code, executor, priority, _clean(notes) or None))
        if wr_no:
            conn.execute("UPDATE work_requests SET status=CASE WHEN status IN ('NEW','STUDY')"
                         " THEN 'SERVICE' ELSE status END, linked_sr=COALESCE(linked_sr,?),"
                         " reviewed_at=COALESCE(reviewed_at,?) WHERE doc_no=?",
                         (no, _stamp(), wr_no))
            log_event(conn, wr_no, "WR_TO_SR", actor or "PLN", no)
        if _clean(tag_no) or (_clean(equipment_name) and _clean(location)):
            _upsert_equipment(conn, tag_no, equipment_name, location)
        log_event(conn, no, "SR_ISSUED", actor or "PLN",
                  SERVICE_TYPES[service_type] + f" — {executor}"
                  + (f" — {job_no}" if job_no else ""))
    return no


def set_sr_status(doc_no, status, remarks=None, actor=None, progress=None, delay_evaluation=None):
    if actor == "PLN":
        _require_daily_workday_type(_today(), actor, "updating Service Requests")
    if status not in STATUS:
        raise ValueError("Invalid status")
    with tx() as conn:
        sr = conn.execute("SELECT status, progress, accepted_date, remarks FROM service_requests WHERE doc_no=?",
                          (doc_no,)).fetchone()
        if not sr:
            raise ValueError("Service Request does not exist")
        if actor != "PLN":
            raise ValueError("Only Planning can update a Service Request status")
        if sr["accepted_date"]:
            raise ValueError("Service Request has been accepted and finally closed")
        if sr["status"] == "C":
            raise ValueError("Service Request is complete and awaiting requester acceptance")
        reason = (remarks or "").strip()
        if status == "P" and not reason:
            raise ValueError("Enter a reason when a Service Request is set to Pending")
        if status == "C":
            completion_day = _today().isoformat()
            hours_row = conn.execute(
                "SELECT COALESCE(SUM(hours),0) AS total FROM sr_labor_log "
                "WHERE sr_no=? AND work_date=?", (doc_no, completion_day)).fetchone()
            if not float(hours_row["total"] or 0) and not reason:
                raise ValueError("Enter a reason when completing a Service Request without recorded work hours on the completion date")
            if delay_evaluation not in ("Service Delivered on Time", "Service Delayed"):
                raise ValueError("Select whether the service was delivered on time or delayed")
            new_progress = 100
        elif progress is None:
            new_progress = int(sr["progress"] or 0)
        else:
            new_progress = int(progress)
            if not 0 <= new_progress <= 99:
                raise ValueError("Progress must be between 0 and 99 until the service is completed")
        if status == "P" and new_progress > 0:
            raise ValueError("A pending Service Request cannot have a completion percentage above zero")
        conn.execute("UPDATE service_requests SET status=?, progress=?, remarks=COALESCE(?,remarks)"
                     " WHERE doc_no=?", (status, new_progress, remarks, doc_no))
        who = actor or "PLN"
        old_status = sr["status"]
        old_remarks = sr["remarks"] or ""
        remarks_changed = remarks is not None and reason != old_remarks
        status_changed = status != old_status
        if status_changed:
            log_event(conn, doc_no, "SR_STATUS", who, STATUS[status],
                      field="Status", old_value=old_status, new_value=status)
            if status == "C":
                log_event(conn, doc_no, "SR_COMPLETED", who,
                          reason or "Service completed — awaiting acceptance",
                          field="Status", old_value=old_status, new_value=status)
                log_event(conn, doc_no, "SR_DELAY_EVALUATION", who, delay_evaluation,
                          field="Service Delivery Evaluation",
                          old_value=None, new_value=delay_evaluation)
            elif status == "P":
                log_event(conn, doc_no, "SR_PENDING", who, reason,
                          field="Status", old_value=old_status, new_value=status)
        elif status == "P" and remarks_changed:
            log_event(conn, doc_no, "SR_PENDING", who, reason,
                      field="Pending reason", old_value=old_remarks, new_value=reason)
        if new_progress != int(sr["progress"] or 0):
            log_event(conn, doc_no, "SR_PROGRESS", who, f"{new_progress}%",
                      field="Progress %", old_value=sr["progress"] or 0, new_value=new_progress)
        reason_recorded_with_transition = (
            (status_changed and status in ("P", "C") and bool(reason))
            or (status == "P" and bool(reason))
        )
        if remarks_changed and not reason_recorded_with_transition:
            log_event(conn, doc_no, "SR_REMARKS_UPDATED", who,
                      reason or "Remarks cleared",
                      field="Remarks", old_value=old_remarks, new_value=reason)



def sr_inspection_links(doc_no):
    """Return the Inspection Request and preparation requirement(s) linked to an SR."""
    sr_rows = query("SELECT wr_no FROM service_requests WHERE doc_no=?", (doc_no,))
    if not sr_rows or not sr_rows[0].get("wr_no"):
        return []
    links = []
    for row in query(
        "SELECT doc_no, reqs_json FROM inspection_reports WHERE wr_no=? ORDER BY doc_no",
        (sr_rows[0]["wr_no"],),
    ):
        for requirement in _parse_reqs(row):
            if requirement.get("doc_no") == doc_no:
                links.append({
                    "tir_no": row["doc_no"],
                    "requirement_id": requirement.get("id") or "—",
                })
    return links


def accept_sr(doc_no, actor=None, accept=True, note=None):
    """The authorized requester or Inspection accepts/returns a completed Service Request."""
    _require_daily_workday_type(_today(), actor, "accepting or returning Service Requests")
    with tx() as conn:
        sr = conn.execute(
            "SELECT status, progress, accepted_date, requesting_dept, wr_no FROM service_requests WHERE doc_no=?",
            (doc_no,)).fetchone()
        if not sr:
            raise ValueError("Service Request does not exist")
        if sr["accepted_date"]:
            raise ValueError("Service Request is already accepted and finally closed")
        if sr["status"] != "C":
            raise ValueError("Service Request is not yet complete")
        # Inspection may accept/return only a Service Request explicitly linked
        # to one of its own preparation requirements. All other SRs retain
        # the original requesting-department authority.
        inspection_rows = conn.execute(
            "SELECT reqs_json FROM inspection_reports WHERE wr_no=?",
            (sr["wr_no"],),
        ).fetchall()
        linked_to_inspection = any(
            any(req.get("doc_no") == doc_no for req in _parse_reqs(dict(row)))
            for row in inspection_rows
        )
        if linked_to_inspection:
            # Inspection owns acceptance for services issued specifically
            # to satisfy its preparation requirements; the parent requester
            # must not also accept the same service.
            authorized_requester = actor == "INSP"
        else:
            authorized_requester = (
                actor == "PLN" if sr["requesting_dept"] == "OTH"
                else actor == sr["requesting_dept"]
            )
        if actor == "INSP" and not linked_to_inspection:
            raise ValueError(
                "Inspection may do so only for a Service Request linked to its inspection requirements"
            )
        if not actor or not authorized_requester:
            if linked_to_inspection:
                raise ValueError(
                    "Only the requesting department can accept or return this Service Request; "
                    "Only Inspection is the requesting department for this linked inspection requirement"
                )
            raise ValueError(
                "Only the requesting department can accept or return this Service Request"
            )
        who = actor
        if accept:
            conn.execute("UPDATE service_requests SET accepted_date=?, accepted_by=? WHERE doc_no=?",
                         (_today(), who, doc_no))
            log_event(conn, doc_no, "SR_ACCEPTED", who, note)
        else:
            reason = (note or "").strip()
            if not reason:
                raise ValueError("Enter a reason for returning the Service Request")
            conn.execute("UPDATE service_requests SET status='O', progress=MIN(COALESCE(progress,0),90),"
                         " accepted_date=NULL, accepted_by=NULL WHERE doc_no=?", (doc_no,))
            log_event(conn, doc_no, "SR_RETURNED", who, reason)


def set_sr_daily_hours(sr_no, work_date, workers=0, hours=0, note=None, actor=None, actor_dept=None):
    """ساعات يوم واحد لطلب خدمة: تستبدل ما سُجّل لنفس الطلب والتاريخ
    (وإذا كانت القيم صفراً يُحذف السجل)."""
    if actor_dept == "PLN":
        _require_daily_workday_type(work_date, "PLN", "recording Service Request hours")
    if actor_dept != "PLN":
        raise ValueError("Only Planning can record or modify Service Request hours")
    if any(v is None or v < 0 for v in (workers, hours)):
        raise ValueError("Values cannot be negative")
    with tx() as conn:
        sr = conn.execute("SELECT status FROM service_requests WHERE doc_no=?",
                          (sr_no,)).fetchone()
        if not sr:
            raise ValueError("Service Request does not exist")
        if sr["status"] == "C":
            raise ValueError("Service Request is complete and closed; its hours cannot be modified")
        day = _iso(work_date)
        previous = conn.execute(
            "SELECT workers,hours,note FROM sr_labor_log WHERE sr_no=? AND work_date=?",
            (sr_no, day)).fetchone()
        new_values = (int(workers), float(hours or 0), (note or "").strip() or None)
        old_values = ((int(previous["workers"] or 0), float(previous["hours"] or 0),
                       previous["note"])
                      if previous else None)
        has_new_entry = new_values[0] > 0 or new_values[1] > 0
        if old_values == (new_values if has_new_entry else None):
            return
        if not previous and not has_new_entry:
            return
        conn.execute("DELETE FROM sr_labor_log WHERE sr_no=? AND work_date=?", (sr_no, day))
        if has_new_entry:
            conn.execute("INSERT INTO sr_labor_log(sr_no,work_date,workers,hours,note)"
                         " VALUES(?,?,?,?,?)", (sr_no, day, *new_values))
        def _summary(values):
            if values is None:
                return "No previous entry"
            return (f"workers={values[0]}, hours={values[1]:g}h"
                    + (f"; note: {values[2]}" if values[2] else ""))
        old_summary = _summary(old_values)
        new_summary = _summary(new_values) if has_new_entry else "Entry removed"
        event = ("SR_LABOR_RECORDED" if old_values is None else
                 "SR_LABOR_UPDATED" if has_new_entry else "SR_LABOR_REMOVED")
        log_event(conn, sr_no, event, actor,
                  f"Date {day}; {old_summary} → {new_summary}",
                  field="Daily service labor", old_value=old_summary, new_value=new_summary)


def add_sr_material(sr_no, stock_no, description, unit, qty, returned=0, actor=None):
    _require_daily_workday_type(_today(), actor, "recording Service Request materials")
    if actor != "PLN":
        raise ValueError("Only Planning can record materials against a Service Request")
    if not _clean(description):
        raise ValueError("Material description is required")
    if (qty or 0) < 0 or (returned or 0) < 0:
        raise ValueError("Values cannot be negative")
    if (returned or 0) > (qty or 0):
        raise ValueError("Returned quantity cannot exceed the recorded quantity")
    with tx() as conn:
        sr = conn.execute("SELECT status FROM service_requests WHERE doc_no=?",
                          (sr_no,)).fetchone()
        if not sr:
            raise ValueError("Service Request does not exist")
        if sr["status"] == "C":
            raise ValueError("Service Request is complete and closed; materials cannot be added")
        conn.execute("INSERT INTO sr_materials(sr_no,stock_no,description,unit,qty,returned)"
                     " VALUES(?,?,?,?,?,?)",
                     (sr_no, _clean(stock_no), _clean(description), _clean(unit),
                      qty or 0, returned or 0))
        log_event(conn, sr_no, "SR_MATERIAL_ADDED", actor,
                  f"{_clean(description)}; stock {_clean(stock_no) or '—'}; "
                  f"quantity {qty or 0} {_clean(unit)}; returned {returned or 0}")


# ----------------------------------------------------------------------------
# مسؤول النظام: حساب منفصل وجلسات موثقة وتدقيق للتغييرات الإدارية
# ----------------------------------------------------------------------------
ADMIN_PBKDF2_ITERATIONS = 310000
ADMIN_SESSION_HOURS = 8


def _admin_password_hash(password, salt, iterations=ADMIN_PBKDF2_ITERATIONS):
    import hashlib
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)


def create_admin_account(username, password):
    """Bootstrap the first administrator; never stores a plain-text password."""
    import secrets
    username = (username or "").strip()
    if not username or len(username) > 50:
        raise ValueError("Enter a valid administrator username")
    if not password or len(password) < 12:
        raise ValueError("Administrator password must contain at least 12 characters")
    salt = secrets.token_bytes(32)
    digest = _admin_password_hash(password, salt)
    with tx() as conn:
        if conn.execute("SELECT 1 FROM admin_accounts LIMIT 1").fetchone():
            raise ValueError("An administrator account already exists")
        conn.execute("INSERT INTO admin_accounts(username,salt,password_hash,iterations) VALUES(?,?,?,?)",
                     (username, salt, digest, ADMIN_PBKDF2_ITERATIONS))
    return username


def admin_login(username, password):
    """Verify credentials and return a one-time session token, or None."""
    import hashlib
    import hmac
    import secrets
    username = (username or "").strip()
    row = query("SELECT * FROM admin_accounts WHERE username=?", (username,))
    if not row:
        return None
    account = row[0]
    candidate = _admin_password_hash(password or "", account["salt"], account["iterations"])
    if not hmac.compare_digest(candidate, account["password_hash"]):
        return None
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    expires = (NOW_FN() + timedelta(hours=ADMIN_SESSION_HOURS)).strftime("%Y-%m-%d %H:%M:%S")
    with tx() as conn:
        conn.execute("INSERT INTO admin_sessions(token_hash,username,expires_at) VALUES(?,?,?)",
                     (token_hash, username, expires))
    return token


def _admin_session_row(conn, token):
    import hashlib
    if not token:
        return None
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    row = conn.execute(
        "SELECT username FROM admin_sessions WHERE token_hash=? AND revoked_at IS NULL AND expires_at>?",
        (token_hash, NOW_FN().strftime("%Y-%m-%d %H:%M:%S"))).fetchone()
    return row


def admin_session_valid(token):
    with get_conn() as conn:
        return bool(_admin_session_row(conn, token))


def admin_logout(token):
    import hashlib
    if not token:
        return
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with tx() as conn:
        conn.execute("UPDATE admin_sessions SET revoked_at=? WHERE token_hash=? AND revoked_at IS NULL",
                     (NOW_FN().strftime("%Y-%m-%d %H:%M:%S"), token_hash))


def get_department_approved(dept):
    rows = query("SELECT approved FROM department_approvals WHERE dept=?", (dept,))
    return int(rows[0]["approved"]) if rows else 0


def set_department_approved(dept, approved, admin_token):
    """Only a live database-verified admin session may change approved headcount."""
    approved = int(approved)
    if approved < 0:
        raise ValueError("Approved headcount cannot be negative")
    if dept not in [d[0] for d in DEPARTMENTS if d[3] == "MAINTENANCE"]:
        raise ValueError("Select a valid maintenance department")
    with tx() as conn:
        session = _admin_session_row(conn, admin_token)
        if not session:
            raise PermissionError("A valid administrator session is required")
        old = conn.execute("SELECT approved FROM department_approvals WHERE dept=?", (dept,)).fetchone()
        old_value = int(old["approved"]) if old else 0
        conn.execute(
            "INSERT INTO department_approvals(dept,approved,updated_by,updated_at) VALUES(?,?,?,?) "
            "ON CONFLICT(dept) DO UPDATE SET approved=excluded.approved, "
            "updated_by=excluded.updated_by, updated_at=excluded.updated_at",
            (dept, approved, session["username"], NOW_FN().strftime("%Y-%m-%d %H:%M:%S")))
        if old_value != approved:
            conn.execute(
                "INSERT INTO admin_audit_log(username,action,dept,old_value,new_value) VALUES(?,?,?,?,?)",
                (session["username"], "APPROVED_HEADCOUNT_CHANGED", dept, str(old_value), str(approved)))


def admin_audit_log(limit=100):
    return query("SELECT created_at, username, action, dept, old_value, new_value "
                 "FROM admin_audit_log ORDER BY id DESC LIMIT ?", (int(limit),))


def get_attention_sla_settings():
    """Return persisted priority-based Work Request response and processing limits."""
    saved = {
        row["key"]: row["value"]
        for row in query(
            "SELECT key,value FROM settings WHERE key LIKE 'attention_sla_%'"
        )
    }
    result = {}
    for priority, defaults in ATTENTION_SLA_DEFAULTS.items():
        result[priority] = {}
        for phase, default in defaults.items():
            key = f"attention_sla_{phase}_{priority.lower()}"
            try:
                value = float(saved.get(key, default))
            except (TypeError, ValueError):
                value = float(default)
            result[priority][phase] = value
    return result


def admin_set_attention_sla_settings(admin_token, values):
    """Save all priority-based Work Request SLAs with administrator authorization and audit."""
    if not isinstance(values, dict):
        raise ValueError("SLA settings must be supplied as a priority mapping")
    normalized = {}
    for priority, defaults in ATTENTION_SLA_DEFAULTS.items():
        supplied = values.get(priority)
        if not isinstance(supplied, dict):
            raise ValueError(f"Missing SLA values for {priority}")
        normalized[priority] = {}
        for phase, default in defaults.items():
            try:
                value = float(supplied.get(phase))
            except (TypeError, ValueError):
                raise ValueError(f"Enter a valid {phase.replace('_', ' ')} value for {priority}")
            if value <= 0 or value > 8760:
                raise ValueError("SLA values must be greater than zero and no more than 8760")
            normalized[priority][phase] = value

    with tx() as conn:
        admin = _admin_session_row(conn, admin_token)
        if not admin:
            raise PermissionError("A valid administrator session is required")
        old_values = get_attention_sla_settings()
        for priority, phases in normalized.items():
            for phase, value in phases.items():
                key = f"attention_sla_{phase}_{priority.lower()}"
                conn.execute(
                    "INSERT INTO settings(key,value) VALUES(?,?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (key, str(value)),
                )
        if old_values != normalized:
            conn.execute(
                "INSERT INTO admin_audit_log(username,action,dept,old_value,new_value) "
                "VALUES(?,?,?,?,?)",
                (
                    admin["username"], "WORK_REQUEST_SLA_UPDATED", None,
                    json.dumps(old_values, sort_keys=True),
                    json.dumps(normalized, sort_keys=True),
                ),
            )
    return get_attention_sla_settings()


DAILY_WORKDAY_TYPE_LABELS = {
    "NORMAL": "Normal workday",
    "NON_WORKING": "Non-working day",
}
DAILY_WORKDAY_DEPARTMENTS = ("M", "E", "I", "PLN")


def list_department_working_dates(dept, start_date, end_date):
    """Return working dates for a department, honoring its weekly calendar and shared rest days.

    The most recent calendar version effective on a date is used. Dates before
    the first saved version retain the legacy shared classification. A department
    exception or shared NON_WORKING classification always wins. Departments
    without a saved weekly calendar retain the legacy NORMAL-day rule.
    """
    start = _as_date(start_date)
    end = _as_date(end_date)
    if start > end:
        return []

    start_iso = start.isoformat()
    end_iso = end.isoformat()
    shared_types = {
        row["work_date"]: row["day_type"]
        for row in query(
            "SELECT work_date,day_type FROM daily_workday_types "
            "WHERE work_date>=? AND work_date<=?",
            (start_iso, end_iso),
        )
    }
    exceptions = {
        row["exception_date"]
        for row in query(
            "SELECT exception_date FROM department_calendar_exceptions "
            "WHERE dept=? AND exception_date>=? AND exception_date<=?",
            (dept, start_iso, end_iso),
        )
    }
    calendar_rows = query(
        "SELECT weekday,is_workday,effective_from "
        "FROM department_work_calendar WHERE dept=? AND effective_from<=? "
        "ORDER BY effective_from,weekday",
        (dept, end_iso),
    )
    calendar_by_weekday = {}
    for row in calendar_rows:
        calendar_by_weekday.setdefault(int(row["weekday"]), []).append(row)

    working_dates = []
    current = start
    while current <= end:
        day_iso = current.isoformat()
        if shared_types.get(day_iso) == "NON_WORKING" or day_iso in exceptions:
            current += timedelta(days=1)
            continue

        versions = calendar_by_weekday.get(current.weekday(), [])
        applicable = [
            row for row in versions
            if row["effective_from"] <= day_iso
        ]
        if applicable:
            selected = max(applicable, key=lambda row: row["effective_from"])
            is_workday = bool(selected["is_workday"])
        else:
            # Before the department's first effective calendar version, retain
            # the legacy shared classification rather than applying future rules.
            is_workday = shared_types.get(day_iso) == "NORMAL"

        if is_workday:
            working_dates.append(day_iso)
        current += timedelta(days=1)

    return working_dates


def list_department_work_calendar(dept):
    """Return saved weekly calendar versions for one department."""
    return query(
        "SELECT dept,weekday,is_workday,effective_from,updated_by,updated_at "
        "FROM department_work_calendar WHERE dept=? "
        "ORDER BY effective_from DESC, weekday",
        (dept,),
    )


def admin_set_department_work_calendar(admin_token, dept, weekday_values, effective_from):
    """Save a complete seven-day department calendar version; Admin only."""
    if dept not in DAILY_WORKDAY_DEPARTMENTS:
        raise ValueError("Select a valid maintenance department")
    effective_day = _iso(_as_date(effective_from))
    if not isinstance(weekday_values, dict) or set(weekday_values) != set(range(7)):
        raise ValueError("A working-day value is required for all seven weekdays")
    normalized = {}
    for weekday, value in weekday_values.items():
        if value not in (True, False, 0, 1):
            raise ValueError("Each weekday must be marked as working or non-working")
        normalized[int(weekday)] = int(bool(value))

    with tx() as conn:
        admin = _admin_session_row(conn, admin_token)
        if not admin:
            raise PermissionError("A valid administrator session is required")
        old_rows = conn.execute(
            "SELECT weekday,is_workday FROM department_work_calendar "
            "WHERE dept=? AND effective_from=? ORDER BY weekday",
            (dept, effective_day),
        ).fetchall()
        old_value = {str(row["weekday"]): int(row["is_workday"]) for row in old_rows}
        for weekday, is_workday in normalized.items():
            conn.execute(
                "INSERT INTO department_work_calendar"
                "(dept,weekday,is_workday,effective_from,updated_by) "
                "VALUES(?,?,?,?,?) ON CONFLICT(dept,weekday,effective_from) "
                "DO UPDATE SET is_workday=excluded.is_workday,"
                "updated_by=excluded.updated_by,updated_at=CURRENT_TIMESTAMP",
                (dept, weekday, is_workday, effective_day, admin["username"]),
            )
        new_value = {str(key): value for key, value in normalized.items()}
        if old_value != new_value:
            conn.execute(
                "INSERT INTO admin_audit_log(username,action,dept,old_value,new_value) "
                "VALUES(?,?,?,?,?)",
                (admin["username"], "DEPARTMENT_WORK_CALENDAR_UPDATED", dept,
                 json.dumps(old_value, sort_keys=True), json.dumps(new_value, sort_keys=True)),
            )
    return list_department_work_calendar(dept)


def list_department_calendar_exceptions(dept):
    """Return explicitly excluded working dates for one department."""
    return query(
        "SELECT dept,exception_date,reason,updated_by,updated_at "
        "FROM department_calendar_exceptions WHERE dept=? ORDER BY exception_date DESC",
        (dept,),
    )


def admin_set_department_calendar_exception(admin_token, dept, exception_date, reason):
    """Add or update a department-specific non-working date; Admin only."""
    if dept not in DAILY_WORKDAY_DEPARTMENTS:
        raise ValueError("Select a valid maintenance department")
    day = _iso(_as_date(exception_date))
    note = " ".join((reason or "").split())
    if not note:
        raise ValueError("Enter a reason for the department calendar exception")
    with tx() as conn:
        admin = _admin_session_row(conn, admin_token)
        if not admin:
            raise PermissionError("A valid administrator session is required")
        existing = conn.execute(
            "SELECT reason FROM department_calendar_exceptions "
            "WHERE dept=? AND exception_date=?",
            (dept, day),
        ).fetchone()
        old_value = existing["reason"] if existing else None
        conn.execute(
            "INSERT INTO department_calendar_exceptions"
            "(dept,exception_date,reason,updated_by) VALUES(?,?,?,?) "
            "ON CONFLICT(dept,exception_date) DO UPDATE SET reason=excluded.reason,"
            "updated_by=excluded.updated_by,updated_at=CURRENT_TIMESTAMP",
            (dept, day, note, admin["username"]),
        )
        if old_value != note:
            conn.execute(
                "INSERT INTO admin_audit_log(username,action,dept,old_value,new_value) "
                "VALUES(?,?,?,?,?)",
                (admin["username"], "DEPARTMENT_CALENDAR_EXCEPTION_SET", dept,
                 old_value, f"{day}: {note}"),
            )
    return list_department_calendar_exceptions(dept)


def admin_delete_department_calendar_exception(admin_token, dept, exception_date):
    """Remove a department-specific non-working date; Admin only."""
    if dept not in DAILY_WORKDAY_DEPARTMENTS:
        raise ValueError("Select a valid maintenance department")
    day = _iso(_as_date(exception_date))
    with tx() as conn:
        admin = _admin_session_row(conn, admin_token)
        if not admin:
            raise PermissionError("A valid administrator session is required")
        existing = conn.execute(
            "SELECT reason FROM department_calendar_exceptions "
            "WHERE dept=? AND exception_date=?",
            (dept, day),
        ).fetchone()
        if existing:
            conn.execute(
                "DELETE FROM department_calendar_exceptions WHERE dept=? AND exception_date=?",
                (dept, day),
            )
            conn.execute(
                "INSERT INTO admin_audit_log(username,action,dept,old_value,new_value) "
                "VALUES(?,?,?,?,?)",
                (admin["username"], "DEPARTMENT_CALENDAR_EXCEPTION_REMOVED", dept,
                 f"{day}: {existing['reason']}", None),
            )
    return list_department_calendar_exceptions(dept)


def get_daily_workday_type(work_date):
    """Return the single shared workday classification for all four departments."""
    day = _iso(work_date)
    rows = query("SELECT * FROM daily_workday_types WHERE work_date=?", (day,))
    return dict(rows[0]) if rows else None


def set_daily_workday_type(work_date, day_type, actor, actor_dept):
    """Set the shared day type once; departments cannot overwrite an existing choice."""
    day = _iso(work_date)
    try:
        date.fromisoformat(day)
    except (TypeError, ValueError):
        raise ValueError("Enter a valid work date") from None
    if day_type not in DAILY_WORKDAY_TYPE_LABELS:
        raise ValueError("Select Normal workday or Non-working day")
    if actor_dept not in DAILY_WORKDAY_DEPARTMENTS or not (actor or "").strip():
        raise ValueError("Only Planning, Mechanical, Electrical or Instrumentation can set the day type")
    with tx() as conn:
        existing = conn.execute(
            "SELECT day_type,created_by,created_dept FROM daily_workday_types WHERE work_date=?", (day,)
        ).fetchone()
        if existing:
            existing_dept = existing["created_dept"] or "—"
            raise ValueError(
                "The day type has already been set for all four departments; it has already been set. "
                f"Active selection: {DAILY_WORKDAY_TYPE_LABELS[existing['day_type']]} "
                f"by {existing['created_by']} ({existing_dept}). "
                "Your conflicting selection was not saved. Review the active type or submit a correction request to Admin."
            )
        conn.execute(
            "INSERT INTO daily_workday_types(work_date,day_type,created_by,created_dept) "
            "VALUES(?,?,?,?)",
            (day, day_type, actor.strip(), actor_dept))
        conn.execute(
            "INSERT INTO daily_workday_type_history(work_date,old_type,new_type,action,actor,actor_dept,reason) "
            "VALUES(?,NULL,?,'INITIAL_SET',?,?,?)",
            (day, day_type, actor.strip(), actor_dept, "Initial shared day classification"))


def request_daily_workday_type_change(work_date, requested_type, reason, actor, actor_dept):
    """Submit a department request; only an administrator can apply the correction."""
    day = _iso(work_date)
    reason = (reason or "").strip()
    if requested_type not in DAILY_WORKDAY_TYPE_LABELS:
        raise ValueError("Select the requested day type")
    if not reason:
        raise ValueError("Enter the reason for requesting a day-type correction")
    if actor_dept not in DAILY_WORKDAY_DEPARTMENTS or not (actor or "").strip():
        raise ValueError("Only Planning, Mechanical, Electrical or Instrumentation can request a correction")
    with tx() as conn:
        current = conn.execute(
            "SELECT day_type,created_dept FROM daily_workday_types WHERE work_date=?", (day,)
        ).fetchone()
        if not current:
            raise ValueError("No day type has been set for this date yet")
        if current["day_type"] == requested_type:
            raise ValueError("The requested type is already the current day type")
        pending = conn.execute(
            "SELECT id FROM daily_workday_type_change_requests "
            "WHERE work_date=? AND requested_dept=? AND status='PENDING'",
            (day, actor_dept)
        ).fetchone()
        if pending:
            raise ValueError(
                "Your department already has a day-type request awaiting Admin review for this date."
            )
        cur = conn.execute(
            "INSERT INTO daily_workday_type_change_requests("
            "work_date,current_type,requested_type,reason,requested_by,requested_dept) "
            "VALUES(?,?,?,?,?,?)",
            (day, current["day_type"], requested_type, reason, actor.strip(), actor_dept))
        return int(cur.lastrowid)


def list_daily_workday_type_change_requests(status="PENDING"):
    sql = (
        "SELECT r.id,r.work_date,r.current_type,r.requested_type,r.reason,r.requested_by,"
        "r.requested_dept,r.status,r.reviewed_by,r.review_note,r.created_at,r.reviewed_at,"
        "d.created_dept AS creator_dept "
        "FROM daily_workday_type_change_requests r "
        "LEFT JOIN daily_workday_types d ON d.work_date=r.work_date"
    )
    params = ()
    if status:
        sql += " WHERE r.status=?"
        params = (status,)
    sql += (
        " ORDER BY CASE r.status WHEN 'PENDING' THEN 0 ELSE 1 END, "
        "r.work_date DESC, r.id DESC"
    )
    return query(sql, params)


def admin_set_daily_workday_type(work_date, day_type, admin_token, reason):
    """Allow Admin to set or directly correct a shared day classification with an audit trail."""
    day = _iso(work_date)
    try:
        date.fromisoformat(day)
    except (TypeError, ValueError):
        raise ValueError("Enter a valid work date") from None
    if day_type not in DAILY_WORKDAY_TYPE_LABELS:
        raise ValueError("Select Normal workday or Non-working day")
    note = (reason or "").strip()
    if not note:
        raise ValueError("Enter the reason for the administrator's day-type decision.")

    with tx() as conn:
        admin = _admin_session_row(conn, admin_token)
        if not admin:
            raise PermissionError("A valid administrator session is required")
        current = conn.execute(
            "SELECT day_type FROM daily_workday_types WHERE work_date=?", (day,)
        ).fetchone()
        old_type = current["day_type"] if current else None
        if old_type == day_type:
            raise ValueError("The selected day type is already active for this date.")

        if current:
            conn.execute(
                "UPDATE daily_workday_types SET day_type=?,updated_at=CURRENT_TIMESTAMP "
                "WHERE work_date=?", (day_type, day)
            )
        else:
            conn.execute(
                "INSERT INTO daily_workday_types(work_date,day_type,created_by,created_dept) "
                "VALUES(?,?,?,'ADMIN')", (day, day_type, admin["username"])
            )

        conn.execute(
            "UPDATE daily_workday_type_change_requests SET status='SUPERSEDED',"
            "reviewed_by=?,review_note=?,reviewed_at=CURRENT_TIMESTAMP "
            "WHERE work_date=? AND status='PENDING'",
            (admin["username"], "Superseded by direct Admin decision: " + note, day)
        )
        action = "ADMIN_DIRECT_CORRECTION" if current else "ADMIN_INITIAL_CLASSIFICATION"
        conn.execute(
            "INSERT INTO daily_workday_type_history("
            "work_date,old_type,new_type,action,actor,actor_dept,reason) "
            "VALUES(?,?,?,?,?,'ADMIN',?)",
            (day, old_type, day_type, action, admin["username"], note)
        )
        conn.execute(
            "INSERT INTO admin_audit_log(username,action,dept,old_value,new_value) "
            "VALUES(?,?,?,?,?)",
            (admin["username"], action, None,
             old_type or "UNCLASSIFIED",
             f"{day_type}; Admin reason: {note}")
        )
    _reconcile_workday_type_correction(
        day, old_type, day_type, admin["username"], note
    )
    return {"work_date": day, "old_type": old_type, "new_type": day_type}


def review_daily_workday_type_change(request_id, admin_token, approve, review_note=None):
    """Approve/reject a correction request and preserve the before/after history."""
    note = (review_note or "").strip()
    with tx() as conn:
        admin = _admin_session_row(conn, admin_token)
        if not admin:
            raise PermissionError("A valid administrator session is required")
        if not note:
            raise ValueError("Enter the Admin decision and its reason before reviewing the objection.")
        request = conn.execute(
            "SELECT * FROM daily_workday_type_change_requests WHERE id=?",
            (int(request_id),)).fetchone()
        if not request:
            raise ValueError("Correction request does not exist")
        if request["status"] != "PENDING":
            raise ValueError("This correction request has already been reviewed")
        current = conn.execute(
            "SELECT day_type FROM daily_workday_types WHERE work_date=?",
            (request["work_date"],)).fetchone()
        if not current:
            raise ValueError("The shared day classification no longer exists")
        if approve:
            old_type = current["day_type"]
            if old_type != request["current_type"]:
                raise ValueError("The current day type changed after this request was submitted. Review the request again.")
            conn.execute(
                "UPDATE daily_workday_types SET day_type=?,updated_at=CURRENT_TIMESTAMP "
                "WHERE work_date=?",
                (request["requested_type"], request["work_date"]))
            conn.execute(
                "INSERT INTO daily_workday_type_history("
                "work_date,old_type,new_type,action,actor,actor_dept,reason) "
                "VALUES(?,?,?,'ADMIN_CORRECTION',?,'ADMIN',?)",
                (request["work_date"], old_type, request["requested_type"],
                 admin["username"],
                 f"Admin decision: {note}; department objection: {request['reason']}"))
            new_status = "APPROVED"
            action = "DAILY_WORKDAY_TYPE_CORRECTION_APPROVED"
            conn.execute(
                "UPDATE daily_workday_type_change_requests SET status='SUPERSEDED',"
                "reviewed_by=?,review_note='Superseded by another approved correction',"
                "reviewed_at=CURRENT_TIMESTAMP WHERE work_date=? AND status='PENDING' AND id<>?",
                (admin["username"], request["work_date"], int(request_id)))
        else:
            new_status = "REJECTED"
            action = "DAILY_WORKDAY_TYPE_CORRECTION_REJECTED"
        conn.execute(
            "UPDATE daily_workday_type_change_requests SET status=?,reviewed_by=?,"
            "review_note=?,reviewed_at=CURRENT_TIMESTAMP WHERE id=?",
            (new_status, admin["username"], note, int(request_id)))
        conn.execute(
            "INSERT INTO admin_audit_log(username,action,dept,old_value,new_value) "
            "VALUES(?,?,?,?,?)",
            (admin["username"], action, request["requested_dept"],
             request["current_type"],
             f"{request['requested_type'] if approve else request['current_type']}; "
             f"Admin decision: {note}; department objection: {request['reason']}"))
    if approve:
        _reconcile_workday_type_correction(
            request["work_date"], request["current_type"],
            request["requested_type"], admin["username"], note
        )
    return {"status": new_status, "work_date": request["work_date"]}


def _require_daily_workday_type(work_date, actor, action):
    """Require a shared day type before any of the four departments records today's work."""
    department = (actor or "").strip()
    if (
        department in DAILY_WORKDAY_DEPARTMENTS
        and _as_date(work_date) == NOW_FN().date()
        and not get_daily_workday_type(work_date)
    ):
        raise ValueError(
            "The shared day type has not been set for today. "
            "The first of Mechanical, Electrical, Instrumentation or Planning must select "
            "Normal workday or Non-working day in the Daily Workday Type section before "
            + action + "."
        )


def _has_daily_workday_department_activity(conn, work_date):
    """Return True when a four-department action exists for a date without a classification."""
    day = _iso(work_date)
    actor_filter = (
        "(actor IN ('M','E','I','PLN') "
        "OR actor LIKE '% — M' OR actor LIKE '% — E' "
        "OR actor LIKE '% — I' OR actor LIKE '% — PLN')"
    )
    event = conn.execute(
        "SELECT 1 FROM events WHERE substr(ts,1,10)=? AND "
        + actor_filter + " LIMIT 1", (day,)
    ).fetchone()
    if event:
        return True

    checks = (
        ("SELECT 1 FROM manpower_daily WHERE report_date=? AND dept IN ('M','E','I') LIMIT 1", (day,)),
        ("SELECT 1 FROM labor_log l JOIN jobs j ON j.doc_no=l.job_no "
         "WHERE l.work_date=? AND j.exec_dept IN ('M','E','I') LIMIT 1", (day,)),
        ("SELECT 1 FROM jobs WHERE doc_date=? AND exec_dept IN ('M','E','I') LIMIT 1", (day,)),
        ("SELECT 1 FROM service_requests WHERE doc_date=? LIMIT 1", (day,)),
        ("SELECT 1 FROM sr_labor_log WHERE work_date=? LIMIT 1", (day,)),
        ("SELECT 1 FROM inspection_reports WHERE doc_date=? LIMIT 1", (day,)),
        ("SELECT 1 FROM work_requests WHERE doc_date=? "
         "AND requesting_dept IN ('M','E','I','OTH') LIMIT 1", (day,)),
    )
    return any(conn.execute(sql, params).fetchone() for sql, params in checks)


def _ensure_daily_workday_type_settings():
    """Self-heal the settings table if Streamlit reuses a cached DB initializer."""
    with tx() as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS daily_workday_type_settings("
            "setting_key TEXT PRIMARY KEY, setting_value TEXT NOT NULL)"
        )
        conn.execute(
            "INSERT OR IGNORE INTO daily_workday_type_settings(setting_key,setting_value) "
            "VALUES('activation_date',?)",
            (NOW_FN().date().isoformat(),),
        )


def auto_classify_unselected_days(as_of=None, from_date=None):
    """Classify past dates with no four-department activity as non-working days.

    The activation date prevents old historical dates from being reclassified.
    Dates containing recorded activity but lacking a day type are deliberately
    left untouched because the system cannot safely infer normal vs emergency work.
    """
    _ensure_daily_workday_type_settings()
    today = _as_date(as_of or NOW_FN().date())
    last_completed_day = today - timedelta(days=1)
    setting = query(
        "SELECT setting_value FROM daily_workday_type_settings "
        "WHERE setting_key='activation_date'"
    )
    if not setting:
        with tx() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO daily_workday_type_settings(setting_key,setting_value) "
                "VALUES('activation_date',?)", (NOW_FN().date().isoformat(),)
            )
        activation_date = today
    else:
        activation_date = _as_date(setting[0]["setting_value"])
    start = max(activation_date, _as_date(from_date)) if from_date else activation_date
    if start > last_completed_day:
        return 0

    classified = 0
    for offset in range((last_completed_day - start).days + 1):
        day = start + timedelta(days=offset)
        with tx() as conn:
            exists = conn.execute(
                "SELECT 1 FROM daily_workday_types WHERE work_date=?", (day.isoformat(),)
            ).fetchone()
            if exists or _has_daily_workday_department_activity(conn, day):
                continue
            inserted = conn.execute(
                "INSERT OR IGNORE INTO daily_workday_types("
                "work_date,day_type,created_by,created_dept) VALUES(?, 'NON_WORKING','SYSTEM','SYSTEM')",
                (day.isoformat(),)
            ).rowcount
            if inserted:
                conn.execute(
                    "INSERT INTO daily_workday_type_history("
                    "work_date,old_type,new_type,action,actor,actor_dept,reason) "
                    "VALUES(?,NULL,'NON_WORKING','AUTO_NON_WORKING','SYSTEM','SYSTEM',?)",
                    (day.isoformat(),
                     "Automatically classified as non-working: no activity was recorded "
                     "by Mechanical, Electrical, Instrumentation or Planning before the day ended."),
                )
                classified += 1
    return classified


def list_auto_classified_non_working_days(limit=30):
    """Show recent system-classified rest days that Admin may need to verify."""
    return query(
        "SELECT h.work_date,h.reason,h.created_at "
        "FROM daily_workday_type_history h "
        "JOIN daily_workday_types d ON d.work_date=h.work_date "
        "WHERE h.action='AUTO_NON_WORKING' AND d.day_type='NON_WORKING' "
        "AND h.id=(SELECT MAX(h2.id) FROM daily_workday_type_history h2 "
        "WHERE h2.work_date=h.work_date) "
        "ORDER BY h.work_date DESC LIMIT ?",
        (max(1, min(int(limit), 100)),),
    )


def list_unclassified_active_workdays(as_of=None):
    """List recent dates with four-department activity but no shared day classification."""
    today = _as_date(as_of or NOW_FN().date())
    setting = query(
        "SELECT setting_value FROM daily_workday_type_settings "
        "WHERE setting_key='activation_date'"
    )
    if not setting:
        return []
    activation_date = _as_date(setting[0]["setting_value"])
    activity_sql = """
        SELECT report_date AS activity_date FROM manpower_daily
        WHERE dept IN ('M','E','I')
        UNION ALL
        SELECT l.work_date FROM labor_log l JOIN jobs j ON j.doc_no=l.job_no
        WHERE j.exec_dept IN ('M','E','I')
        UNION ALL
        SELECT work_date FROM sr_labor_log
        UNION ALL
        SELECT doc_date FROM jobs WHERE exec_dept IN ('M','E','I')
        UNION ALL
        SELECT doc_date FROM service_requests
        UNION ALL
        SELECT doc_date FROM inspection_reports
        UNION ALL
        SELECT doc_date FROM work_requests
        WHERE requesting_dept IN ('M','E','I','OTH')
        UNION ALL
        SELECT substr(ts,1,10) FROM events
        WHERE actor IN ('M','E','I','PLN')
           OR actor LIKE '% — M' OR actor LIKE '% — E'
           OR actor LIKE '% — I' OR actor LIKE '% — PLN'
    """
    return query(
        "SELECT a.activity_date,COUNT(*) AS activity_records "
        "FROM (" + activity_sql + ") a "
        "LEFT JOIN daily_workday_types d ON d.work_date=a.activity_date "
        "WHERE d.work_date IS NULL AND a.activity_date BETWEEN ? AND ? "
        "GROUP BY a.activity_date ORDER BY a.activity_date DESC",
        (activation_date.isoformat(), today.isoformat()),
    )


def auto_suspend_unworked_work_orders(as_of=None, from_date=None):
    """Deprecated compatibility shim: missing labor entries never change WO status.

    Work-order suspension must be an explicit operational decision with a recorded
    reason. This function remains available for older callers but intentionally
    performs no updates and writes no automatic status events.
    """
    return 0

def _reconcile_workday_type_correction(work_date, old_type, new_type, admin_username, reason):
    """Reconcile auto-suspended WOs and re-evaluate the date after an Admin correction."""
    day = _iso(work_date)
    if old_type == new_type:
        return

    if new_type == "NON_WORKING":
        legacy_auto_reason = (
            f"Automatically moved to Pending: no work hours were recorded "
            f"on normal workday {day}."
        )
        auto_event_note = (
            f"Automatically moved to Pending — no work hours recorded on {day}."
        )
        auto_reasons = (legacy_auto_reason, auto_event_note)
        candidates = query(
            "SELECT j.doc_no,j.progress,j.remarks FROM jobs j "
            "WHERE j.doc_type='WO' AND j.status='P' "
            "AND EXISTS (SELECT 1 FROM events e WHERE e.doc_no=j.doc_no "
            "AND e.event='JOB_PENDING' AND e.actor='SYSTEM' AND e.note IN (?,?))",
            auto_reasons,
        )
        restored = 0
        with tx() as conn:
            for job in candidates:
                flow = conn.execute(
                    "SELECT event,actor,note,old_value,new_value FROM events "
                    "WHERE doc_no=? AND event IN "
                    "('JOB_STATUS','JOB_PENDING','JOB_PROGRESS','JOB_STARTED',"
                    "'JOB_REOPENED','JOB_COMPLETED') ORDER BY id DESC LIMIT 1",
                    (job["doc_no"],),
                ).fetchone()
                if (
                    not flow or flow["event"] != "JOB_PENDING"
                    or flow["actor"] != "SYSTEM" or flow["note"] not in auto_reasons
                ):
                    continue

                progress = 0
                progress_event = conn.execute(
                    "SELECT actor,note,old_value,new_value FROM events "
                    "WHERE doc_no=? AND event='JOB_PROGRESS' ORDER BY id DESC LIMIT 1",
                    (job["doc_no"],),
                ).fetchone()
                if (
                    progress_event and progress_event["actor"] == "SYSTEM"
                    and progress_event["new_value"] == "0"
                    and progress_event["note"] == "0%"
                ):
                    try:
                        progress = int(progress_event["old_value"] or 0)
                    except (TypeError, ValueError):
                        progress = 0

                remarks = (job["remarks"] or "").strip()
                if remarks in auto_reasons or remarks == "No work hours recorded":
                    remarks = ""
                else:
                    for auto_reason in auto_reasons:
                        if remarks.endswith(" | " + auto_reason):
                            remarks = remarks[:-(len(auto_reason) + 3)].rstrip()
                            break

                changed = conn.execute(
                    "UPDATE jobs SET status='O',progress=?,remarks=?,"
                    "updated_at=datetime('now') WHERE doc_no=? AND status='P'",
                    (progress, remarks or None, job["doc_no"]),
                ).rowcount
                if not changed:
                    continue

                log_event(
                    conn, job["doc_no"], "JOB_STATUS", admin_username,
                    f"Restored to In Progress: {day} was corrected to a non-working day. "
                    f"Admin reason: {reason}",
                    field="Status", old_value="P", new_value="O",
                )
                log_event(
                    conn, job["doc_no"], "JOB_STARTED", admin_username,
                    f"Restored after correction of non-working day {day}",
                    field="Status", old_value="P", new_value="O",
                )
                if progress != int(job["progress"] or 0):
                    log_event(
                        conn, job["doc_no"], "JOB_PROGRESS", admin_username,
                        f"{progress}%",
                        field="Progress %", old_value=job["progress"] or 0,
                        new_value=progress,
                    )
                restored += 1

    # Workday corrections affect capacity calculations only. They must not
    # automatically change the status of any work order.


def create_department_user(admin_token, username, password, dept, display_name):
    """Create a department-bound account; only a verified administrator may manage accounts."""
    import secrets
    username = (username or "").strip().lower()
    display_name = (display_name or "").strip()
    if not username or len(username) > 50 or not re.fullmatch(r"[a-z0-9._-]+", username):
        raise ValueError("Username must use 1-50 characters: letters, numbers, dot, underscore or hyphen")
    if not password or len(password) < 10:
        raise ValueError("Password must contain at least 10 characters")
    if dept not in dept_codes():
        raise ValueError("Select a valid department")
    if not display_name:
        raise ValueError("Display name is required")
    salt = secrets.token_bytes(32)
    digest = _admin_password_hash(password, salt)
    with tx() as conn:
        admin = _admin_session_row(conn, admin_token)
        if not admin:
            raise PermissionError("A valid administrator session is required")
        if conn.execute("SELECT 1 FROM department_users WHERE username=?", (username,)).fetchone():
            raise ValueError("Username already exists")
        conn.execute(
            "INSERT INTO department_users(username,display_name,dept,salt,password_hash,iterations) "
            "VALUES(?,?,?,?,?,?)",
            (username, display_name, dept, salt, digest, ADMIN_PBKDF2_ITERATIONS))
        conn.execute(
            "INSERT INTO admin_audit_log(username,action,dept,old_value,new_value) VALUES(?,?,?,?,?)",
            (admin["username"], "DEPARTMENT_USER_CREATED", dept, None, username))


def department_user_login(username, password):
    """Authenticate a department account and return an opaque session token."""
    import hashlib, hmac, secrets
    username = (username or "").strip().lower()
    rows = query("SELECT * FROM department_users WHERE username=? AND active=1", (username,))
    if not rows:
        return None
    account = rows[0]
    candidate = _admin_password_hash(password or "", account["salt"], account["iterations"])
    if not hmac.compare_digest(candidate, account["password_hash"]):
        return None
    token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    expires = (NOW_FN() + timedelta(hours=ADMIN_SESSION_HOURS)).strftime("%Y-%m-%d %H:%M:%S")
    with tx() as conn:
        conn.execute("INSERT INTO department_user_sessions(token_hash,username,expires_at) VALUES(?,?,?)",
                     (digest, username, expires))
    return token


def _department_user_session_row(conn, token):
    import hashlib
    if not token:
        return None
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    return conn.execute(
        "SELECT u.username,u.display_name,u.dept FROM department_user_sessions s "
        "JOIN department_users u ON u.username=s.username "
        "WHERE s.token_hash=? AND s.revoked_at IS NULL AND s.expires_at>? AND u.active=1",
        (digest, NOW_FN().strftime("%Y-%m-%d %H:%M:%S"))).fetchone()


def department_user_session(token):
    with get_conn() as conn:
        row = _department_user_session_row(conn, token)
        return dict(row) if row else None


def department_user_logout(token):
    import hashlib
    if not token:
        return
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with tx() as conn:
        conn.execute("UPDATE department_user_sessions SET revoked_at=? "
                     "WHERE token_hash=? AND revoked_at IS NULL",
                     (NOW_FN().strftime("%Y-%m-%d %H:%M:%S"), digest))


def list_department_users(admin_token):
    with get_conn() as conn:
        if not _admin_session_row(conn, admin_token):
            raise PermissionError("A valid administrator session is required")
        rows = conn.execute(
            "SELECT username,display_name,dept,active,created_at,updated_at "
            "FROM department_users ORDER BY dept,username").fetchall()
        return [dict(r) for r in rows]


def set_department_user_active(admin_token, username, active):
    with tx() as conn:
        admin = _admin_session_row(conn, admin_token)
        if not admin:
            raise PermissionError("A valid administrator session is required")
        row = conn.execute("SELECT dept,active FROM department_users WHERE username=?",
                           ((username or "").strip().lower(),)).fetchone()
        if not row:
            raise ValueError("Department user does not exist")
        active = 1 if active else 0
        conn.execute("UPDATE department_users SET active=?,updated_at=? WHERE username=?",
                     (active, NOW_FN().strftime("%Y-%m-%d %H:%M:%S"), username.strip().lower()))
        if int(row["active"]) != active:
            conn.execute("INSERT INTO admin_audit_log(username,action,dept,old_value,new_value) "
                         "VALUES(?,?,?,?,?)",
                         (admin["username"], "DEPARTMENT_USER_STATUS_CHANGED", row["dept"],
                          str(row["active"]), str(active)))


def reset_department_user_password(admin_token, username, password):
    import secrets
    if not password or len(password) < 10:
        raise ValueError("Password must contain at least 10 characters")
    salt = secrets.token_bytes(32)
    digest = _admin_password_hash(password, salt)
    username = (username or "").strip().lower()
    with tx() as conn:
        admin = _admin_session_row(conn, admin_token)
        if not admin:
            raise PermissionError("A valid administrator session is required")
        row = conn.execute("SELECT dept FROM department_users WHERE username=?", (username,)).fetchone()
        if not row:
            raise ValueError("Department user does not exist")
        conn.execute("UPDATE department_users SET salt=?,password_hash=?,iterations=?,updated_at=? "
                     "WHERE username=?",
                     (salt, digest, ADMIN_PBKDF2_ITERATIONS,
                      NOW_FN().strftime("%Y-%m-%d %H:%M:%S"), username))
        conn.execute("UPDATE department_user_sessions SET revoked_at=? "
                     "WHERE username=? AND revoked_at IS NULL",
                     (NOW_FN().strftime("%Y-%m-%d %H:%M:%S"), username))
        conn.execute("INSERT INTO admin_audit_log(username,action,dept,old_value,new_value) "
                     "VALUES(?,?,?,?,?)",
                     (admin["username"], "DEPARTMENT_USER_PASSWORD_RESET", row["dept"], None, username))


# ----------------------------------------------------------------------------
# القوى العاملة اليومية
# ----------------------------------------------------------------------------
MANPOWER_FIELDS = ["approved", "supervisors", "technicians", "rent", "leave_n", "absent",
                   "sick", "in_train", "ex_train", "shift_rest", "other", "contract"]


APPROVED_MANPOWER_DISTRIBUTION_FIELDS = (
    "supervisors", "technicians", "leave_n", "absent", "sick",
    "in_train", "ex_train", "shift_rest", "other",
)


def validate_manpower_distribution(approved, vals):
    """Require all approved technicians and supervisors to be accounted for."""
    accounted = sum(
        int(vals.get(field, 0) or 0)
        for field in APPROVED_MANPOWER_DISTRIBUTION_FIELDS
    )
    approved = int(approved or 0)
    if accounted != approved:
        difference = approved - accounted
        raise ValueError(
            f"Cannot save manpower: account for all {approved} approved maintenance personnel "
            f"(technicians and supervisors). Currently classified: {accounted}; "
            f"difference: {difference}. Adjust Available Supervisors, Available Technicians, "
            "Leave, Absent, Sick, Internal Training, External Training, Shift Rest, or Other "
            "until the total matches. Contractors are recorded separately and are not part "
            "of the Approved total."
        )


def save_manpower(report_date, dept, actor_dept=None, **vals):
    if actor_dept != dept:
        raise ValueError("Only the assigned department can save its daily manpower")
    _require_daily_workday_type(report_date, actor_dept, "saving daily manpower")
    row = [int(vals.get(k, 0) or 0) for k in MANPOWER_FIELDS]
    if any(v < 0 for v in row):
        raise ValueError("Manpower values cannot be negative")
    day = _iso(report_date)
    day_type = get_daily_workday_type(report_date)
    technicians = row[MANPOWER_FIELDS.index("technicians")]
    with tx() as conn:
        approval = conn.execute(
            "SELECT approved FROM department_approvals WHERE dept=?", (dept,)
        ).fetchone()
        row[MANPOWER_FIELDS.index("approved")] = int(approval["approved"]) if approval else 0
        # Headcount distribution always reconciles to Approved, including non-working days.
        # Non-working days remain exempt from normal operational capacity limits below.
        validate_manpower_distribution(
            row[MANPOWER_FIELDS.index("approved")], dict(zip(MANPOWER_FIELDS, row))
        )
        normal_day = bool(day_type and day_type["day_type"] == "NORMAL")
        if normal_day:
            used = conn.execute(
                """SELECT COALESCE(SUM(l.tech_hours), 0) AS used
                   FROM labor_log l JOIN jobs j ON j.doc_no=l.job_no
                   WHERE j.exec_dept=? AND l.work_date=?""", (dept, day)
            ).fetchone()
            recorded = float(used["used"] or 0)
            rent = row[MANPOWER_FIELDS.index("rent")]
            capacity = (technicians + rent) * _shift_hours_per_day()
            if recorded > capacity:
                raise ValueError(
                    f"Cannot save manpower: {recorded:g} regular technician hours are already "
                    f"recorded, but {technicians} department technicians + {rent} rented technicians "
                    f"provide only {capacity:g} hours "
                    f"of daily capacity."
                )
            supervisor_used = conn.execute(
                """SELECT COALESCE(SUM(l.spv_hours), 0) AS used
                   FROM labor_log l JOIN jobs j ON j.doc_no=l.job_no
                   WHERE j.exec_dept=? AND l.work_date=?""", (dept, day)
            ).fetchone()
            supervisor_hours = float(supervisor_used["used"] or 0)
            supervisor_count = row[MANPOWER_FIELDS.index("supervisors")]
            supervisor_daily_limit = _shift_hours_per_day()
            supervisor_limit = supervisor_count * supervisor_daily_limit
            if supervisor_hours > supervisor_limit:
                raise ValueError(
                    f"Cannot save manpower: {supervisor_hours:g} supervisor hours are already "
                    f"recorded, but {supervisor_count} supervisors provide only "
                    f"{supervisor_limit:g} hours under the standard daily shift."
                )
            contract_used = conn.execute(
                """SELECT COALESCE(SUM(l.cont_hours), 0) AS used
                   FROM labor_log l JOIN jobs j ON j.doc_no=l.job_no
                   WHERE j.exec_dept=? AND l.work_date=?""", (dept, day)
            ).fetchone()
            contractor_hours = float(contract_used["used"] or 0)
            contractor_capacity = row[MANPOWER_FIELDS.index("contract")] * _shift_hours_per_day()
            if contractor_hours > contractor_capacity:
                raise ValueError(
                    f"Cannot save manpower: {contractor_hours:g} contractor hours are already "
                    f"recorded, but {row[MANPOWER_FIELDS.index('contract')]} contractors provide "
                    f"only {contractor_capacity:g} hours of daily capacity."
                )
        conn.execute(
            f"INSERT OR REPLACE INTO manpower_daily(report_date,dept,"
            f"{','.join(MANPOWER_FIELDS)}) VALUES(?,?,{','.join('?' * len(MANPOWER_FIELDS))})",
            [day, dept] + row)


def get_manpower(report_date, dept):
    r = query("SELECT * FROM manpower_daily WHERE report_date=? AND dept=?",
              (_iso(report_date), dept))
    values = dict(r[0]) if r else {k: 0 for k in MANPOWER_FIELDS}
    values["approved"] = get_department_approved(dept)
    return values


def get_daily_labor_entry(job_no, work_date, admin_token):
    """Return one job's daily labor values, defaulting to zero when no row exists."""
    _require_admin_session(admin_token)
    rows = query(
        "SELECT workers,spv_hours,tech_hours,ot_hours,cont_hours,note "
        "FROM labor_log WHERE job_no=? AND work_date=?",
        (job_no, _iso(work_date)),
    )
    if not rows:
        return {"workers": 0, "spv_hours": 0.0, "tech_hours": 0.0,
                "ot_hours": 0.0, "cont_hours": 0.0, "note": None}
    row = dict(rows[0])
    for key in ("workers", "spv_hours", "tech_hours", "ot_hours", "cont_hours"):
        row[key] = row[key] or 0
    return row


def list_daily_labor_correction_jobs(work_date, dept, admin_token):
    """Jobs eligible for administrator correction on a historical date."""
    _require_admin_session(admin_token)
    day = _iso(work_date)
    return query(
        "SELECT doc_no,doc_type,description,doc_date FROM jobs "
        "WHERE exec_dept=? AND doc_type IN ('WO','JC') AND doc_date<=? "
        "AND (doc_type='WO' OR doc_date=?) ORDER BY doc_no DESC",
        (dept, day, day),
    )


def _require_admin_session(admin_token):
    conn = get_conn()
    try:
        admin = _admin_session_row(conn, admin_token)
    finally:
        conn.close()
    if not admin:
        raise PermissionError("A valid administrator session is required")
    return admin["username"]


def _required_admin_correction(admin_token, reason):
    reason = " ".join((reason or "").split())
    if not reason:
        raise ValueError("A correction reason is required")
    return _require_admin_session(admin_token), reason


def _insert_daily_correction_audit(conn, *, data_type, dept, work_date,
                                   record_key, old_values, new_values,
                                   reason, admin_username):
    conn.execute(
        "INSERT INTO daily_data_correction_audit(data_type,dept,work_date,record_key,"
        "old_values,new_values,reason,admin_username) VALUES(?,?,?,?,?,?,?,?)",
        (data_type, dept, _iso(work_date), str(record_key),
         json.dumps(old_values, ensure_ascii=False, sort_keys=True),
         json.dumps(new_values, ensure_ascii=False, sort_keys=True),
         reason, admin_username),
    )
    conn.execute(
        "INSERT INTO admin_audit_log(username,action,dept,old_value,new_value) "
        "VALUES(?,?,?,?,?)",
        (admin_username, f"HISTORICAL_{data_type}_CORRECTED", dept,
         json.dumps(old_values, ensure_ascii=False, sort_keys=True),
         json.dumps(new_values, ensure_ascii=False, sort_keys=True)),
    )


def admin_correct_daily_manpower(admin_token, report_date, dept, reason, **values):
    """Correct a prior day's workforce counts; retain both values and administrator reason."""
    day = _iso(report_date)
    if dept not in [item[0] for item in DEPARTMENTS if item[3] == "MAINTENANCE"]:
        raise ValueError("Select a valid maintenance department")
    try:
        date.fromisoformat(day)
    except (TypeError, ValueError):
        raise ValueError("Enter a valid work date") from None
    admin_username, reason = _required_admin_correction(admin_token, reason)
    fields = [field for field in MANPOWER_FIELDS if field != "approved"]
    normalized = {}
    for field in fields:
        try:
            raw_number = float(values.get(field, 0) or 0)
            if not math.isfinite(raw_number) or not raw_number.is_integer():
                raise ValueError
            number = int(raw_number)
        except (TypeError, ValueError, OverflowError):
            raise ValueError(f"{field} must be a finite whole number") from None
        if number < 0:
            raise ValueError("Manpower values cannot be negative")
        normalized[field] = number

    with tx() as conn:
        if not _admin_session_row(conn, admin_token):
            raise PermissionError("A valid administrator session is required")
        approval = conn.execute(
            "SELECT approved FROM department_approvals WHERE dept=?", (dept,)
        ).fetchone()
        approved = int(approval["approved"] or 0) if approval else 0
        validate_manpower_distribution(approved, normalized)
        day_type_row = conn.execute(
            "SELECT day_type FROM daily_workday_types WHERE work_date=?", (day,)
        ).fetchone()
        if day_type_row and day_type_row["day_type"] == "NORMAL":
            existing_hours = conn.execute(
                "SELECT COALESCE(SUM(l.tech_hours),0) tech, "
                "COALESCE(SUM(l.cont_hours),0) cont, COALESCE(SUM(l.spv_hours),0) spv "
                "FROM labor_log l JOIN jobs j ON j.doc_no=l.job_no "
                "WHERE j.exec_dept=? AND l.work_date=?", (dept, day)
            ).fetchone()
            shift = _shift_hours_per_day()
            technician_capacity = (normalized["technicians"] + normalized["rent"]) * shift
            contractor_capacity = normalized["contract"] * shift
            supervisor_capacity = normalized["supervisors"] * shift
            if float(existing_hours["tech"] or 0) > technician_capacity:
                raise ValueError("Corrected technician and Rent headcount is below the regular TECH hours already recorded")
            if float(existing_hours["cont"] or 0) > contractor_capacity:
                raise ValueError("Corrected contractor headcount is below the contractor hours already recorded")
            if float(existing_hours["spv"] or 0) > supervisor_capacity:
                raise ValueError("Corrected supervisor headcount is below the regular SPV hours already recorded")

        old = conn.execute(
            "SELECT * FROM manpower_daily WHERE report_date=? AND dept=?", (day, dept)
        ).fetchone()
        old_values = ({key: old[key] for key in ("approved", *fields)} if old else None)
        new_values = {"approved": approved, **normalized}
        columns = ["approved", *fields]
        conn.execute(
            f"INSERT INTO manpower_daily(report_date,dept,{','.join(columns)}) "
            f"VALUES(?,?,{','.join('?' for _ in columns)}) "
            f"ON CONFLICT(report_date,dept) DO UPDATE SET "
            + ",".join(f"{column}=excluded.{column}" for column in columns),
            [day, dept] + [new_values[column] for column in columns],
        )
        _insert_daily_correction_audit(
            conn, data_type="MANPOWER", dept=dept, work_date=day,
            record_key=dept, old_values=old_values, new_values=new_values,
            reason=reason, admin_username=admin_username,
        )


def admin_correct_daily_labor(admin_token, job_no, work_date, reason, *,
                              workers=0, spv_hours=0, tech_hours=0,
                              ot_hours=0, cont_hours=0):
    """Correct a prior day's WO/JC hours with complete before/after audit details."""
    day = _iso(work_date)
    try:
        date.fromisoformat(day)
    except (TypeError, ValueError):
        raise ValueError("Enter a valid work date") from None
    admin_username, reason = _required_admin_correction(admin_token, reason)
    try:
        workers_number = float(workers or 0)
        if not workers_number.is_integer():
            raise ValueError
        normalized = {
            "workers": int(workers_number),
            "spv_hours": float(spv_hours or 0),
            "tech_hours": float(tech_hours or 0),
            "ot_hours": float(ot_hours or 0),
            "cont_hours": float(cont_hours or 0),
        }
        if any(not math.isfinite(value) for value in normalized.values()):
            raise ValueError
    except (TypeError, ValueError, OverflowError):
        raise ValueError("Enter valid finite non-negative work-hour values") from None
    if any(value < 0 for value in normalized.values()):
        raise ValueError("Work-hour values cannot be negative")

    with tx() as conn:
        admin = _admin_session_row(conn, admin_token)
        if not admin:
            raise PermissionError("A valid administrator session is required")
        job = conn.execute(
            "SELECT doc_type,doc_date,exec_dept,status FROM jobs WHERE doc_no=?", (job_no,)
        ).fetchone()
        if not job or job["doc_type"] not in ("WO", "JC"):
            raise ValueError("Select a valid Work Order or Job Card")
        if job["doc_type"] == "JC" and job["status"] == "C":
            raise ValueError("This Job Card is closed by Production; historical work-hour corrections are not allowed")
        if day < job["doc_date"] or (job["doc_type"] == "JC" and day != job["doc_date"]):
            raise ValueError("The selected date is outside this document's valid execution date")
        if job["doc_type"] == "JC" and normalized["cont_hours"] > 0:
            raise ValueError("Contractor hours cannot be recorded against a Job Card")
        old = conn.execute(
            "SELECT workers,spv_hours,tech_hours,ot_hours,cont_hours,note "
            "FROM labor_log WHERE job_no=? AND work_date=?", (job_no, day)
        ).fetchone()
        old_values = ({key: old[key] for key in
                       ("workers", "spv_hours", "tech_hours", "ot_hours", "cont_hours", "note")}
                      if old else None)
        day_type_row = conn.execute(
            "SELECT day_type FROM daily_workday_types WHERE work_date=?", (day,)
        ).fetchone()
        normal_day = bool(day_type_row and day_type_row["day_type"] == "NORMAL")
        if not day_type_row and any(value > 0 for value in normalized.values()):
            raise ValueError(
                "Work hours cannot be corrected for an unclassified date. The administrator "
                "must classify the day first."
            )
        if normal_day:
            _validate_daily_tech_hours(conn, job_no, day, normalized["tech_hours"], replacing=True)
            _validate_daily_contract_hours(conn, job_no, day, normalized["cont_hours"], replacing=True)
            _validate_daily_supervisor_hours(conn, job_no, day, normalized["spv_hours"], replacing=True)
        has_values = any(value > 0 for value in normalized.values())
        conn.execute("DELETE FROM labor_log WHERE job_no=? AND work_date=?", (job_no, day))
        if has_values:
            conn.execute(
                "INSERT INTO labor_log(job_no,work_date,workers,spv_hours,tech_hours,ot_hours,cont_hours,note) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (job_no, day, normalized["workers"], normalized["spv_hours"],
                 normalized["tech_hours"], normalized["ot_hours"], normalized["cont_hours"],
                 old["note"] if old else None),
            )
        new_values = ({**normalized, "note": old["note"] if old else None}
                      if has_values else None)
        _insert_daily_correction_audit(
            conn, data_type="LABOR", dept=job["exec_dept"], work_date=day,
            record_key=job_no, old_values=old_values, new_values=new_values,
            reason=reason, admin_username=admin_username,
        )


def list_daily_data_correction_audit(admin_token, limit=100):
    """Administrator-only audit listing; callers must already hold a valid session."""
    _require_admin_session(admin_token)
    return query(
        "SELECT id,data_type,dept,work_date,record_key,old_values,new_values,reason,"
        "admin_username,created_at FROM daily_data_correction_audit ORDER BY id DESC LIMIT ?",
        (int(limit),),
    )


def archive_report_version(report_type, dept, period_start, period_end,
                           file_name, content, created_by, note=None):
    """Append a generated report file as a new immutable version."""
    if report_type not in ("DAILY", "MONTHLY"):
        raise ValueError("Unknown report type")
    payload = bytes(content or b"")
    if not created_by or not payload:
        raise ValueError("A report creator and report content are required")
    start, end = _iso(period_start), _iso(period_end)
    with tx() as conn:
        previous = conn.execute(
            "SELECT version,correction_audit_id FROM report_archive "
            "WHERE report_type=? AND dept=? AND period_start=? AND period_end=?",
            (report_type, dept, start, end),
        ).fetchall()
        latest = max(previous, key=lambda row: int(row["version"])) if previous else None
        version = int(latest["version"] or 0) + 1 if latest else 1
        correction_checkpoint = conn.execute(
            "SELECT COALESCE(MAX(id),0) AS last_id FROM daily_data_correction_audit "
            "WHERE dept=? AND work_date BETWEEN ? AND ?",
            (dept, start, end),
        ).fetchone()["last_id"]
        if latest:
            if int(correction_checkpoint or 0) > int(latest["correction_audit_id"] or 0):
                note = "Reissued after historical manpower or work-hours correction"
            elif not note:
                note = "Reissued from current records"
        else:
            note = note or "Initial archived version"
        cursor = conn.execute(
            "INSERT INTO report_archive(report_type,dept,period_start,period_end,version,"
            "file_name,content,created_by,note,source_data_version,correction_audit_id) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (report_type, dept, start, end, version, file_name, sqlite3.Binary(payload),
             str(created_by), note, str(data_version()), int(correction_checkpoint or 0)),
        )
        return int(cursor.lastrowid)


def list_report_versions(admin_token, limit=100):
    _require_admin_session(admin_token)
    return query(
        "SELECT id,report_type,dept,period_start,period_end,version,file_name,created_by,note,created_at "
        "FROM report_archive ORDER BY id DESC LIMIT ?", (int(limit),)
    )


def get_report_version(admin_token, report_id):
    _require_admin_session(admin_token)
    rows = query("SELECT * FROM report_archive WHERE id=?", (int(report_id),))
    return dict(rows[0]) if rows else None


# ----------------------------------------------------------------------------
# التقرير اليومي لقسم صيانة واحد
# ----------------------------------------------------------------------------
def daily_report(dept, report_date):
    """Snapshot of jobs as they stood at the end of report_date, with that day's labor hours."""
    d = _iso(report_date)
    rows = query(
        """
        SELECT j.doc_no, j.doc_type, j.tag_no, j.equipment_name, j.location,
               j.description, j.status, j.close_reason, j.accepted_date,
               j.auto_closed_at, j.completed_at, j.start_date, j.end_date,
               j.progress, j.category, j.cat_set,
               COALESCE(j.close_note, j.remarks) AS remarks,
               COALESCE(l.spv,0) AS spv, COALESCE(l.tech,0) AS tech,
               COALESCE(l.ot,0) AS ot, COALESCE(l.cont,0) AS cont,
               COALESCE(l.workers,0) AS workers
        FROM jobs j
        LEFT JOIN (SELECT job_no, MAX(workers) workers, SUM(spv_hours) spv, SUM(tech_hours) tech,
                          SUM(ot_hours) ot, SUM(cont_hours) cont
                   FROM labor_log WHERE work_date=? GROUP BY job_no) l
               ON l.job_no = j.doc_no
        WHERE j.exec_dept=? AND j.doc_date<=?
        ORDER BY j.doc_date, j.doc_no
        """, (d, dept, d))
    doc_nos = [r["doc_no"] for r in rows]
    history = {}
    if doc_nos:
        marks = ",".join("?" for _ in doc_nos)
        events = query(
            f"SELECT doc_no, ts, event, old_value, new_value, field, note FROM events "
            f"WHERE doc_no IN ({marks}) AND substr(ts,1,10)<=? "
            "AND event IN ('JOB_STATUS','JOB_PROGRESS','JOB_RETURNED','JOB_PENDING',"
            "'WO_MATERIALS_UNAVAILABLE','JOB_STARTED','JOB_REOPENED','JOB_ACCEPTED',"
            "'JC_CLOSED_BY_PRODUCTION','JC_CLOSED_PLN','JC_AUTO_CLOSED') ORDER BY ts, id",
            (*doc_nos, d),
        )
        for event in events:
            history.setdefault(event["doc_no"], []).append(event)

    for r in rows:
        events = history.get(r["doc_no"], [])
        # Replay events in order rather than independently taking the last status
        # and progress values. A requester return is a later state transition:
        # it reopens the job and caps its progress at 90%, including legacy returns
        # that did not store old/new values as separate progress events.
        # Job Cards are Open when issued; they do not use WO Pending/In Progress states.
        status = "O" if r["doc_type"] == "JC" else "P"
        progress = 0
        completion = None
        accepted_event_found = False
        accepted_at = None
        for event in events:
            event_name = event["event"]
            if event_name == "JOB_STATUS":
                next_status = event.get("new_value") or status
                status = next_status
                if status == "C":
                    completion = event["ts"][:10]
                    progress = 100
                else:
                    completion = None
                    if accepted_event_found:
                        accepted_at = None
            elif event_name == "JOB_ACCEPTED":
                accepted_event_found = True
                accepted_at = event.get("ts")
            elif event_name == "JOB_REOPENED" and accepted_event_found:
                accepted_at = None
            elif event_name == "JOB_PROGRESS":
                try:
                    progress = int(str(event.get("new_value") or "0").rstrip("%"))
                except (TypeError, ValueError):
                    progress = 0
            elif event_name == "JOB_RETURNED":
                status = "O"
                progress = min(progress, 90)
                completion = None
                if accepted_event_found:
                    accepted_at = None
            elif event_name in ("JC_CLOSED_BY_PRODUCTION", "JC_CLOSED_PLN", "JC_AUTO_CLOSED"):
                status = "C"
                completion = event["ts"][:10]

        if r["doc_type"] == "WO":
            if accepted_event_found:
                r["accepted_date"] = str(accepted_at)[:10] if accepted_at else None
                r["auto_closed_at"] = None
            else:
                stored_acceptance = r.get("accepted_date")
                stored_auto_close = r.get("auto_closed_at")
                r["accepted_date"] = (
                    stored_acceptance
                    if stored_acceptance and str(stored_acceptance)[:10] <= d
                    else None
                )
                r["auto_closed_at"] = (
                    stored_auto_close
                    if stored_auto_close and str(stored_auto_close)[:10] <= d
                    else None
                )
            if status != "C":
                r["close_reason"] = None

        if r["doc_type"] == "JC":
            progress = None
            # Legacy JC closures may predate the dedicated closure event. Reconstruct
            # their effective date from the persisted closure fields without changing
            # the database or affecting dates before the closure.
            if status != "C" and r["status"] == "C":
                legacy_closed_at = (
                    r.get("auto_closed_at") or r.get("completed_at")
                    or r.get("end_date") or r.get("doc_date")
                )
                legacy_close_date = str(legacy_closed_at)[:10] if legacy_closed_at else None
                if legacy_close_date and legacy_close_date <= d:
                    status = "C"
                    completion = legacy_close_date

        # WO history starts Pending; JC history starts Open. Never use today's
        # mutable row as history except for legacy JC closures lacking an event.
        r["status"] = status or ("O" if r["doc_type"] == "JC" else "P")
        if r["doc_type"] == "WO":
            from datetime import datetime as _datetime
            from services.work_order_state import (
                active_pending_event, active_pending_since, work_order_state,
            )
            from services.work_order_suspensions import suspension_threshold_at
            report_cutoff = _datetime.combine(
                date.fromisoformat(d), _datetime.max.time()
            )
            threshold_days = suspension_threshold_at(sys.modules[__name__], report_cutoff)
            r["status_label"] = work_order_state(
                r, active_pending_since(events), active_pending_event(events),
                long_suspended_after_days=threshold_days,
                as_of=report_cutoff,
            )[0]
        r["progress"] = (None if r["doc_type"] == "JC"
                         else 100 if r["status"] == "C" else progress)
        r["end_date"] = completion if r["status"] == "C" else None
        if r.get("start_date") and r["start_date"] > d:
            r["start_date"] = None
        r["equip"] = equipment_label(r["tag_no"], r["equipment_name"], r["location"])
        if not r["cat_set"]:
            r["category"] = ""
    return rows

def stats(doc_type=None):
    """doc_type='WO' لتقارير التخطيط العامة (بطاقات العمل السريع لا تمر على التخطيط)."""
    if doc_type:
        return query("SELECT exec_dept, status, COUNT(*) AS n FROM jobs WHERE doc_type=? "
                     "GROUP BY exec_dept, status", (doc_type,))
    return query("SELECT exec_dept, status, COUNT(*) AS n FROM jobs "
                 "GROUP BY exec_dept, status")


# ----------------------------------------------------------------------------
# المراحل والملخصات حسب الدور
# ----------------------------------------------------------------------------
STEP_NAMES = ["Submitted", "Under Review", "Processing Documents", "Execution", "Completed", "Closed"]


def open_sr_count(job_no):
    return query("SELECT COUNT(*) n FROM service_requests WHERE job_no=? AND status!='C'",
                 (job_no,))[0]["n"]


def job_stage(j, open_sr=0):
    """Return a requester-facing stage; Job Cards have only open/closed outcomes."""
    if j["doc_type"] == "JC":
        if j["status"] == "C":
            reason = str(j.get("close_reason") or "").strip()
            reason_key = reason.upper().replace(" ", "_")
            legacy_auto = (
                reason_key in {"AUTO", "AUTO_CLOSED", "AUTOMATIC"}
                or "AUTOMATIC" in reason_key
                or "END_OF_DAY" in reason_key
                or "NOT_COMPLETED_BY_END_OF_DAY" in reason_key
                or bool(j.get("auto_closed_at"))
            )
            if legacy_auto:
                return 6, "Closed automatically — legacy historical record"
            if reason:
                return 6, "Closed — legacy historical record"
            return 6, "Closed by Production"
        return 4, "Open"
    if j["status"] == "C":
        if j.get("auto_closed_at"):
            return 6, "Closed administratively — requester did not confirm acceptance"
        if j.get("accepted_date"):
            return 6, "Closed — work accepted"
        return 5, "Execution completed — awaiting requester acceptance"
    if j["status"] == "O":
        return 4, f"In Progress ({j.get('progress') or 0}%)"
    if open_sr:
        return 3, "Awaiting supporting service (SR)"
    if j["doc_type"] == "WO":
        return 3, ("Ready for execution (materials confirmed)" if j.get("stock_checked")
                   else "Work Order issued — awaiting supervisor inspection")
    return 3, "Job Card issued — awaiting execution"


def wr_stage(w, job=None, open_sr=0, sr=None):
    s_ = w["status"]
    if w.get("accepted_date"):
        return 6, "Closed — accepted by requesting department"
    if s_ == "SERVICE":
        if sr and sr["status"] == "C":
            return 6, "Required service completed (" + sr["doc_no"] + ")"
        if sr and sr["status"] == "O":
            return 4, "Service in progress (" + sr["doc_no"] + ")"
        return 3, "Converted to Service Request" + (f" ({sr['doc_no']})" if sr else "")
    if s_ == "REJECTED":
        return 0, "Rejected — " + (w.get("reject_reason") or "")
    if s_ == "RETURNED":
        return 0, "Returned for correction — " + (w.get("reject_reason") or "")
    if s_ == "CANCELLED":
        return 0, "Cancelled — " + (w.get("reject_reason") or "")
    if s_ == "NEW":
        return 1, "Submitted — awaiting Planning review"
    if s_ == "STUDY":
        return 2, "Under review by Planning"
    if job:
        return job_stage(job, open_sr)
    return 3, "Processing Documents"


def _tir_step(tir):
    if tir.get("sent_at"):
        return 5, "Completed — Awaiting Requester Closure"
    if tir["status"] == "C":
        return 4, "Inspection report completed — awaiting Planning dispatch"
    if tir["status"] == "O":
        return 4, "Inspection in progress"
    return 3, "Inspection Request issued — awaiting Inspection"


def _sr_step(sr):
    if sr["status"] == "C":
        if not sr.get("accepted_date"):
            owner = "Inspection" if sr.get("requesting_dept") == "INSP" else "requester"
            return 5, f"Service completed — awaiting {owner} acceptance ({sr['doc_no']})"
        return 6, f"Service accepted ({sr['doc_no']})"
    if sr["status"] == "O":
        return 4, f"Service in progress ({sr['doc_no']})"
    return 3, f"Service Request awaiting execution ({sr['doc_no']})"


def wr_children(wr_no):
    """كل أوامر العمل وطلبات الخدمة الصادرة على طلب عمل واحد (قد تتعدد أثناء التنفيذ)."""
    return (query("SELECT * FROM jobs WHERE wr_no=? ORDER BY doc_no", (wr_no,)),
            query("SELECT * FROM service_requests WHERE wr_no=? ORDER BY doc_no", (wr_no,)))


def _open_sr_map():
    return {r["job_no"]: r["n"] for r in query(
        "SELECT job_no, COUNT(*) n FROM service_requests"
        " WHERE status!='C' AND job_no IS NOT NULL GROUP BY job_no")}


def my_items(dept, only=None):
    """ما أصدره القسم: طلبات العمل وبطاقات العمل السريع، مع مرحلة كل منها. للطلب أكثر من مستند → المرحلة هي الأقل تقدماً.
    only=رقم طلب عمل: يُرجع ذلك الطلب وحده (بدون بطاقات JC). كل البيانات تُجلب بعدد ثابت من الاستعلامات."""
    par = [dept]
    cond = wcond = ""
    if only:
        cond, wcond = " AND doc_no=?", " AND w.doc_no=?"
        par.append(only)
    wrs = query("SELECT * FROM work_requests WHERE requesting_dept=?" + cond +
                " ORDER BY doc_date DESC, doc_no DESC", par)
    open_sr = _open_sr_map()
    jobs_by, srs_by, tirs_by = {}, {}, {}
    if wrs:
        for j in query("SELECT j.* FROM jobs j JOIN work_requests w ON w.doc_no=j.wr_no"
                       " WHERE w.requesting_dept=?" + wcond + " ORDER BY j.doc_no", par):
            jobs_by.setdefault(j["wr_no"], []).append(j)
        for s_ in query("SELECT s.* FROM service_requests s JOIN work_requests w"
                        " ON w.doc_no=s.wr_no WHERE w.requesting_dept=?" + wcond +
                        " ORDER BY s.doc_no", par):
            srs_by.setdefault(s_["wr_no"], []).append(s_)
        wr_numbers = [row["doc_no"] for row in wrs]
        marks = ",".join("?" for _ in wr_numbers)
        for tir in query(
            "SELECT ir.* FROM inspection_reports ir WHERE ir.wr_no IN (" + marks + ") "
            "OR ir.job_no IN (SELECT doc_no FROM jobs WHERE wr_no IN (" + marks + ")) "
            "ORDER BY ir.doc_no",
            tuple(wr_numbers + wr_numbers),
        ):
            parent_wr = tir.get("wr_no")
            if not parent_wr and tir.get("job_no"):
                for wr_no, related_jobs in jobs_by.items():
                    if any(job["doc_no"] == tir["job_no"] for job in related_jobs):
                        parent_wr = wr_no
                        break
            if parent_wr:
                tirs_by.setdefault(parent_wr, []).append(tir)
    out = []
    for w in wrs:
        jobs = jobs_by.get(w["doc_no"], [])
        srs = srs_by.get(w["doc_no"], [])
        tirs = tirs_by.get(w["doc_no"], [])
        if w.get("accepted_date") or w["status"] in ("REJECTED", "CANCELLED"):
            step, label = wr_stage(w)
            progress = 100 if w.get("accepted_date") else 0
            awaiting, awaiting_sr = [], []
            docs = [j["doc_no"] for j in jobs] + [s_["doc_no"] for s_ in srs] + [t["doc_no"] for t in tirs]
        elif jobs or srs or tirs:
            cands = (
                [job_stage(j, open_sr.get(j["doc_no"], 0)) for j in jobs]
                + [_sr_step(s_) for s_ in srs]
                + [_tir_step(t) for t in tirs]
            )
            step, label = min(cands, key=lambda c: c[0])
            # The parent Work Request can generate WO, SR, TIR, or several document types.
            # Keep stage 3 generic; each child document retains its own specific label.
            if step == 3:
                label = "Processing Documents"
            if len(cands) > 1:
                label += f" — (+{len(cands) - 1} additional document(s))"
            parts = (
                [100 if j["status"] == "C" else (j["progress"] or 0) for j in jobs]
                + [100 if s_["status"] == "C" else (s_.get("progress") or 0) for s_ in srs]
                + [100 if t.get("sent_at") else 90 if t["status"] == "C" else 80 if t["status"] == "O" else 0 for t in tirs]
            )
            progress = round(sum(parts) / len(parts)) if parts else 0
            awaiting = [j["doc_no"] for j in jobs if job_stage(j)[0] == 5]
            awaiting_sr = [s_["doc_no"] for s_ in srs if _sr_step(s_)[0] == 5]
            docs = [j["doc_no"] for j in jobs] + [s_["doc_no"] for s_ in srs] + [t["doc_no"] for t in tirs]
        else:
            step, label = wr_stage(w)
            progress, awaiting, awaiting_sr, docs = 0, [], [], []
        out.append({"kind": "WR", "doc_no": w["doc_no"], "doc_date": w["doc_date"],
                    "tag_no": w["tag_no"], "equipment_name": w["equipment_name"],
                    "location": w["location"], "description": w["description"],
                    "exec_dept": w["exec_dept"], "job_no": ", ".join(docs) or None,
                    "step": step, "stage": label, "progress": progress,
                    "awaiting": awaiting, "awaiting_sr": awaiting_sr,
                    "parent_job": w["parent_job"],
                    "need": w["need"], "plan_code": w["plan_code"], "priority": w.get("priority") or "Normal",
                    "notes": w.get("notes") or ""})
    if only:
        return out
    for j in query("SELECT * FROM jobs WHERE doc_type='JC' AND requesting_dept=?"
                   " ORDER BY doc_date DESC, doc_no DESC", (dept,)):
        step, label = job_stage(j, open_sr.get(j["doc_no"], 0))
        out.append({"kind": "JC", "doc_no": j["doc_no"], "doc_date": j["doc_date"],
                    "tag_no": j["tag_no"], "equipment_name": j["equipment_name"],
                    "location": j["location"], "description": j["description"],
                    "exec_dept": j["exec_dept"], "job_no": j["doc_no"],
                    "step": step, "stage": label, "progress": None,
                    "awaiting": [], "awaiting_sr": [],
                    "parent_job": None,
                    "need": None, "plan_code": None, "priority": j.get("priority") or "Normal",
                    "notes": j.get("notes") or j.get("remarks") or ""})
    out.sort(key=lambda r: (r["doc_date"], r["doc_no"]), reverse=True)
    return out


def awaiting_count(dept):
    """عدد الأعمال المكتملة بانتظار استلام قسم الإنتاج/الصيانة الطالب (للشارة العلوية) باستعلام واحد."""
    return query(
        "SELECT (SELECT COUNT(DISTINCT j.wr_no) FROM jobs j JOIN work_requests w"
        "  ON w.doc_no=j.wr_no WHERE w.requesting_dept=? AND w.status IN ('CONVERTED','SERVICE')"
        "  AND j.status='C' AND j.accepted_date IS NULL AND j.auto_closed_at IS NULL)"
        " + (SELECT COUNT(*) FROM service_requests s WHERE s.status='C' AND s.accepted_date IS NULL"
        "  AND s.requesting_dept=?) AS n",
        (dept, dept))[0]["n"]


def new_wo_count(dept):
    """عدد أوامر العمل الجديدة بانتظار تأكيد جاهزية التنفيذ (للشارة العلوية)."""
    return query(
        "SELECT COUNT(*) n FROM jobs j WHERE j.exec_dept=? AND j.status='P'"
        " AND j.doc_type='WO' AND j.stock_checked=0"
        " AND NOT EXISTS (SELECT 1 FROM service_requests s"
        " WHERE s.job_no=j.doc_no AND s.status!='C')"
        " AND NOT EXISTS (SELECT 1 FROM events e WHERE e.doc_no=j.doc_no"
        " AND e.event='JOB_PENDING' AND (e.field='Material availability'"
        " OR e.field LIKE 'Execution readiness:%')"
        " AND NOT EXISTS (SELECT 1 FROM events resumed WHERE resumed.doc_no=e.doc_no"
        " AND resumed.event IN ('JOB_STARTED','JOB_REOPENED') AND resumed.id>e.id))",
        (dept,))[0]["n"]


def related_docs(doc_no):
    """Return every document in the same WR/WO/SR/inspection/Work Group chain."""
    docs, pending = [], [doc_no]
    seen = set()
    while pending:
        current = pending.pop(0)
        if not current or current in seen:
            continue
        seen.add(current)
        docs.append(current)
        linked = []

        if current.startswith("WG-"):
            linked += [r["doc_no"] for r in query(
                "SELECT doc_no FROM work_requests WHERE group_no=? UNION "
                "SELECT doc_no FROM jobs WHERE group_no=?",
                (current, current))]
            linked += [r["note"] for r in query(
                "SELECT note FROM events WHERE doc_no=? AND event IN ('WG_LINKED','WG_UNLINKED')",
                (current,)) if (r.get("note") or "").startswith("WR-")]
        elif current.startswith("WR-"):
            linked += [r["doc_no"] for r in query(
                "SELECT doc_no FROM jobs WHERE wr_no=? UNION "
                "SELECT doc_no FROM service_requests WHERE wr_no=? UNION "
                "SELECT doc_no FROM inspection_reports WHERE wr_no=?",
                (current, current, current))]
            row = query(
                "SELECT parent_job, linked_wo, linked_sr, group_no, src_tir, src_jc "
                "FROM work_requests WHERE doc_no=?", (current,))
            if row:
                linked += [row[0][k] for k in
                           ("parent_job", "linked_wo", "linked_sr", "group_no", "src_tir", "src_jc")
                           if row[0][k]]
            # Preserve source-document links if a follow-up WR is later reassigned.
            linked += [r["note"] for r in query(
                "SELECT note FROM events WHERE doc_no=? "
                "AND event IN ('WR_FROM_TIR','WR_FROM_JC')",
                (current,)) if (r.get("note") or "").startswith(("TIR-", "INSP-", "JC-"))]
            linked += [r["doc_no"] for r in query(
                "SELECT doc_no FROM events WHERE doc_no LIKE 'WG-%' "
                "AND event IN ('WG_LINKED','WG_UNLINKED') AND note=?",
                (current,))]
        elif current.startswith(("WO-", "JC-")):
            row = query("SELECT wr_no, group_no FROM jobs WHERE doc_no=?", (current,))
            if row:
                linked += [row[0][k] for k in ("wr_no", "group_no") if row[0][k]]
            linked += [r["doc_no"] for r in query(
                "SELECT doc_no FROM service_requests WHERE job_no=? UNION "
                "SELECT doc_no FROM inspection_reports WHERE job_no=?",
                (current, current))]
            linked += [r["doc_no"] for r in query(
                "SELECT doc_no FROM work_requests WHERE parent_job=? OR src_jc=? OR linked_wo=?",
                (current, current, current))]
            # Event links retain the earlier JC relationship after src_jc changes.
            linked += [r["doc_no"] for r in query(
                "SELECT doc_no FROM events WHERE event='WR_FROM_JC' AND note=?",
                (current,))]
        elif current.startswith("SR-"):
            row = query("SELECT wr_no, job_no FROM service_requests WHERE doc_no=?", (current,))
            if row:
                linked += [row[0][k] for k in ("wr_no", "job_no") if row[0][k]]
            # Resolve legacy WR-to-SR pointers when the SR row has no wr_no.
            linked += [r["doc_no"] for r in query(
                "SELECT doc_no FROM work_requests WHERE linked_sr=?", (current,))]
        elif current.startswith(("TIR-", "INSP-")):
            row = query("SELECT wr_no, job_no FROM inspection_reports WHERE doc_no=?", (current,))
            if row:
                linked += [row[0][k] for k in ("wr_no", "job_no") if row[0][k]]
            linked += [r["doc_no"] for r in query(
                "SELECT doc_no FROM work_requests WHERE src_tir=?", (current,))]
            # Event links retain the earlier TIR relationship after src_tir changes.
            linked += [r["doc_no"] for r in query(
                "SELECT doc_no FROM events WHERE event='WR_FROM_TIR' AND note=?",
                (current,))]

        pending.extend(x for x in linked if x and x not in seen)

    return docs


def timeline(doc_no):
    """Return chronological activity recorded for this document only."""
    if not doc_no:
        return []
    rows = query(
        "SELECT * FROM events WHERE doc_no=? ORDER BY ts, id",
        (doc_no,),
    )

    # Hide only legacy duplicate events recorded on this same document.
    # Related documents remain linked through related_docs(), but their events
    # are intentionally excluded from this document's activity timeline.
    mirrored = {
        "TIR_ISSUED": lambda row: row["doc_no"].startswith("WR-"),
        "TIR_SUBMITTED": lambda row: row["doc_no"].startswith("WR-"),
        "TIR_STUDIED": lambda row: row["doc_no"].startswith("WR-"),
        "TIR_SENT": lambda row: row["doc_no"].startswith("WR-"),
        "WR_FROM_TIR": lambda row: row["doc_no"].startswith(("TIR-", "INSP-")),
        "WR_FROM_JC": lambda row: row["doc_no"].startswith("JC-"),
    }
    mirrored_status = {
        "JOB_STATUS": {"JOB_STARTED", "JOB_PENDING", "JOB_COMPLETED", "JOB_REOPENED"},
        "SR_STATUS": {"SR_PENDING", "SR_COMPLETED"},
    }
    specific = {}
    for row in rows:
        specific.setdefault((row["doc_no"], row["event"]), []).append(row["id"])
    visible = []
    for row in rows:
        if row["event"] in mirrored and mirrored[row["event"]](row):
            continue
        paired_events = mirrored_status.get(row["event"], set())
        max_gap = 2 if row["event"] == "JOB_STATUS" else 1
        is_paired = any(
            0 < event_id - row["id"] <= max_gap
            for event in paired_events
            for event_id in specific.get((row["doc_no"], event), ())
        )
        if is_paired:
            continue
        visible.append(row)
    return visible


def _parse(ts):
    try:
        return datetime.strptime(ts, "%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return None


def planning_overview(today=None):
    today = today or NOW_FN().date()
    new_wr = query("SELECT * FROM work_requests WHERE status IN ('NEW','STUDY')"
                   " ORDER BY doc_date, doc_no")
    open_sr = query("SELECT * FROM service_requests WHERE status!='C' OR accepted_date IS NULL"
                    " ORDER BY doc_date, doc_no")
    sr_by_job = {}
    for r in open_sr:
        if r["job_no"]:
            sr_by_job[r["job_no"]] = sr_by_job.get(r["job_no"], 0) + 1
    open_wo = query("SELECT * FROM jobs WHERE doc_type='WO' AND status!='C'"
                    " ORDER BY doc_date, doc_no")
    for j in open_wo:
        j["step"], j["stage"] = job_stage(j, sr_by_job.get(j["doc_no"], 0))
        j["age"] = (today - date.fromisoformat(j["doc_date"])).days
        j["open_sr"] = sr_by_job.get(j["doc_no"], 0)
    resp = []
    for w in query("SELECT submitted_at, reviewed_at FROM work_requests"
                   " WHERE reviewed_at IS NOT NULL"):
        a, b = _parse(w["submitted_at"]), _parse(w["reviewed_at"])
        if a and b:
            resp.append((b - a).total_seconds() / 3600)
    all_wo = query("SELECT category FROM jobs WHERE doc_type='WO'")
    planned = sum(1 for j in all_wo if j["category"] in ("PM", "PD"))
    return {
        "new_wr": new_wr, "open_wo": open_wo, "open_sr": open_sr,
        "avg_response_h": round(sum(resp) / len(resp), 1) if resp else None,
        "planned_pct": round(100 * planned / len(all_wo)) if all_wo else None,
        "backlog_hours": sum(j["est_hours"] or 0 for j in open_wo),
        "aged": sum(1 for j in open_wo if j["age"] > 14),
    }


def maint_overview(dept, today=None):
    """أعمال قسم الصيانة: جديدة / جاهزة / بانتظار خدمة / مستمرة / بانتظار استلام."""
    today = today or NOW_FN().date()
    sr_by_job = {}
    for r in query("SELECT job_no FROM service_requests WHERE status!='C' AND job_no IS NOT NULL"):
        sr_by_job[r["job_no"]] = sr_by_job.get(r["job_no"], 0) + 1
    groups = {"new": [], "ready": [], "waiting_sr": [], "in_progress": [], "awaiting": []}
    for j in query("SELECT * FROM jobs WHERE exec_dept=? AND (status!='C' OR "
                   "(accepted_date IS NULL AND auto_closed_at IS NULL))"
                   " ORDER BY doc_date, doc_no", (dept,)):
        n_sr = sr_by_job.get(j["doc_no"], 0)
        j["step"], j["stage"] = job_stage(j, n_sr)
        j["age"] = (today - date.fromisoformat(j["doc_date"])).days
        if j["status"] == "C":
            groups["awaiting"].append(j)
        elif j["status"] == "O":
            groups["in_progress"].append(j)
        elif n_sr:
            groups["waiting_sr"].append(j)
        elif j["doc_type"] == "WO" and not j["stock_checked"]:
            groups["new"].append(j)
        else:
            groups["ready"].append(j)
    return groups


# ----------------------------------------------------------------------------
# الأعمال الرئيسية (Work Groups): ربط الطلبات والأوامر وحساب النسبة العامة
# الترقيم: WG-PLN-yy-nnn  (التخطيط هو الجهة المصدرة)
# ----------------------------------------------------------------------------
def _link_wr(conn, wr_no, group_no, actor=None):
    """يربط طلب عمل بعمل رئيسي (group_no=None لفك الربط). الربط يكون بطلب العمل فقط؛
    أوامر العمل وطلبات الخدمة والتفتيش تتبع العمل الرئيسي من خلال طلبها."""
    if actor != "PLN":
        raise ValueError("Only Planning can link or unlink Work Requests to Work Groups")
    if not (wr_no or "").startswith("WR-"):
        raise ValueError("Only the Work Request (WR) can be linked to a Work Group")
    w = conn.execute("SELECT status, group_no, accepted_date FROM work_requests WHERE doc_no=?",
                     (wr_no,)).fetchone()
    if not w:
        raise ValueError("Work Request does not exist")
    old_group = w["group_no"]
    new_group = group_no or None
    if old_group == new_group:
        return
    if w["status"] in ("REJECTED", "CLOSED") or w["accepted_date"]:
        raise ValueError("Closed Work Requests cannot be changed or linked to a Work Group")
    if new_group:
        g = conn.execute("SELECT status FROM work_groups WHERE group_no=?",
                         (new_group,)).fetchone()
        if not g:
            raise ValueError("Work Group does not exist")
        if g["status"] == "C":
            raise ValueError("Work Group is complete and closed; no further links can be added")
        if w["status"] == "REJECTED":
            raise ValueError("Rejected Work Requests cannot be linked to a Work Group")

    conn.execute("UPDATE work_requests SET group_no=? WHERE doc_no=?", (new_group, wr_no))
    conn.execute("UPDATE jobs SET group_no=? WHERE wr_no=?", (new_group, wr_no))
    if old_group:
        log_event(conn, old_group, "WG_UNLINKED", actor or "PLN", wr_no,
                  field="Work Group", old_value=old_group,
                  new_value=new_group or "Unassigned")
    if new_group:
        log_event(conn, new_group, "WG_LINKED", actor or "PLN", wr_no,
                  field="Work Group", old_value=old_group or "Unassigned",
                  new_value=new_group)


def create_group(doc_date, title, requesting_dept=None, tag_no=None,
                 equipment_name=None, location=None, remarks=None, actor=None,
                 wr_nos=(), notes=None):
    """عمل رئيسي جديد؛ يُربط عند الإنشاء بطلبات عمل (WR) فقط."""
    if actor != "PLN":
        raise ValueError("Only Planning can create Work Groups")
    _require_daily_workday_type(_today(), actor, "creating Work Groups")
    doc_date = _today()   # تاريخ الإصدار مثبّت على تاريخ اليوم ولا يُعدَّل
    if not _clean(title):
        raise ValueError("Work title is required")
    with tx() as conn:
        no = _next_number(conn, "WG", "PLN", _as_date(doc_date))
        conn.execute(
            "INSERT INTO work_groups(group_no,title,doc_date,requesting_dept,tag_no,"
            "equipment_name,location,remarks,notes) VALUES(?,?,?,?,?,?,?,?,?)",
            (no, _clean(title), _iso(doc_date), requesting_dept, _clean(tag_no) or None,
             _clean(equipment_name), _clean(location), remarks, _clean(notes) or _clean(remarks) or None))
        log_event(conn, no, "WG_CREATED", actor or "PLN", _clean(title))
        for wr_no in wr_nos or ():
            _link_wr(conn, wr_no, no, actor)
    return no


def link_to_group(wr_no, group_no, actor=None):
    """يربط طلب عمل بعمل رئيسي (group_no=None لفك الربط)."""
    _require_daily_workday_type(_today(), actor, "linking Work Requests to Work Groups")
    with tx() as conn:
        _link_wr(conn, wr_no, group_no, actor)


def calc_progress(jobs):
    """النسبة العامة = متوسط مرجّح بالزمن التقديري: Σ(w·p)/Σw
    المستند المكتمل p=100. المستند بلا تقدير يأخذ متوسط أوزان المستندات الأخرى (أو 1)."""
    if not jobs:
        return 0
    known = [j["est_hours"] for j in jobs if (j.get("est_hours") or 0) > 0]
    fallback = sum(known) / len(known) if known else 1
    ws = [j["est_hours"] if (j.get("est_hours") or 0) > 0 else fallback for j in jobs]
    ps = [100 if j["status"] == "C" else (j.get("progress") or 0) for j in jobs]
    return int(round(sum(w * p for w, p in zip(ws, ps)) / sum(ws)))


_STEP_PCT = {"C": 100, "O": 50}


def _wr_docs(upto=None, today=None):
    """كل المستندات الصادرة على طلبات العمل (أمر عمل WO / طلب خدمة SR / طلب تفتيش TIR)
    مجمّعة برقم طلب العمل وبصيغة موحّدة. today يضيف ساعات ذلك اليوم وعلامات الإغلاق."""
    d = _iso(today) if today else None
    cond, par = (" AND doc_date<=?", (_iso(upto),)) if upto else ("", ())
    job_hrs, sr_hrs = {}, {}
    if d:
        job_hrs = {r["job_no"]: r["mh"] for r in query(
            "SELECT job_no, SUM(spv_hours+tech_hours+ot_hours+cont_hours) mh"
            " FROM labor_log WHERE work_date=? GROUP BY job_no", (d,))}
        sr_hrs = {r["sr_no"]: r["h"] for r in query(
            "SELECT sr_no, SUM(hours) h FROM sr_labor_log WHERE work_date=? GROUP BY sr_no", (d,))}
    # تاريخ إكمال طلب الخدمة الفعلي (من السجل الزمني)، وليس تاريخ «إلى» المخطط
    sr_done = {e["doc_no"]: e["day"] for e in query(
        "SELECT doc_no, MAX(substr(ts,1,10)) day FROM events"
        " WHERE event='SR_STATUS' AND note=? GROUP BY doc_no", (STATUS["C"],))}
    out = {}

    def add(wr_no, row):
        row["wr_no"] = wr_no
        row["closed_today"] = bool(d) and row.get("done_date") == d
        out.setdefault(wr_no, []).append(row)

    work_orders = query(
        "SELECT * FROM jobs WHERE wr_no IS NOT NULL AND doc_type='WO'"
        + cond + " ORDER BY doc_no", par
    )
    pending_wo_numbers = [
        row.get("doc_no") for row in work_orders
        if row.get("status") == "P" and row.get("doc_no")
    ]
    wo_events_by_doc = {}
    for offset in range(0, len(pending_wo_numbers), 400):
        chunk = pending_wo_numbers[offset:offset + 400]
        marks = ",".join("?" for _ in chunk)
        for event in query(
            f"SELECT doc_no,ts,event,new_value FROM events WHERE doc_no IN ({marks}) "
            "AND event IN ('JOB_PENDING','WO_MATERIALS_UNAVAILABLE','JOB_STARTED',"
            "'JOB_REOPENED','JOB_STATUS') ORDER BY ts,id",
            tuple(chunk),
        ):
            wo_events_by_doc.setdefault(event.get("doc_no"), []).append(event)
    try:
        suspension_threshold_days = float(get_setting("suspension_alert_days") or 14)
    except (TypeError, ValueError):
        suspension_threshold_days = 14.0
    from services.work_order_state import (
        active_pending_event, active_pending_since, work_order_state,
    )
    from datetime import datetime as _datetime

    for j in work_orders:
        history = wo_events_by_doc.get(j.get("doc_no"), [])
        status_label, status_key = work_order_state(
            j, active_pending_since(history), active_pending_event(history),
            long_suspended_after_days=suspension_threshold_days,
            as_of=_datetime.now(),
        )
        add(j["wr_no"], {
            "kind": "WO", "doc_no": j["doc_no"], "description": j["description"],
            "notes": j.get("notes") or j.get("remarks") or "",
            "dept": j["exec_dept"], "party": dept_en(j["exec_dept"]), "status": j["status"],
            "status_label": status_label, "status_key": status_key,
            "close_reason": j.get("close_reason"),
            "progress": 100 if j["status"] == "C" else (j["progress"] or 0),
            "est_hours": j["est_hours"], "start_date": j["start_date"],
            "end_date": j["end_date"], "mh_today": job_hrs.get(j["doc_no"], 0) or 0,
            "remarks": j["remarks"] or "",
            "closed": status_key == "closed",
            "accepted_date": j.get("accepted_date"), "auto_closed_at": j.get("auto_closed_at"),
            "done_date": j["end_date"] if j["status"] == "C" else None})
    for s in query("SELECT * FROM service_requests WHERE wr_no IS NOT NULL"
                   + cond + " ORDER BY doc_no", par):
        add(s["wr_no"], {
            "kind": "SR", "doc_no": s["doc_no"], "description": s["description"],
            "notes": s.get("notes") or s.get("remarks") or "",
            "dept": None, "party": SERVICE_TYPES.get(s["service_type"], s["service_type"])
                     + (f" — {s['executor']}" if s.get("executor") else ""),
            "status": s["status"], "progress": 100 if s["status"] == "C" else (s.get("progress") or 0),
            "est_hours": s["est_hours"], "start_date": s["from_date"],
            "end_date": s["to_date"] if s["status"] == "C" and s.get("accepted_date") else None,
            "mh_today": sr_hrs.get(s["doc_no"], 0) or 0, "remarks": s["remarks"] or "",
            "closed": bool(s.get("accepted_date")), "accepted_date": s.get("accepted_date"),
            "done_date": s.get("accepted_date") if s["status"] == "C" else None})
    for t in query("SELECT * FROM inspection_reports WHERE wr_no IS NOT NULL"
                   + cond + " ORDER BY doc_no", par):
        sub = (t["submitted_at"] or "")[:10]
        add(t["wr_no"], {
            "kind": "TIR", "doc_no": t["doc_no"], "notes": t.get("notes") or "",
            "description": TIR_SCOPE.get(t["scope"], t["scope"] or "")
                           + (f" — {' '.join(t['requesting_note'].split())}" if t["requesting_note"] else ""),
            "dept": "INSP", "party": dept_en("INSP"), "status": t["status"],
            "progress": (100 if t.get("sent_at") else 90 if t["status"] == "C" else _STEP_PCT.get(t["status"], 0)),
            "est_hours": None,
            "start_date": t["doc_date"], "end_date": (t.get("sent_at") or None), "mh_today": 0,
            "remarks": t["recommendations"] or "",
            "closed": bool(t["status"] == "C" and t.get("sent_at")),
            "report_count": len(tir_reports(dict(t))) or 1,
            "done_date": (t.get("sent_at") or None)})
    return out


def _wr_entry(w, ch):
    """صف طلب العمل؛ نسبة الطلب مشتقة من مستنداته، مع احترام حالة الطلب الأم."""
    wr_status = w["status"]
    sts = [c["status"] for c in ch]
    if wr_status == "CLOSED":
        overall, progress = "C", 100
    elif wr_status in ("CANCELLED", "REJECTED", "RETURNED", "NEW", "STUDY"):
        overall, progress = "P", 0
    else:
        if not ch:
            overall = "P"
        elif all(
            child.get("status") == "C" and child.get("closed", True)
            for child in ch
        ):
            overall = "C"
        elif any(s_ in ("O", "C") for s_ in sts):
            overall = "O"
        else:
            overall = "P"
        progress = calc_progress(ch) if ch else 0
    starts = [c["start_date"] for c in ch if c["start_date"]]
    ends = [c["end_date"] for c in ch if c["end_date"]]
    return {
        "kind": "WR", "key": w["doc_no"], "title": w["description"],
        "doc_date": w["doc_date"],
        "equip": equipment_label(w["tag_no"], w["equipment_name"], w["location"]),
        "requesting_dept": w["requesting_dept"], "exec_dept": w["exec_dept"],
        "wr_status": wr_status, "status": overall, "group_no": w["group_no"],
        "reject_reason": w["reject_reason"], "cancelled_date": w.get("cancelled_date"),
        "accepted_date": w.get("accepted_date"),
        "accepted_by": w.get("accepted_by"), "notes": w.get("notes") or "", "children": ch,
        "progress": progress,
        "mh_today": sum(c["mh_today"] for c in ch),
        "start_date": min(starts) if starts else None,
        "end_date": max(ends) if overall == "C" and ends else None}


def suggest_group_status(docs, wrs=()):
    """حالة المجموعة مشتقة من طلباتها؛ الملغى خارج نطاق التنفيذ والمرتجع/الجديد يمنع الاكتمال."""
    if not wrs:
        # Backward-compatible document-only use; group summaries pass their WR rows.
        if docs and all(x["status"] == "C" and x.get("closed", True) for x in docs):
            return "C"
        if any(x["status"] in ("O", "C") or (x.get("progress") or 0) > 0 for x in docs):
            return "O"
        return "P"
    active_wrs = [w for w in wrs if w.get("wr_status") not in ("CANCELLED", "REJECTED")]
    if not active_wrs:
        return "P"
    if any(w.get("wr_status") in ("NEW", "STUDY", "RETURNED") for w in active_wrs):
        return "P"
    if all(
        w.get("wr_status") == "CLOSED"
        or (w.get("status") == "C" and (w.get("progress") or 0) >= 100)
        for w in active_wrs
    ):
        return "C"
    if any((w.get("progress") or 0) > 0 or w.get("status") == "O" for w in active_wrs):
        return "O"
    return "P"


def _group_summary(ents):
    """تجميع نسب WR الحالية؛ الطلب الملغى يحتفظ بسجله لكنه لا يدخل في مقام النسبة."""
    docs = [c for e in ents for c in e["children"]]
    active_wrs = [e for e in ents if e.get("wr_status") not in ("CANCELLED", "REJECTED")]
    status = suggest_group_status(docs, ents)
    progress = (
        int(round(sum(int(e.get("progress") or 0) for e in active_wrs) / len(active_wrs)))
        if active_wrs else 0
    )
    active_docs = [c for e in active_wrs for c in e["children"]]
    starts = [c["start_date"] for c in active_docs if c["start_date"]]
    dones = [c["done_date"] for c in active_docs if c.get("done_date")]
    return {"docs": docs, "status": status, "progress": progress,
            "start_date": min(starts) if starts else None,
            "end_date": max(dones) if status == "C" and dones else None}


def group_members(group_no):
    """طلبات العمل المرتبطة بالعمل الرئيسي، لكلٍّ منها مستنداته (WO/SR/TIR) في children."""
    wrs = query("SELECT * FROM work_requests WHERE group_no=? ORDER BY doc_date, doc_no",
                (group_no,))
    docs = _wr_docs()
    return [_wr_entry(w, docs.get(w["doc_no"], [])) for w in wrs]


def list_groups(include_closed=False):
    out = []
    docs_all = _wr_docs()
    for g in query("SELECT * FROM work_groups ORDER BY doc_date DESC, group_no DESC"):
        wrs = [_wr_entry(w, docs_all.get(w["doc_no"], [])) for w in query(
            "SELECT * FROM work_requests WHERE group_no=? ORDER BY doc_date, doc_no",
            (g["group_no"],))]
        sm = _group_summary(wrs)
        g["wrs"], g["docs"] = wrs, sm["docs"]
        g["status"] = g["suggested"] = sm["status"]          # مشتقة من الأعمال المرتبطة
        g["progress"] = sm["progress"]
        g["start_date"], g["end_date"] = sm["start_date"], sm["end_date"]
        g["depts"] = sorted({c["dept"] for c in sm["docs"] if c["dept"]})
        if g["status"] == "C" and not include_closed:
            continue
        out.append(g)
    return out


# ----------------------------------------------------------------------------
# التقرير اليومي للتخطيط: العمل الرئيسي (إن وُجد) ← طلب العمل ← أوامر العمل
# وطلبات الخدمة وطلبات التفتيش. حالة العمل الرئيسي ونسبته له وحده: اكتمال أمر
# لا يعني اكتمال العمل ما دامت فيه مستندات أخرى لم تكتمل.
# ----------------------------------------------------------------------------
def _apply_daily_historical_state(docs, report_day, events):
    """Replay document events to project WO/SR/TIR status and progress at report-day end."""
    by_doc = {}
    for event in events:
        by_doc.setdefault(event["doc_no"], []).append(event)

    for rows in docs.values():
        for row in rows:
            kind = row["kind"]
            status = "P"
            progress = 0
            completion = None
            accepted_event_found = False
            accepted_at = None
            tir_report_states = {}
            tir_report_submitted_dates = {}
            tir_report_sent_dates = {}

            for event in by_doc.get(row["doc_no"], []):
                name = event["event"]
                event_day = str(event.get("ts") or "")[:10] or None

                if kind == "WO":
                    if name == "JOB_STATUS":
                        status = event.get("new_value") or status
                        if status == "C":
                            completion = event_day
                            progress = 100
                        else:
                            completion = None
                            if accepted_event_found:
                                accepted_at = None
                    elif name == "JOB_ACCEPTED":
                        accepted_event_found = True
                        accepted_at = event_day
                    elif name == "JOB_PROGRESS":
                        try:
                            progress = int(str(event.get("new_value") or "0").rstrip("%"))
                        except (TypeError, ValueError):
                            pass
                    elif name == "JOB_RETURNED":
                        status = "O"
                        progress = min(progress, 90)
                        completion = None
                        if accepted_event_found:
                            accepted_at = None
                    elif name == "JOB_REOPENED" and accepted_event_found:
                        accepted_at = None

                elif kind == "SR":
                    if name == "SR_STATUS":
                        status = event.get("new_value") or status
                        if status == "C":
                            completion = event_day
                            progress = 100
                        else:
                            completion = None
                    elif name == "SR_PROGRESS":
                        try:
                            progress = int(str(event.get("new_value") or "0").rstrip("%"))
                        except (TypeError, ValueError):
                            pass
                    elif name == "SR_RETURNED":
                        status = "O"
                        progress = min(progress, 90)
                        completion = None

                elif kind == "TIR":
                    is_form_status = name == "TIR_FORM_SAVED" and event.get("field") == "Status"
                    if name == "TIR_STATUS" or is_form_status:
                        next_status = event.get("new_value") or status
                        if next_status in ("P", "O", "C"):
                            status = next_status
                            completion = event_day if status == "C" else None
                            progress = _STEP_PCT.get(status, 0)
                    elif name in ("TIR_SUBMITTED", "TIR_SENT"):
                        report_id = event.get("field") or "LEGACY"
                        if report_id in ("Report status", "Status"):
                            report_id = "LEGACY"
                        if not str(report_id).startswith(("TIR-", "INSP-")):
                            report_id = "LEGACY"
                        tir_report_states[report_id] = (
                            "SUBMITTED" if name == "TIR_SUBMITTED" else "SENT"
                        )
                        if name == "TIR_SUBMITTED":
                            tir_report_submitted_dates[report_id] = event_day
                        else:
                            tir_report_sent_dates[report_id] = event_day

            row["status"] = status or "P"
            row["progress"] = 100 if row["status"] == "C" else progress
            row["done_date"] = completion if row["status"] == "C" else None
            row["end_date"] = completion if row["status"] == "C" else None

            if row.get("start_date") and row["start_date"] > report_day:
                row["start_date"] = None

            # This flag is also historical: a later return/recompletion must not
            # change whether the document completed on the selected report day.
            row["closed_today"] = bool(
                row["status"] == "C" and completion and completion == report_day
            )
            if kind == "WO":
                if accepted_event_found:
                    row["accepted_date"] = accepted_at
                    row["auto_closed_at"] = None
                else:
                    # Legacy records may have acceptance fields without a
                    # corresponding JOB_ACCEPTED event.
                    stored_acceptance = row.get("accepted_date")
                    stored_auto_close = row.get("auto_closed_at")
                    row["accepted_date"] = (
                        stored_acceptance
                        if stored_acceptance and str(stored_acceptance)[:10] <= report_day
                        else None
                    )
                    row["auto_closed_at"] = (
                        stored_auto_close
                        if stored_auto_close and str(stored_auto_close)[:10] <= report_day
                        else None
                    )
                accepted = row.get("accepted_date") or row.get("auto_closed_at")
                accepted_by_day = bool(
                    accepted and str(accepted)[:10] <= report_day
                )
                row["closed"] = row["status"] == "C" and accepted_by_day
                from services.work_order_state import (
                    active_pending_event, active_pending_since, work_order_state,
                )
                from services.work_order_suspensions import suspension_threshold_at
                report_cutoff = datetime.combine(
                    date.fromisoformat(report_day), datetime.max.time()
                )
                threshold_days = suspension_threshold_at(sys.modules[__name__], report_cutoff)
                current_state, _ = work_order_state(
                    row,
                    active_pending_since(by_doc.get(row["doc_no"], [])),
                    active_pending_event(by_doc.get(row["doc_no"], [])),
                    long_suspended_after_days=threshold_days,
                    as_of=report_cutoff,
                )
                row["status_label"] = current_state or "Closed"
            elif kind == "SR":
                accepted = row.get("accepted_date")
                row["closed"] = (
                    row["status"] == "C" and bool(accepted)
                    and str(accepted)[:10] <= report_day
                )
            elif kind == "TIR":
                if tir_report_states:
                    expected_reports = int(row.get("report_count") or 1)
                    all_submitted = (
                        len(tir_report_states) >= expected_reports
                        and all(state in ("SUBMITTED", "SENT") for state in tir_report_states.values())
                    )
                    all_sent = (
                        len(tir_report_states) >= expected_reports
                        and all(state == "SENT" for state in tir_report_states.values())
                    )
                    row["status"] = "C" if all_submitted else "O"
                    row["progress"] = 100 if all_sent else 90 if all_submitted else 80
                    row["closed"] = all_sent
                    row["done_date"] = (
                        max((d for d in tir_report_sent_dates.values() if d), default=None)
                        if all_sent else None
                    )
                    row["end_date"] = row["done_date"]
                    row["closed_today"] = bool(
                        all_sent and row["done_date"] == report_day
                    )
                else:
                    sent_date = row.get("done_date")
                    row["closed"] = bool(
                        sent_date and str(sent_date)[:10] <= report_day
                    )
                    if row["closed"]:
                        row["done_date"] = str(sent_date)[:10]
                    else:
                        row["done_date"] = None
                        row["end_date"] = None

    return docs


def _apply_daily_work_request_history(work_requests, events):
    """Replay parent Work Request workflow events to its state at the selected day."""
    by_doc = {}
    for event in events:
        by_doc.setdefault(event["doc_no"], []).append(event)

    for request in work_requests:
        status = "NEW"
        reviewed_at = None
        reject_reason = None
        cancelled_date = None
        accepted_date = None
        accepted_by = None

        for event in by_doc.get(request["doc_no"], []):
            name = event["event"]
            event_day = str(event.get("ts") or "")[:10] or None

            if name == "WR_STATUS":
                status = event.get("new_value") or status
                if status in ("STUDY", "REJECTED", "CONVERTED", "SERVICE") and reviewed_at is None:
                    reviewed_at = event_day
            elif name == "WR_STUDY":
                status = "STUDY"
                if reviewed_at is None:
                    reviewed_at = event_day
            elif name == "WR_REJECTED":
                status = "REJECTED"
                reject_reason = event.get("note") or ""
                if reviewed_at is None:
                    reviewed_at = event_day
            elif name == "WR_RETURNED_FOR_CORRECTION":
                status = "RETURNED"
                reject_reason = event.get("note") or ""
                reviewed_at = event_day
            elif name == "WR_RESUBMITTED":
                status = "NEW"
                reject_reason = None
                cancelled_date = None
            elif name == "WR_CANCELLED":
                status = "CANCELLED"
                reject_reason = event.get("note") or ""
                cancelled_date = event_day
            elif name == "WR_CONVERTED":
                status = "CONVERTED"
                if reviewed_at is None:
                    reviewed_at = event_day
            elif name == "WR_TO_SR" and status in ("NEW", "STUDY"):
                status = "SERVICE"
                if reviewed_at is None:
                    reviewed_at = event_day
            elif name == "WR_ACCEPTED":
                status = "CLOSED"
                accepted_date = event_day
                accepted_by = event.get("actor")

        request["status"] = status
        request["reviewed_at"] = reviewed_at
        request["reject_reason"] = reject_reason
        request["cancelled_date"] = cancelled_date
        request["accepted_date"] = accepted_date
        request["accepted_by"] = accepted_by

    return work_requests


def planning_daily_report(report_date):
    """الصف الرئيسي: عمل رئيسي (إن وُجد) ← طلب العمل ← مستندات التنفيذ.
    المستندات المغلقة نهائياً قبل تاريخ التقرير تُخفى؛ أما WO المكتمل بانتظار قبول الجهة الطالبة فيبقى ظاهراً."""

    d = _iso(report_date)
    docs = _wr_docs(upto=d, today=d)
    doc_nos = [row["doc_no"] for rows in docs.values() for row in rows]
    if doc_nos:
        marks = ",".join("?" for _ in doc_nos)
        history = query(
            f"SELECT doc_no, ts, event, field, old_value, new_value FROM events "
            f"WHERE doc_no IN ({marks}) AND substr(ts,1,10)<=? "
            "AND event IN ('JOB_STATUS','JOB_PROGRESS','JOB_RETURNED','JOB_PENDING',"
            "'WO_MATERIALS_UNAVAILABLE','JOB_STARTED','JOB_REOPENED','JOB_ACCEPTED',"
            "'SR_STATUS','SR_PROGRESS','SR_RETURNED','TIR_STATUS','TIR_FORM_SAVED','TIR_SUBMITTED') "
            "ORDER BY ts, id",
            (*doc_nos, d),
        )
        _apply_daily_historical_state(docs, d, history)

    wrs = query("SELECT * FROM work_requests WHERE doc_date<=? ORDER BY doc_date, doc_no", (d,))
    wr_nos = [row["doc_no"] for row in wrs]
    if wr_nos:
        wr_marks = ",".join("?" for _ in wr_nos)
        wr_history = query(
            f"SELECT doc_no, ts, event, actor, note, old_value, new_value FROM events "
            f"WHERE doc_no IN ({wr_marks}) AND substr(ts,1,10)<=? "
            "AND event IN ('WR_STATUS','WR_STUDY','WR_REJECTED','WR_RETURNED_FOR_CORRECTION','WR_RESUBMITTED','WR_CANCELLED','WR_CONVERTED','WR_TO_SR','WR_ACCEPTED') "
            "ORDER BY ts, id",
            (*wr_nos, d),
        )
        _apply_daily_work_request_history(wrs, wr_history)

    entries = {w["doc_no"]: _wr_entry(w, docs.get(w["doc_no"], [])) for w in wrs}
    gmap = {g["group_no"]: g for g in query("SELECT * FROM work_groups")}

    def done_before(c):
        # Execution completion alone does not close a WO/SR. Keep completed
        # documents visible in later daily snapshots until requester acceptance.
        return (
            c["status"] == "C" and bool(c.get("closed"))
            and (c.get("done_date") or "") < d
        )

    def wr_hidden(e):
        """Hide rejected requests and converted requests whose documents were all finally closed before the report day."""
        if e["wr_status"] == "REJECTED":
            return True
        if e["wr_status"] == "CLOSED":
            return (e.get("accepted_date") or "")[:10] != d
        return (e["wr_status"] in ("CONVERTED", "SERVICE") and bool(e["children"])
                and all(done_before(c) for c in e["children"]))

    def show(e):
        """Hide previously closed children while retaining completed, not-yet-accepted Work Orders."""
        v = dict(e)
        v["children"] = [c for c in e["children"] if not done_before(c)]
        return v

    works = []
    for w in wrs:                         # طلبات عمل مستقلة (غير مرتبطة بعمل رئيسي)
        g = gmap.get(w["group_no"]) if w["group_no"] else None
        if g and g["doc_date"] <= d:
            continue                      # يظهر تحت عمله الرئيسي
        e = entries[w["doc_no"]]
        if e["wr_status"] == "REJECTED":
            if (w["reviewed_at"] or "")[:10] == d:
                works.append(show(e))
        elif not wr_hidden(e):
            works.append(show(e))
    for g in gmap.values():               # الأعمال الرئيسية
        if g["doc_date"] > d:
            continue
        ents = [entries[w["doc_no"]] for w in wrs if w["group_no"] == g["group_no"]]
        sm = _group_summary(ents)
        if sm["status"] == "C" and not any(c.get("closed_today") for c in sm["docs"]):
            continue                      # اكتمل العمل الرئيسي قبل اليوم
        equip = equipment_label(g["tag_no"], g["equipment_name"], g["location"]) \
            or next((e["equip"] for e in ents if e["equip"]), "")
        works.append({
            "kind": "WG", "key": g["group_no"], "title": g["title"], "doc_date": g["doc_date"],
            "equip": equip, "requesting_dept": g["requesting_dept"], "exec_dept": None,
            "status": sm["status"], "progress": sm["progress"], "suggested": sm["status"],
            "mh_today": sum(e["mh_today"] for e in ents),
            "start_date": sm["start_date"], "end_date": sm["end_date"],
            "remarks": g["remarks"] or "",
            "wr_list": [e["key"] for e in ents if e["wr_status"] != "REJECTED"],
            # Keep every non-legacy request visible beneath its group, including
            # previously accepted and cancelled requests, for group traceability.
            "wrs": [show(e) for e in ents if e["wr_status"] != "REJECTED"], "children": []})
    works.sort(key=lambda x: (x["doc_date"], x["key"]))
    return works


# ----------------------------------------------------------------------------
# تقارير التفتيش الفني TIR
# الترقيم: TIR-INSP-yy-nnn  (التفتيش هو الجهة المنفذة)
# الدورة: التخطيط يصدر الطلب (create_tir) → التفتيش يرفع التقرير (submit_tir)
# ----------------------------------------------------------------------------
def create_tir(doc_date, wr_no, scope, tag_no=None, equipment_name=None,
               location=None, requesting_note=None, job_no=None, actor=None,
               types=None, reason=None, priority=None, due_date=None, equip_state=None, notes=None):
    """يصدر التخطيط (PLN) طلب تفتيش فني مرتبطاً بطلب عمل WR
    ويُوجَّه إلى قسم التفتيش (INSP) لإكماله بالنتائج والتوصيات."""
    doc_date = _today()   # تاريخ الإصدار مثبّت على تاريخ اليوم ولا يُعدَّل
    if actor != "PLN":
        raise ValueError("Inspection Requests are issued by Planning only")
    _require_daily_workday_type(doc_date, actor, "issuing Inspection Requests")
    if not wr_no:
        raise ValueError("Cannot issue an Inspection Request without a Work Request")
    types = [t for t in (types or []) if t in INSP_TYPES]
    if types:
        scope = scope or types[0]
    if not (scope or "").strip():
        raise ValueError("Select at least one inspection type")
    with tx() as conn:
        if wr_no:
            if is_wr_closed(wr_no):
                raise ValueError("Work Request is fully accepted and closed; no Inspection Request can be issued")
            w = conn.execute("SELECT * FROM work_requests WHERE doc_no=?",
                             (wr_no,)).fetchone()
            if not w:
                raise ValueError("Work Request does not exist")
            if w["status"] in ("REJECTED", "RETURNED", "CANCELLED"):
                raise ValueError("This Work Request is not eligible for an Inspection Request")
            tag_no = tag_no or w["tag_no"]
            equipment_name = equipment_name or w["equipment_name"]
            location = location or w["location"]
        no = _next_number(conn, "TIR", "INSP", _as_date(doc_date))
        conn.execute(
            "INSERT INTO inspection_reports(doc_no,doc_date,wr_no,job_no,tag_no,"
            "equipment_name,location,scope,requesting_note,status,plan_code,"
            "reason,insp_types,priority,due_date,equip_state,notes)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (no, _iso(doc_date), wr_no or None, job_no or None,
             _clean(tag_no) or None, _clean(equipment_name), _clean(location),
             scope.strip(), _clean(requesting_note), "P",
             w["plan_code"] if wr_no else None,
             reason or None, ",".join(types) or None, priority or None,
             _iso(due_date) if due_date else None, equip_state or None, _clean(notes) or None))
        log_event(conn, no, "TIR_ISSUED", actor or "PLN",
                  f"Regarding {wr_no}" if wr_no else scope)
    return no


def _tir_report_rows_for_update(t, report_id=None, action="edit"):
    t = dict(t) if t is not None else {}
    store = _parse_tir_report_store(t)
    rows = [dict(x) for x in store.get("reports", []) if isinstance(x, dict)]
    if not rows:
        if t.get("status") == "C" or t.get("submitted_at"):
            rows.append({
                "report_no": f"{t['doc_no']}-LEGACY", "requirement_id": "LEGACY",
                "form": {}, "status": "SUBMITTED", "submitted_at": t.get("submitted_at"),
                "sent_at": t.get("sent_at"), "sent_by": t.get("sent_by"),
                "sent_with_recs": bool(t.get("sent_with_recs")), "legacy": True,
            })
        else:
            for item in _parse_inspection_requirements(dict(t)):
                rows.append({
                    "report_no": f"{t['doc_no']}-{item['id']}",
                    "requirement_id": item["id"], "form": {}, "status": "DRAFT",
                    "submitted_at": None, "sent_at": None, "sent_by": None,
                    "sent_with_recs": False,
                })
    if report_id:
        selected = next((x for x in rows if x.get("report_no") == report_id), None)
    else:
        if action == "send":
            selected = next((x for x in rows
                             if x.get("status") == "SUBMITTED" and not x.get("sent_at")), None)
        else:
            selected = next((x for x in rows if x.get("status") != "SUBMITTED"), None)
        if selected is None and len(rows) == 1:
            selected = rows[0]
    if not selected:
        raise ValueError("Select a valid Inspection Report for this operation")
    return store, rows, selected


def submit_tir(doc_no, findings, recommendations=None, wps_spec=None,
               coating_system=None, actor=None, condition=None, vibration=None,
               form_data=None, report_id=None):
    """Inspection approves and submits one independent report for one operation."""
    if actor != "INSP":
        raise ValueError("Only Inspection can submit the technical inspection report")
    if not (findings or "").strip():
        raise ValueError("Findings are required")
    tir_equipment = None
    with tx() as conn:
        t = conn.execute("SELECT * FROM inspection_reports WHERE doc_no=?", (doc_no,)).fetchone()
        if not t:
            raise ValueError("Inspection Request does not exist")
        store, reports, selected = _tir_report_rows_for_update(t, report_id)
        if selected.get("status") == "SUBMITTED":
            raise ValueError("This Inspection Report has already been submitted and cannot be modified")
        preparation_rows = tir_reqs(dict(t))
        if any(not item.get("done") for item in preparation_rows):
            raise ValueError("Inspection reports cannot be submitted until all preparation requirements are completed and accepted")
        stamp = _stamp()
        selected["form"] = form_data or selected.get("form") or {}
        selected["status"] = "SUBMITTED"
        selected["submitted_at"] = stamp
        store["version"] = 2
        store["reports"] = reports
        all_submitted = bool(reports) and all(x.get("status") == "SUBMITTED" for x in reports)
        aggregate_findings = "\n\n".join(
            f"[{x.get('report_no')}] " + str(
                (x.get("form") or {}).get("summary")
                or (findings.strip() if x.get("report_no") == selected.get("report_no") else "")
            )
            for x in reports if x.get("status") == "SUBMITTED"
            and (
                (x.get("form") or {}).get("summary")
                or x.get("report_no") == selected.get("report_no")
            )
        )
        aggregate_recommendations = "\n\n".join(
            f"[{x.get('report_no')}] " + str(
                (x.get("form") or {}).get("recommendations")
                or (recommendations.strip() if x.get("report_no") == selected.get("report_no")
                    and recommendations else "")
            )
            for x in reports if x.get("status") == "SUBMITTED"
            and (
                (x.get("form") or {}).get("recommendations")
                or (x.get("report_no") == selected.get("report_no") and recommendations)
            )
        )
        conn.execute(
            "UPDATE inspection_reports SET findings=?, recommendations=?, wps_spec=?, coating_system=?,"
            " status=?, submitted_at=?, form_json=? WHERE doc_no=?",
            (aggregate_findings or findings.strip(), aggregate_recommendations or None,
             _clean(wps_spec) or None, _clean(coating_system) or None,
             "C" if all_submitted else "O", stamp if all_submitted else None,
             json.dumps(store, ensure_ascii=False, default=str), doc_no)
        )
        form = selected.get("form") or {}
        summary = f"{selected.get('report_no')}: Findings: {findings.strip()[:110]}"
        if recommendations:
            summary += f" | Recommendations: {str(recommendations)[:110]}"
        if form.get("verdict"):
            summary += f" | Verdict: {form['verdict']}"
        log_event(conn, doc_no, "TIR_SUBMITTED", actor, summary,
                  field=selected.get("report_no"), old_value="DRAFT", new_value="SUBMITTED")
        if condition:
            if t["tag_no"]:
                e = conn.execute("SELECT id FROM equipment WHERE tag_no=?", (t["tag_no"],)).fetchone()
            else:
                e = conn.execute(
                    "SELECT id FROM equipment WHERE tag_no IS NULL AND name=? AND location=?",
                    (t["equipment_name"], t["location"]),
                ).fetchone()
            tir_equipment = e["id"] if e else None
    if tir_equipment:
        update_equipment_data(tir_equipment, event_doc_no=doc_no, actor=actor, condition=condition)


def save_tir_form(doc_no, form_data, actor=None, report_id=None):
    """Save a draft for one inspection operation without affecting sibling reports."""
    if actor != "INSP":
        raise ValueError("Only Inspection can save the technical inspection report")
    with tx() as conn:
        t = conn.execute("SELECT * FROM inspection_reports WHERE doc_no=?", (doc_no,)).fetchone()
        if not t:
            raise ValueError("Inspection Request does not exist")
        store, reports, selected = _tir_report_rows_for_update(t, report_id)
        if selected.get("status") == "SUBMITTED":
            raise ValueError("This Inspection Report has already been submitted; it cannot be modified")
        new_data = form_data or {}
        old_data = selected.get("form") or {}
        changed_fields = sorted(
            key for key in set(old_data) | set(new_data) if old_data.get(key) != new_data.get(key)
        )
        if not changed_fields and t["status"] == "O":
            return
        selected["form"] = new_data
        store["version"] = 2
        store["reports"] = reports
        old_status = t["status"]
        status_changed = old_status != "O"
        conn.execute(
            "UPDATE inspection_reports SET form_json=?, status='O' WHERE doc_no=?",
            (json.dumps(store, ensure_ascii=False, default=str), doc_no)
        )
        log_event(conn, doc_no, "TIR_FORM_SAVED", actor,
                  f"{selected.get('report_no')}: draft saved; changed fields: "
                  + (", ".join(changed_fields) if changed_fields else "none"),
                  field="Status" if status_changed else selected.get("report_no"),
                  old_value=old_status if status_changed else "Previous draft",
                  new_value="O" if status_changed else "Draft updated")




def set_tir_status(doc_no, status, actor=None):
    """تحديث حالة طلب التفتيش (P معلق / O قيد التفتيش / C مكتمل)."""
    if actor != "INSP":
        raise ValueError("Only Inspection can update the technical inspection status")
    if status not in STATUS:
        raise ValueError("Invalid status")
    with tx() as conn:
        t = conn.execute("SELECT status FROM inspection_reports WHERE doc_no=?",
                         (doc_no,)).fetchone()
        if not t:
            raise ValueError("Report does not exist")
        if t["status"] == "C":
            raise ValueError("Inspection Request is closed and its report has been issued; its status cannot be changed")
        old_status = t["status"]
        if status == old_status:
            return
        conn.execute("UPDATE inspection_reports SET status=? WHERE doc_no=?",
                     (status, doc_no))
        log_event(conn, doc_no, "TIR_STATUS", actor or "INSP", TIR_STATUS.get(status, status),
                  field="Status", old_value=old_status, new_value=status)


def _parse_reqs(t):
    """Preparation requirements; supports legacy list JSON and separated v2 storage."""
    try:
        r = json.loads((t or {}).get("reqs_json") or "[]")
    except (TypeError, ValueError):
        return []
    if isinstance(r, list):
        return r
    if isinstance(r, dict):
        rows = r.get("preparations", [])
        return rows if isinstance(rows, list) else []
    return []


def _parse_inspection_requirements(t):
    """Actual inspection operations, kept separate from WO/SR preparation requirements."""
    try:
        raw = json.loads((t or {}).get("reqs_json") or "[]")
    except (TypeError, ValueError):
        raw = []
    if isinstance(raw, dict) and isinstance(raw.get("inspections"), list):
        return raw["inspections"]
    # Legacy requests stored requested inspection types only. Expose each type as
    # an operation so they can receive independent reports without changing old rows.
    types = [x for x in ((t or {}).get("insp_types") or "").split(",") if x]
    if not types:
        scope = (t or {}).get("scope")
        if scope:
            if scope in INSP_TYPES:
                types = [scope]
            else:
                return [{"id": "I1", "type": "OTHER", "detail": str(scope)}]
    return [
        {"id": f"I{i}", "type": kind, "detail": ""}
        for i, kind in enumerate(types, 1)
    ]


def _parse_tir_report_store(t):
    """Return the versioned report collection, wrapping a legacy single form in memory."""
    try:
        raw = json.loads((t or {}).get("form_json") or "{}")
    except (TypeError, ValueError):
        raw = {}
    if isinstance(raw, dict) and isinstance(raw.get("reports"), list):
        return raw
    if isinstance(raw, dict) and raw:
        reqs = _parse_inspection_requirements(t)
        return {
            "version": 2,
            "reports": [{
                "report_no": f"{(t or {}).get('doc_no', 'TIR')}-R01",
                "requirement_id": reqs[0]["id"] if reqs else "LEGACY",
                "form": raw,
                "status": "SUBMITTED" if (t or {}).get("submitted_at") or (t or {}).get("status") == "C" else "DRAFT",
                "submitted_at": (t or {}).get("submitted_at"),
                "sent_at": (t or {}).get("sent_at"),
                "sent_by": (t or {}).get("sent_by"),
                "sent_with_recs": bool((t or {}).get("sent_with_recs")),
                "legacy": True,
            }],
        }
    if (t or {}).get("status") == "C" or (t or {}).get("submitted_at"):
        return {
            "version": 2,
            "reports": [{
                "report_no": f"{(t or {}).get('doc_no', 'TIR')}-LEGACY",
                "requirement_id": "LEGACY",
                "form": {},
                "status": "SUBMITTED",
                "submitted_at": (t or {}).get("submitted_at"),
                "sent_at": (t or {}).get("sent_at"),
                "sent_by": (t or {}).get("sent_by"),
                "sent_with_recs": bool((t or {}).get("sent_with_recs")),
                "legacy": True,
            }],
        }
    if (t or {}).get("studied_at"):
        return {
            "version": 2,
            "reports": [
                {
                    "report_no": f"{(t or {}).get('doc_no', 'TIR')}-{item['id']}",
                    "requirement_id": item["id"], "form": {}, "status": "DRAFT",
                    "submitted_at": None, "sent_at": None, "sent_by": None,
                    "sent_with_recs": False,
                }
                for item in _parse_inspection_requirements(t)
            ],
        }
    return {"version": 2, "reports": []}


def tir_reports(t):
    """Independent report records attached to an Inspection Request."""
    store = _parse_tir_report_store(t)
    return [dict(row) for row in store.get("reports", []) if isinstance(row, dict)]


def _doc_status_map(doc_nos):
    """حالة المستندات (أوامر عمل / طلبات خدمة) المرتبطة بمتطلبات التفتيش، باستعلامين."""
    nos = sorted({d for d in doc_nos if d})
    if not nos:
        return {}
    q = ",".join("?" * len(nos))
    out = {r["doc_no"]: {"type": "WO", "status": r["status"],
                              "accepted_date": r["accepted_date"]}
           for r in query(
        f"SELECT doc_no, status, accepted_date FROM jobs WHERE doc_no IN ({q})", nos)}
    out.update({r["doc_no"]: {"type": "SR", "status": r["status"],
                              "accepted_date": r["accepted_date"]}
                for r in query(
        f"SELECT doc_no, status, accepted_date FROM service_requests WHERE doc_no IN ({q})", nos)})
    return out


def tir_reqs(t, smap=None):
    """متطلبات التفتيش مع حالة مستند كل متطلب (مكتمل = تحضير جاهز)."""
    reqs = _parse_reqs(t)
    if smap is None:
        smap = _doc_status_map([r.get("doc_no") for r in reqs])
    for r in reqs:
        r["kind_ar"] = REQ_KINDS.get(r.get("kind"), r.get("kind") or "")
        doc_state = smap.get(r.get("doc_no")) or {}
        st_ = doc_state.get("status")
        r["doc_type"] = doc_state.get("type")
        r["doc_status"] = st_
        # A Service Request raised specifically for an inspection requirement
        # needs Inspection's confirmation after Planning marks it complete.
        r["accepted_date"] = doc_state.get("accepted_date")
        r["done"] = st_ == "C" and bool(doc_state.get("accepted_date"))
        if not r.get("doc_no"):
            r["state_ar"] = "Awaiting Planning document"
        elif doc_state.get("type") in ("SR", "WO") and st_ == "C" and not doc_state.get("accepted_date"):
            r["state_ar"] = f"{r['doc_no']} — Awaiting Inspection Acceptance"
        else:
            r["state_ar"] = f"{r['doc_no']} — {STATUS.get(st_, '?')}"
    return reqs


def tir_stage(t, reqs):
    """المرحلة المشتقة لطلب التفتيش وتقارير عملياته المستقلة."""
    reports = tir_reports(t)
    if reports:
        if all(r.get("sent_at") for r in reports):
            return "SENT", TIR_STAGES["SENT"]
        if any(r.get("status") == "SUBMITTED" and not r.get("sent_at") for r in reports):
            return "SEND", TIR_STAGES["SEND"]
    elif t["status"] == "C":
        return ("SENT", TIR_STAGES["SENT"]) if t.get("sent_at") else ("SEND", TIR_STAGES["SEND"])
    if not t.get("studied_at"):
        return "STUDY", TIR_STAGES["STUDY"]
    # Planning owns outstanding documents; neither party should see an action
    # assigned to Inspection while linked service/work requirements are pending.
    if any(not r.get("doc_no") for r in reqs):
        return "ISSUE", TIR_STAGES["ISSUE"]
    # Keep the inspection in preparation while any linked requirement is
    # still pending. Inspection acceptance becomes the next stage only after
    # all supporting requirements have been completed by Planning/executors.
    # A completed Service Request is execution-complete even though its
    # Inspection acceptance is still outstanding. Do not let that acceptance
    # requirement keep the whole preparation stage pending.
    if any(
        not r["done"] and not (
            r.get("doc_type") in ("SR", "WO") and r.get("doc_status") == "C"
        )
        for r in reqs
    ):
        return "PREP", TIR_STAGES["PREP"]
    completed_documents = [
        r for r in reqs
        if r.get("doc_type") in ("SR", "WO") and r.get("doc_status") == "C"
    ]
    if any(r.get("accepted_date") for r in completed_documents) and any(
        not r.get("accepted_date") for r in completed_documents
    ):
        # Keep the overall request in preparation until every completed
        # supporting document has been accepted by Inspection.
        return "PREP", TIR_STAGES["PREP"]
    if any(not r.get("accepted_date") for r in completed_documents):
        return "ACCEPT", TIR_STAGES["ACCEPT"]
    if reports and any(r.get("status") != "SUBMITTED" for r in reports):
        if t["status"] == "O":
            return "INSP", TIR_STAGES["INSP"]
        return "READY", TIR_STAGES["READY"]
    if t["status"] == "O":
        return "INSP", TIR_STAGES["INSP"]
    return "READY", TIR_STAGES["READY"]


def _tir_decorate(rows):
    smap = _doc_status_map([x.get("doc_no") for r in rows for x in _parse_reqs(r)])
    for r in rows:
        r["equip"] = equipment_label(r.get("tag_no"), r.get("equipment_name"), r.get("location"))
        r["status_ar"] = TIR_STATUS.get(r["status"], r["status"])
        r["scope_ar"] = TIR_SCOPE.get(r.get("scope", ""), r.get("scope") or "—")
        r["types"] = [x for x in (r.get("insp_types") or "").split(",") if x]
        r["types_ar"] = ", ".join(INSP_TYPES.get(x, x) for x in r["types"]) or r["scope_ar"]
        r["reqs"] = tir_reqs(r, smap)
        r["inspection_requirements"] = _parse_inspection_requirements(r)
        r["reports"] = tir_reports(r)
        r["stage"], r["stage_ar"] = tir_stage(r, r["reqs"])
    return rows


def get_tir(doc_no):
    r = query("SELECT * FROM inspection_reports WHERE doc_no=?", (doc_no,))
    return _tir_decorate(r)[0] if r else None


def list_tirs(status=None, stage=None):
    """قائمة طلبات/تقارير التفتيش مع المرحلة المشتقة (stage) وتسمية المعدة."""
    params, sql = [], "SELECT * FROM inspection_reports"
    if status:
        sql += " WHERE status=?"
        params.append(status)
    rows = _tir_decorate(query(sql + " ORDER BY doc_date DESC, doc_no DESC", params))
    return [r for r in rows if not stage or r["stage"] == stage]


def tir_children(wr_no):
    """طلبات التفتيش المرتبطة بطلب عمل واحد."""
    return _tir_decorate(query("SELECT * FROM inspection_reports WHERE wr_no=? ORDER BY doc_no",
                               (wr_no,)))


def tir_for_job(job):
    """تقارير التفتيش ذات الصلة بأمر عمل: على نفس طلب العمل، أو التي نشأ منها طلبه (src_tir)."""
    out = list(tir_children(job["wr_no"])) if job.get("wr_no") else []
    if job.get("wr_no"):
        w = query("SELECT src_tir FROM work_requests WHERE doc_no=?", (job["wr_no"],))
        if w and w[0]["src_tir"] and w[0]["src_tir"] not in {t["doc_no"] for t in out}:
            t = get_tir(w[0]["src_tir"])
            if t:
                out.append(t)
    return out


def tir_study(doc_no, reqs, actor=None, inspection_requirements=None):
    """Inspection defines actual inspection operations separately from preparations."""
    if actor != "INSP":
        raise ValueError("Only Inspection records inspection requirements")
    with tx() as conn:
        t = conn.execute("SELECT * FROM inspection_reports WHERE doc_no=?", (doc_no,)).fetchone()
        if not t:
            raise ValueError("Request does not exist")
        if t["status"] == "C":
            raise ValueError("Inspection report is closed; requirements cannot be changed")
        current = dict(t)
        old_rows = _parse_reqs(current)
        old = {r["id"]: r for r in old_rows}
        n = max([int(i[1:]) for i in old if i[1:].isdigit()] + [0])
        new, keep = [], set()
        for r in reqs or []:
            kind = (r.get("kind") or "").strip()
            detail = " ".join((r.get("detail") or "").split())
            if kind not in REQ_KINDS:
                raise ValueError("Select the preparation requirement type in every row")
            rid = r.get("id")
            if not rid:
                rid = next((old_id for old_id, old_req in old.items()
                            if old_id not in keep and old_req.get("kind") == kind
                            and " ".join((old_req.get("detail") or "").split()) == detail), None)
            if rid in old:
                o = old[rid]
                if o.get("doc_no") and (o["kind"] != kind or (o.get("detail") or "") != detail):
                    raise ValueError(f"Requirement {rid} already has document {o['doc_no']}; it cannot be modified")
                keep.add(rid)
                new.append(dict(o, kind=kind, detail=detail))
            else:
                n += 1
                rid = f"R{n}"
                new.append({"id": rid, "kind": kind, "detail": detail, "doc_no": None})
        for rid, o in old.items():
            if rid not in keep and o.get("doc_no"):
                raise ValueError(f"Requirement {rid} already has document {o['doc_no']}; it cannot be removed")

        old_inspections = _parse_inspection_requirements(current)
        if inspection_requirements is None:
            new_inspections = old_inspections
        else:
            old_by_id = {r.get("id"): r for r in old_inspections}
            new_inspections, seen = [], set()
            for item in inspection_requirements or []:
                kind = (item.get("type") or "").strip()
                detail = " ".join((item.get("detail") or "").split())
                if kind not in INSP_TYPES:
                    raise ValueError("Select a valid inspection operation type in every row")
                rid = item.get("id")
                if not rid:
                    rid = next((old_id for old_id, old_item in old_by_id.items()
                                if old_id not in seen and old_item.get("type") == kind
                                and " ".join((old_item.get("detail") or "").split()) == detail), None)
                if not rid:
                    rid = f"I{len(old_inspections) + len(new_inspections) + 1}"
                    while rid in old_by_id or rid in seen:
                        rid = f"I{int(rid[1:]) + 1}"
                if rid in seen:
                    raise ValueError("Each inspection operation must have a unique reference")
                seen.add(rid)
                new_inspections.append({"id": rid, "type": kind, "detail": detail})
            if not new_inspections:
                raise ValueError("At least one actual inspection operation is required")
        old_inspection_by_id = {r.get("id"): r for r in old_inspections}
        new_inspection_by_id = {r.get("id"): r for r in new_inspections}
        removed_inspections = set(old_inspection_by_id) - set(new_inspection_by_id)
        existing_reports = tir_reports(current)
        report_by_requirement = {
            report.get("requirement_id"): report for report in existing_reports
        }
        changed_started = [
            rid for rid in set(old_inspection_by_id) & set(new_inspection_by_id)
            if old_inspection_by_id[rid] != new_inspection_by_id[rid]
            and (
                (report_by_requirement.get(rid) or {}).get("status") == "SUBMITTED"
                or (report_by_requirement.get(rid) or {}).get("sent_at")
                or bool((report_by_requirement.get(rid) or {}).get("form"))
            )
        ]
        if changed_started:
            raise ValueError("An inspection operation with a started or submitted report cannot be modified")
        if removed_inspections:
            locked = [
                report for report in existing_reports
                if report.get("requirement_id") in removed_inspections
                and (
                    report.get("status") == "SUBMITTED" or report.get("sent_at")
                    or bool(report.get("form"))
                )
            ]
            if locked:
                raise ValueError("An inspection operation with a started or submitted report cannot be removed")
        if set(new_inspection_by_id) != set(old_inspection_by_id) or any(
            old_inspection_by_id.get(k) != v for k, v in new_inspection_by_id.items()
        ):
            inspection_changed = True
        else:
            inspection_changed = False

        new_by_id = {r["id"]: r for r in new}
        added = [rid for rid in new_by_id if rid not in old]
        removed = [rid for rid in old if rid not in new_by_id]
        changed = [rid for rid in new_by_id if rid in old and
                   (old[rid].get("kind") != new_by_id[rid].get("kind") or
                    (old[rid].get("detail") or "") != (new_by_id[rid].get("detail") or ""))]
        if not (added or removed or changed or inspection_changed) and t["studied_at"]:
            return

        raw_store = _parse_tir_report_store(current)
        report_rows = [dict(x) for x in raw_store.get("reports", []) if isinstance(x, dict)]
        existing_report_requirements = {x.get("requirement_id") for x in report_rows}
        report_rows = [
            report for report in report_rows
            if report.get("requirement_id") not in removed_inspections
        ]
        existing_report_requirements = {x.get("requirement_id") for x in report_rows}
        for item in new_inspections:
            if item["id"] not in existing_report_requirements:
                report_rows.append({
                    "report_no": f"{doc_no}-{item['id']}",
                    "requirement_id": item["id"], "form": {},
                    "status": "DRAFT", "submitted_at": None,
                    "sent_at": None, "sent_by": None, "sent_with_recs": False,
                })
        store = {"version": 2, "reports": report_rows}
        conn.execute(
            "UPDATE inspection_reports SET reqs_json=?, form_json=?, studied_at=COALESCE(studied_at,?) WHERE doc_no=?",
            (json.dumps({"preparations": new, "inspections": new_inspections}, ensure_ascii=False),
             json.dumps(store, ensure_ascii=False, default=str), _stamp(), doc_no))

        def _req_summary(items):
            if not items:
                return "None"
            return "; ".join(
                f"{item['id']}: {REQ_KINDS.get(item.get('kind'), item.get('kind') or 'Requirement')}"
                + (f" — {item['detail']}" if item.get("detail") else "")
                + (f" [{item['doc_no']}]" if item.get("doc_no") else "")
                for item in items
            )
        changes = []
        if added: changes.append("Preparations added: " + ", ".join(added))
        if changed: changes.append("Preparations updated: " + ", ".join(changed))
        if removed: changes.append("Preparations removed: " + ", ".join(removed))
        if inspection_changed: changes.append("Inspection operations updated")
        note = "Inspection study completed" + (" — " + "; ".join(changes) if changes else "")
        log_event(conn, doc_no, "TIR_STUDIED", actor, note,
                  field="Inspection and preparation requirements",
                  old_value=_req_summary(old_rows),
                  new_value=_req_summary(new) + " | Operations: " + ", ".join(
                      f"{x['id']} {INSP_TYPES.get(x['type'], x['type'])}" for x in new_inspections))


def tir_open_reqs(wr_no):
    """متطلبات التفتيش على طلب عمل لم يصدر لها مستند بعد (لنوافذ إصدار WO / SR)."""
    out = []
    for t in query("SELECT * FROM inspection_reports WHERE wr_no=? AND status!='C' ORDER BY doc_no",
                   (wr_no,)):
        for r in _parse_reqs(t):
            if not r.get("doc_no"):
                out.append({"tir_no": t["doc_no"], "id": r["id"],
                            "label": f"{t['doc_no']} {r['id']} — {REQ_KINDS.get(r['kind'], r['kind'])}"
                                     + (f": {r['detail']}" if r.get("detail") else "")})
    return out


def tir_link_req(tir_no, req_id, doc_no, actor=None):
    """التخطيط يربط المستند الصادر (WO / SR على نفس طلب العمل) بمتطلب التفتيش."""
    if actor != "PLN":
        raise ValueError("Only Planning links documents to inspection requirements")
    _require_daily_workday_type(_today(), actor, "linking documents to inspection requirements")
    with tx() as conn:
        t = conn.execute("SELECT * FROM inspection_reports WHERE doc_no=?", (tir_no,)).fetchone()
        if not t:
            raise ValueError("Inspection request does not exist")
        if t["status"] == "C":
            raise ValueError("All inspection reports have been submitted; preparation requirements are locked")
        reqs = _parse_reqs(dict(t))
        r = next((x for x in reqs if x["id"] == req_id), None)
        if not r:
            raise ValueError("Requirement does not exist")
        if r.get("doc_no"):
            raise ValueError(f"Requirement already linked to {r['doc_no']}")
        d = (conn.execute("SELECT wr_no FROM jobs WHERE doc_no=?", (doc_no,)).fetchone()
             or conn.execute("SELECT wr_no FROM service_requests WHERE doc_no=?", (doc_no,)).fetchone())
        if not d or d["wr_no"] != t["wr_no"]:
            raise ValueError("The document must be issued on the same Work Request")
        r["doc_no"] = doc_no
        # A document issued to satisfy an Inspection preparation requirement
        # belongs to Inspection for requester acceptance, while retaining the
        # original WR link and requester unchanged.
        job_row = conn.execute(
            "SELECT doc_type FROM jobs WHERE doc_no=?", (doc_no,)
        ).fetchone()
        if job_row and job_row["doc_type"] == "WO":
            conn.execute(
                "UPDATE jobs SET requesting_dept='INSP' WHERE doc_no=?", (doc_no,)
            )
        else:
            sr_row = conn.execute(
                "SELECT 1 FROM service_requests WHERE doc_no=?", (doc_no,)
            ).fetchone()
            if sr_row:
                conn.execute(
                    "UPDATE service_requests SET requesting_dept='INSP' WHERE doc_no=?",
                    (doc_no,),
                )
        inspection_operations = _parse_inspection_requirements(dict(t))
        reqs_store = {
            "preparations": reqs,
            "inspections": inspection_operations,
        }
        conn.execute("UPDATE inspection_reports SET reqs_json=? WHERE doc_no=?",
                     (json.dumps(reqs_store, ensure_ascii=False), tir_no))
        log_event(conn, tir_no, "TIR_REQ_LINKED", actor or "PLN", f"{req_id} → {doc_no}")


def tir_send(doc_no, actor=None, note=None, has_recs=False, report_id=None):
    """Planning sends one submitted inspection report independently."""
    if actor != "PLN":
        raise ValueError("Only Planning & Programming sends inspection reports to the requesting department")
    _require_daily_workday_type(_today(), actor, "sending inspection reports")
    with tx() as conn:
        t = conn.execute("SELECT * FROM inspection_reports WHERE doc_no=?", (doc_no,)).fetchone()
        if not t:
            raise ValueError("Inspection Request does not exist")
        if not t["wr_no"]:
            raise ValueError("The report is not linked to a Work Request")
        store, reports, selected = _tir_report_rows_for_update(t, report_id, action="send")
        if selected.get("status") != "SUBMITTED":
            raise ValueError("Inspection has not submitted this report yet")
        if selected.get("sent_at"):
            raise ValueError("This Inspection Report has already been sent")
        stamp = _stamp()
        selected["sent_at"] = stamp
        selected["sent_by"] = actor
        selected["sent_with_recs"] = bool(has_recs)
        store["version"] = 2
        store["reports"] = reports
        all_sent = bool(reports) and all(x.get("sent_at") for x in reports)
        any_recommendations = any(x.get("sent_with_recs") for x in reports)
        conn.execute(
            "UPDATE inspection_reports SET sent_at=?, sent_by=?, sent_with_recs=?, form_json=? WHERE doc_no=?",
            (stamp if all_sent else None, actor if all_sent else None,
             1 if any_recommendations else 0,
             json.dumps(store, ensure_ascii=False, default=str), doc_no)
        )
        txt = f"{selected.get('report_no')} sent to the requesting department"
        if _clean(note):
            txt += f" — {_clean(note)}"
        log_event(conn, doc_no, "TIR_SENT", actor, txt,
                  field=selected.get("report_no"), old_value="SUBMITTED", new_value="SENT")


def tir_sent_for_wr(wr_no):
    """Return each independently dispatched report for a Work Request."""
    out = []
    for tir in tir_children(wr_no):
        requirements = {x.get("id"): x for x in tir.get("inspection_requirements", [])}
        for report in tir.get("reports", []):
            if not report.get("sent_at"):
                continue
            requirement = requirements.get(report.get("requirement_id"), {})
            out.append({
                **tir,
                "report_no": report.get("report_no"),
                "report_form": report.get("form") or {},
                "report_sent_at": report.get("sent_at"),
                "report_sent_by": report.get("sent_by"),
                "report_sent_with_recs": bool(report.get("sent_with_recs")),
                "legacy": bool(report.get("legacy")),
                "operation": INSP_TYPES.get(requirement.get("type"), requirement.get("type") or "Legacy report"),
                "operation_detail": requirement.get("detail") or "",
            })
    return out

def link_wr_to_tir(wr_no, tir_no, actor=None, report_no=None):
    """Link a follow-up WR to the parent Inspection Request and optional sent report."""
    _require_daily_workday_type(_today(), actor, "linking Work Requests to Inspection reports")
    with tx() as conn:
        t = conn.execute("SELECT * FROM inspection_reports WHERE doc_no=?", (tir_no,)).fetchone()
        if not t:
            raise ValueError("Inspection Request does not exist")
        if report_no:
            report = next(
                (x for x in tir_reports(dict(t)) if x.get("report_no") == report_no), None
            )
            if not report or not report.get("sent_at") or not report.get("sent_with_recs"):
                raise ValueError("The selected Inspection Report was not sent with recommendations")
        elif not t["sent_at"] or not t["sent_with_recs"]:
            raise ValueError("The inspection reports were not all sent with recommendations")
        source = conn.execute(
            "SELECT requesting_dept FROM work_requests WHERE doc_no=?", (t["wr_no"],)
        ).fetchone()
        w = conn.execute(
            "SELECT requesting_dept, src_tir, status, accepted_date FROM work_requests WHERE doc_no=?",
            (wr_no,),
        ).fetchone()
        if not w:
            raise ValueError("Work Request does not exist")
        if not source or not actor or actor != source["requesting_dept"] or w["requesting_dept"] != source["requesting_dept"]:
            raise ValueError("Only the requesting department can link its Work Request to this inspection report")
        if w["src_tir"] == tir_no:
            return
        if w["status"] in ("REJECTED", "CLOSED") or w["accepted_date"]:
            raise ValueError("Closed Work Requests cannot be changed or linked to an inspection report")
        conn.execute("UPDATE work_requests SET src_tir=? WHERE doc_no=?", (tir_no, wr_no))
        log_event(conn, wr_no, "WR_FROM_TIR", actor, tir_no,
                  field="Inspection Report", new_value=report_no or tir_no)


TIR_VIEWS = {"ACT": "Needs my action", "WAIT": "In progress", "DONE": "Closed"}
_TIR_ACT = {"PLN": {"ISSUE", "SEND"}, "INSP": {"STUDY", "ACCEPT", "READY", "INSP"}}


def tir_view(stage, role, tir=None):
    """Role-aware view: Planning may dispatch submitted reports while Inspection completes others."""
    if stage == "SENT":
        return "DONE"
    reports = (tir or {}).get("reports") or []
    if role == "PLN" and any(
        r.get("status") == "SUBMITTED" and not r.get("sent_at") for r in reports
    ):
        return "ACT"
    if role == "INSP" and stage == "SEND" and any(
        r.get("status") != "SUBMITTED" for r in reports
    ):
        return "ACT"
    return "ACT" if stage in _TIR_ACT.get(role, set()) else "WAIT"


def tir_badge(role):
    """عدد البنود التي تنتظر إجراء الدور (للشارة العلوية)."""
    return sum(1 for r in list_tirs() if tir_view(r["stage"], role, r) == "ACT")


# ----------------------------------------------------------------------------
# خطط الصيانة الشاملة والوقائية السنوية
# الأعمدة: شهور السنة — الصفوف: المعدات. تُختار المجموعة حسب ساعات التشغيل منذ آخر
# عمرة وقراءات الاهتزاز وحالة المعدة (من تقارير التفتيش) وتُوزَّع على الأشهر.
# ----------------------------------------------------------------------------
_EQ_FIELDS = {"eq_class", "maint_dept", "run_hours", "overhaul_interval",
              "last_overhaul_hours", "last_overhaul_date", "vibration", "condition",
              "cost_center", "name", "location"}


def update_equipment_data(equipment_id, event_doc_no=None, actor=None, **fields):
    """Update Planning-owned equipment setup fields or Inspection-owned condition."""
    planning_fields = {"eq_class", "maint_dept", "overhaul_interval"}
    inspection_fields = {"condition"}
    requested = set(fields)
    if not requested:
        return
    if requested & planning_fields:
        if actor != "PLN" or not requested <= planning_fields:
            raise ValueError("Only Planning can update equipment classification and overhaul interval")
    elif requested & inspection_fields:
        if actor != "INSP" or not requested <= inspection_fields:
            raise ValueError("Only Inspection can update equipment condition")
    elif "vibration" in requested:
        raise ValueError("Vibration readings are not implemented")
    else:
        raise ValueError(f"Equipment fields are not currently editable: {', '.join(sorted(requested))}")
    vals = {}
    for k, v in fields.items():
        if k in ("run_hours", "overhaul_interval", "last_overhaul_hours", "vibration"):
            v = None if v in (None, "") else float(v)
            if v is not None and v < 0:
                raise ValueError("Numeric values cannot be negative")
        elif k == "eq_class":
            v = (v or "").strip() or None
            v = " ".join(v.split()) if v else None   # نوع المعدة نص حر يكتبه المخطط
        elif k == "maint_dept":
            v = (v or "").strip() or None
            if v and v not in dept_codes("MAINTENANCE"):
                raise ValueError("Maintenance department must be M, E, or I")
        elif k == "condition":
            v = (v or "").strip() or None
            if v and v not in CONDITION:
                raise ValueError("Invalid equipment condition")
        elif isinstance(v, str):
            v = v.strip()
        vals[k] = v
    if not vals:
        return
    if "condition" in vals:
        vals["readings_date"] = _today().isoformat()
    sets = ",".join(f"{k}=?" for k in vals)
    with tx() as conn:
        previous = conn.execute(
            f"SELECT {','.join(vals)} FROM equipment WHERE id=?", (equipment_id,)).fetchone()
        if not previous:
            raise ValueError("Equipment does not exist")
        changed = [(key, previous[key], vals[key]) for key in fields
                   if previous[key] != vals[key]]
        conn.execute(f"UPDATE equipment SET {sets} WHERE id=?", [*vals.values(), equipment_id])
        if event_doc_no:
            labels = {"condition": "Equipment condition", "vibration": "Vibration (mm/s)"}
            for key, old_value, new_value in changed:
                log_event(conn, event_doc_no, "TIR_EQUIPMENT_UPDATED", actor or "INSP",
                          f"{labels.get(key, key)} updated from inspection report",
                          field=labels.get(key, key), old_value=old_value, new_value=new_value)


def pm_classes(dept):
    return [r["eq_class"] for r in query(
        "SELECT DISTINCT eq_class FROM equipment WHERE maint_dept=? AND eq_class IS NOT NULL"
        " AND eq_class!='' ORDER BY eq_class", (dept,))]


def pm_equipment(dept):
    """معدات القسم + المعدات غير المسندة لأي قسم (لتصنيفها)."""
    rows = query("SELECT * FROM equipment WHERE maint_dept=? OR maint_dept IS NULL"
                 " OR maint_dept='' ORDER BY maint_dept DESC, COALESCE(tag_no,''), name", (dept,))
    for r in rows:
        r["equip"] = equipment_label(r["tag_no"], r["name"], r["location"])
    return rows


def pm_status_cache():
    """حالات WR ومستنداته التابعة؛ لا يكتمل البند قبل قبول WO/SR وإرسال تقارير التفتيش."""
    wr = {r["doc_no"]: r["status"] for r in query(
        "SELECT doc_no, status FROM work_requests"
    )}
    docs = {}
    for j in query(
        "SELECT wr_no, status, progress, accepted_date, auto_closed_at "
        "FROM jobs WHERE wr_no IS NOT NULL"
    ):
        status = j["status"]
        if status == "C" and not (j.get("accepted_date") or j.get("auto_closed_at")):
            status = "O"
        docs.setdefault(j["wr_no"], []).append((status, j["progress"] or 0))
    for sr in query(
        "SELECT wr_no, status, accepted_date FROM service_requests WHERE wr_no IS NOT NULL"
    ):
        status = sr["status"]
        if status == "C" and not sr.get("accepted_date"):
            status = "O"
        docs.setdefault(sr["wr_no"], []).append((status, 0))
    for tir in query(
        "SELECT COALESCE(ir.wr_no, j.wr_no) AS wr_no, ir.status, ir.sent_at "
        "FROM inspection_reports ir LEFT JOIN jobs j ON j.doc_no=ir.job_no "
        "WHERE COALESCE(ir.wr_no, j.wr_no) IS NOT NULL"
    ):
        # Parent Inspection Request is complete only after Planning has sent every
        # independent report. Submitted-but-undispatched reports are not complete.
        status = tir["status"] if tir["status"] != "C" or tir.get("sent_at") else "O"
        docs.setdefault(tir["wr_no"], []).append((status, 0))
    return wr, docs


def pm_status(wr_no, cache=None):
    """حالة بند الخطة من طلبه ومستنداته التابعة."""
    if not wr_no or wr_no == "PENDING":
        return "PLANNED"
    wr, docs = cache or pm_status_cache()
    if wr_no not in wr:
        return "PLANNED"
    if wr[wr_no] in ("CANCELLED", "REJECTED"):
        return "PLANNED"
    if wr[wr_no] == "RETURNED":
        return "RETURNED"
    d = docs.get(wr_no, [])
    if not d:
        return "REQ"
    if all(status == "C" for status, _ in d):
        return "C"
    if any(status == "O" or progress > 0 for status, progress in d):
        return "O"
    return "WO"


def pm_grid(year, dept, plan_type, eq_class=None):
    sql = ("SELECT s.*, e.tag_no, e.name, e.location FROM pm_schedule s"
           " JOIN equipment e ON e.id=s.equipment_id"
           " WHERE s.year=? AND s.dept=? AND s.plan_type=?")
    par = [year, dept, plan_type]
    if eq_class:
        sql += " AND s.eq_class=?"
        par.append(eq_class)
    rows = query(sql + " ORDER BY s.eq_class, s.month, COALESCE(e.tag_no,''), e.name", par)
    pc = pm_status_cache()
    for r in rows:
        r["equip"] = equipment_label(r["tag_no"], r["name"], r["location"])
        r["status"] = pm_status(r["wr_no"], pc)
        r["symbol"] = PM_SYMBOL[r["status"]]
        r["status_ar"] = PM_STATUS_AR[r["status"]]
    return rows


def _pm_item(conn, item_id):
    it = conn.execute("SELECT * FROM pm_schedule WHERE id=?", (item_id,)).fetchone()
    if not it:
        raise ValueError("Plan item does not exist")
    return it


def pm_move(item_id, month, actor=None):
    if actor != "PLN":
        raise ValueError("Only Planning can move annual plan items")
    if not 1 <= int(month) <= 12:
        raise ValueError("Invalid month")
    with tx() as conn:
        it = _pm_item(conn, item_id)
        if it["wr_no"]:
            raise ValueError("A Work Request has been issued for this item; it cannot be moved")
        conn.execute("UPDATE pm_schedule SET month=? WHERE id=?", (int(month), item_id))


def pm_remove(item_id, actor=None):
    if actor != "PLN":
        raise ValueError("Only Planning can remove annual plan items")
    with tx() as conn:
        it = _pm_item(conn, item_id)
        if it["wr_no"]:
            raise ValueError("A Work Request has been issued for this item; it cannot be deleted")
        conn.execute("DELETE FROM pm_schedule WHERE id=?", (item_id,))


def pm_issue_wr(item_id, actor=None):
    """لم يعد مسموحاً: طلب العمل من الخطة يصدره قسم الإنتاج المشغّل فقط (plan_send_wr)."""
    raise ValueError("Annual Plan Work Requests can only be submitted by the operating Production department for the equipment")


def _norm_tag(t):
    return re.sub(r"[^A-Z0-9]", "", (t or "").upper())


def _norm_text(s):
    return " ".join((s or "").lower().split())


def plan_known_types():
    """أنواع المعدات المستخدمة سابقاً (اقتراحات عند تنزيل القالب)."""
    got = [r["t"] for r in query(
        "SELECT eq_type AS t FROM plan_items WHERE eq_type IS NOT NULL AND eq_type!=''"
        " GROUP BY eq_type ORDER BY MIN(id)")]
    for r in query("SELECT DISTINCT eq_class AS t FROM equipment"
                   " WHERE eq_class IS NOT NULL AND eq_class!='' ORDER BY eq_class"):
        if _norm_text(r["t"]) not in {_norm_text(x) for x in got}:
            got.append(r["t"])
    return got


def plan_preview(year, prod_dept, sheets):
    """معاينة الاستيراد دون حفظ. sheets = {نوع_معدة: [ {row, tags, location, ptype, depts,
    months, notes} ]}. الصف الواحد بند واحد قد يضم عدة معدات (tags). لكل معدة سطر معاينة:
    MATCH (Tag مسجل) / SIMILAR (مشابه لمسجل) / NEW (معدة جديدة)."""
    equips = query("SELECT id, tag_no, location, op_dept, eq_class FROM equipment"
                   " WHERE tag_no IS NOT NULL")
    by_tag = {e["tag_no"].strip().upper(): e for e in equips}
    by_norm = {}
    for e in equips:
        by_norm.setdefault(_norm_tag(e["tag_no"]), e)
    out = []
    for etype, rows in sheets.items():
        for r in rows:
            for tag in r["tags"]:
                e = by_tag.get(tag.strip().upper())
                status, match = ("MATCH", e) if e else ("NEW", None)
                if not e:
                    s = by_norm.get(_norm_tag(tag))
                    if s:
                        status, match = "SIMILAR", s
                warns = []
                if status == "MATCH":
                    if match.get("op_dept") and match["op_dept"] != prod_dept:
                        warns.append(f"Registered under Production department {dept_en(match['op_dept'])}")
                    if match.get("eq_class") and _norm_text(match["eq_class"]) != _norm_text(etype):
                        warns.append("Registered as equipment type "
                                     + EQ_CLASSES.get(match["eq_class"], match["eq_class"]))
                out.append({"key": f"{etype}|{r['row']}|{tag}", "item_key": f"{etype}|{r['row']}",
                            "eq_type": etype, "row": r["row"], "tag": tag,
                            "n_tags": len(r["tags"]), "location": r["location"],
                            "ptype": r["ptype"], "depts": r["depts"], "months": r["months"],
                            "notes": r["notes"], "status": status,
                            "match_id": match["id"] if match else None,
                            "match_tag": match["tag_no"] if match else None,
                            "warn": "; ".join(warns)})
    return out


def plan_import(year, prod_dept, preview, links=None, approved_on=None, minutes_no=None,
                actor=None):
    """يحفظ الخطة المعتمدة. links: {key: 'LINK'|'NEW'} للصفوف SIMILAR (الافتراضي ربط).
    الصف المشترك بين أقسام الصيانة (والجهات الخارجية) يُنشئ بنداً لكل قسم؛ والصف الذي يضم
    عدة معدات بند واحد (طلب عمل واحد). كل بند (صف × شهر) له كود ثابت AP-REF-27-001 لا يُعاد
    استخدامه، ويبقى كما هو عند إعادة الاستيراد إذا لم تتغير معداته ونوعه وشهره.
    يستبدل الاستيراد بنود أنواع المعدات الموجودة في الملف فقط (التي لم يصدر لها طلب عمل)."""
    if actor != "PLN":
        raise ValueError("Annual Plan can only be uploaded by Planning & Programming")
    if prod_dept not in dept_codes("PRODUCTION"):
        raise ValueError("The Production department in the template is invalid")
    if not preview:
        raise ValueError("The file contains no items to import")
    links = links or {}
    year = int(year)
    types = sorted({p["eq_type"] for p in preview})
    marks = ",".join("?" * len(types))
    added = created = 0
    with tx() as conn:
        # أكواد البنود الحالية بتوقيع (نوع المعدة، نوع الخطة، الشهر، مجموعة المعدات)
        grp = {}
        for r in conn.execute(
                "SELECT plan_code, eq_type, plan_type, month, equipment_id FROM plan_items"
                f" WHERE year=? AND prod_dept=? AND plan_code IS NOT NULL "
                f"AND plan_type IN ('OVERHAUL','PM') AND eq_type IN ({marks})",
                [year, prod_dept] + types):
            g = grp.setdefault(r["plan_code"], {"b": (r["eq_type"], r["plan_type"], r["month"]),
                                                "e": set()})
            g["e"].add(r["equipment_id"])
        old_codes = {(g["b"], frozenset(g["e"])): code for code, g in grp.items()}
        conn.execute(
            "INSERT INTO plan_headers(year,prod_dept,approved_on,minutes_no,imported_at,"
            "imported_by) VALUES(?,?,?,?,?,?) ON CONFLICT(year,prod_dept) DO UPDATE SET "
            "approved_on=COALESCE(excluded.approved_on, plan_headers.approved_on),"
            " minutes_no=COALESCE(excluded.minutes_no, plan_headers.minutes_no),"
            " imported_at=excluded.imported_at, imported_by=excluded.imported_by",
            (year, prod_dept, _iso(approved_on) if approved_on else None,
             _clean(minutes_no) or None, _stamp(), actor))
        conn.execute("DELETE FROM plan_items WHERE year=? AND prod_dept=? AND wr_no IS NULL "
                     "AND plan_type IN ('OVERHAUL','PM')"
                     f" AND eq_type IN ({marks})", [year, prod_dept] + types)
        # 1) تحديد معدات كل صف (وإنشاء المعدات الجديدة)
        eids, item_eq = {}, {}
        for p in preview:
            eid = p["match_id"]
            if p["status"] == "SIMILAR" and links.get(p["key"], "LINK") == "NEW":
                eid = None
            if eid is None:
                tag = p["tag"].strip()
                ex = conn.execute("SELECT id FROM equipment WHERE tag_no=?", (tag,)).fetchone()
                if ex:
                    eid = ex["id"]
                else:
                    cur = conn.execute(
                        "INSERT INTO equipment(tag_no,name,location,op_dept,maint_dept,eq_class)"
                        " VALUES(?,?,?,?,?,?)",
                        (tag, "", _clean(p["location"]), prod_dept,
                         next((x for x in p["depts"] if x in ("M", "E", "I")), None),
                         p["eq_type"]))
                    eid, created = cur.lastrowid, created + 1
            conn.execute("UPDATE equipment SET op_dept=? WHERE id=? AND"
                         " (op_dept IS NULL OR op_dept='')", (prod_dept, eid))
            conn.execute("UPDATE equipment SET eq_class=? WHERE id=? AND"
                         " (eq_class IS NULL OR eq_class='')", (p["eq_type"], eid))
            if _clean(p["location"]):
                conn.execute("UPDATE equipment SET location=? WHERE id=? AND"
                             " (location IS NULL OR location='')", (_clean(p["location"]), eid))
            eids[p["key"]] = eid
            item_eq.setdefault(p["item_key"], set()).add(eid)
        # 2) كود لكل (صف × شهر): القديم إن تطابق التوقيع، وإلا كود جديد
        codes = {}
        for p in preview:
            for m in p["months"]:
                k = (p["item_key"], int(m))
                if k in codes:
                    continue
                sig = ((p["eq_type"], p["ptype"], int(m)), frozenset(item_eq[p["item_key"]]))
                codes[k] = old_codes.get(sig) or _next_number(
                    conn, "AP", prod_dept, date(year, 1, 1))
        # 3) إدراج البنود
        for p in preview:
            for dept in p["depts"]:
                for m in p["months"]:
                    cur = conn.execute(
                        "INSERT OR IGNORE INTO plan_items(year,prod_dept,dept,plan_type,"
                        "equipment_id,month,notes,eq_type,item_key,plan_code)"
                        " VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (year, prod_dept, dept, p["ptype"], eids[p["key"]], int(m),
                         p["notes"] or None, p["eq_type"], p["item_key"],
                         codes[(p["item_key"], int(m))]))
                    added += cur.rowcount
        log_event(conn, f"PLAN-{prod_dept}-{year}", "PLAN_IMPORTED", actor,
                  f"{added} item(s) — {', '.join(types)}")
    return {"items": added, "new_equipment": created, "types": types}



def inspection_plan_import(year, prod_dept, preview, approved_on=None, minutes_no=None,
                           actor=None):
    """Import Annual Inspection Plan rows without modifying maintenance-plan headers or equipment classes."""
    if actor != "PLN":
        raise ValueError("Annual Inspection Plan can only be uploaded by Planning & Programming")
    if prod_dept not in dept_codes("PRODUCTION"):
        raise ValueError("The Production department in the template is invalid")
    if not preview:
        raise ValueError("The file contains no inspection plan items")
    if any(str(row.get("executing_department") or "").strip().upper() != "INSP"
           for row in preview):
        raise ValueError("Annual Inspection Plan items must be assigned to the Inspection department")
    year = int(year)
    types = sorted({str(row["inspection_type"]).strip() for row in preview})
    key = f"annual_inspection_plan:{year}:{prod_dept}"
    added = 0
    with tx() as conn:
        old = {}
        for row in conn.execute(
            "SELECT plan_code,eq_type,month,equipment_id FROM plan_items "
            "WHERE year=? AND prod_dept=? AND plan_type LIKE 'INSPECTION:%' "
            "AND plan_code IS NOT NULL", (year, prod_dept)
        ):
            old.setdefault((row["eq_type"], row["month"]), {}).setdefault(
                row["plan_code"], set()
            ).add(row["equipment_id"])
        signatures = {
            (kind, month, frozenset(ids)): code
            for (kind, month), groups in old.items()
            for code, ids in groups.items()
        }
        # Replace only unlinked inspection-plan items represented by this import.
        if types:
            marks = ",".join("?" for _ in types)
            conn.execute(
                "DELETE FROM plan_items WHERE year=? AND prod_dept=? "
                "AND plan_type LIKE 'INSPECTION:%' AND wr_no IS NULL "
                f"AND eq_type IN ({marks})", [year, prod_dept] + types
            )
        for item in preview:
            tag = str(item["equipment_number"]).strip()
            equipment = conn.execute(
                "SELECT id FROM equipment WHERE UPPER(TRIM(tag_no))=UPPER(?)", (tag,)
            ).fetchone()
            if equipment:
                equipment_id = equipment["id"]
            else:
                cur = conn.execute(
                    "INSERT INTO equipment(tag_no,name,location,op_dept) VALUES(?,?,?,?)",
                    (tag, "", str(item.get("location") or "").strip(), prod_dept)
                )
                equipment_id = cur.lastrowid
            kind = str(item["inspection_type"]).strip()
            month = int(item["month"])
            signature = (kind, month, frozenset((equipment_id,)))
            code = signatures.get(signature) or _next_number(
                conn, "IP", prod_dept, date(year, 1, 1)
            )
            cur = conn.execute(
                "INSERT OR IGNORE INTO plan_items(year,prod_dept,dept,plan_type,"
                "equipment_id,month,notes,eq_type,item_key,plan_code) "
                "VALUES(?,?,?,?,?,?,?,?,?,?)",
                (year, prod_dept, item["executing_department"], f"INSPECTION:{kind}",
                 equipment_id, month, item.get("notes") or None, kind,
                 f"{kind}|{tag}|{month}", code)
            )
            added += cur.rowcount
        metadata = {
            "year": year, "prod_dept": prod_dept,
            "approved_on": _iso(approved_on) if approved_on else None,
            "minutes_no": _clean(minutes_no) or None,
            "imported_at": _stamp(), "imported_by": actor,
        }
        conn.execute(
            "INSERT INTO settings(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, json.dumps(metadata, ensure_ascii=False))
        )
        log_event(conn, f"IP-{prod_dept}-{year}", "INSPECTION_PLAN_IMPORTED",
                  actor, f"{added} item(s) — {', '.join(types)}")
    return {"items": added, "types": types}


def inspection_plan_header(year, prod_dept):
    key = f"annual_inspection_plan:{int(year)}:{prod_dept}"
    rows = query("SELECT value FROM settings WHERE key=?", (key,))
    if not rows:
        return None
    try:
        value = json.loads(rows[0]["value"])
        return value if isinstance(value, dict) else None
    except (TypeError, ValueError):
        return None


def inspection_plan_items(year, prod_dept):
    return query(
        "SELECT i.*,e.tag_no,e.name AS equipment_name,e.location "
        "FROM plan_items i JOIN equipment e ON e.id=i.equipment_id "
        "WHERE i.year=? AND i.prod_dept=? "
        "AND i.plan_type LIKE 'INSPECTION:%' ORDER BY i.eq_type,e.tag_no,i.month,i.id",
        (int(year), prod_dept),
    )


def plan_header(year, prod_dept):
    r = query("SELECT * FROM plan_headers WHERE year=? AND prod_dept=?", (year, prod_dept))
    return r[0] if r else None


def plan_types_present(year, prod_dept, dept, plan_type):
    """أنواع المعدات التي لها بنود في هذه الخطة (بترتيب ورودها في الاستيراد)."""
    return [r["t"] for r in query(
        "SELECT COALESCE(eq_type,'') AS t FROM plan_items"
        " WHERE year=? AND prod_dept=? AND dept=? AND plan_type=?"
        " GROUP BY COALESCE(eq_type,'') ORDER BY MIN(id)", (year, prod_dept, dept, plan_type))]


def plan_grid(year, prod_dept, dept, plan_type, eq_type=None):
    """صف لكل معدة: months = {شهر: بند} + shared = أقسام صيانة أخرى تشاركها العمل."""
    sql = ("SELECT i.*, e.tag_no, e.location FROM plan_items i"
           " JOIN equipment e ON e.id=i.equipment_id"
           " WHERE i.year=? AND i.prod_dept=? AND i.dept=? AND i.plan_type=?")
    par = [year, prod_dept, dept, plan_type]
    if eq_type is not None:
        sql += " AND COALESCE(i.eq_type,'')=?"
        par.append(eq_type)
    rows = query(sql + " ORDER BY COALESCE(e.tag_no,''), i.month", par)
    others = {}
    for r in query("SELECT DISTINCT equipment_id, plan_type, dept FROM plan_items"
                   " WHERE year=? AND prod_dept=?", (year, prod_dept)):
        others.setdefault((r["equipment_id"], r["plan_type"]), set()).add(r["dept"])
    grid, cache, pc = {}, {}, pm_status_cache()
    cur = _today().year * 12 + _today().month
    for r in rows:
        g = grid.setdefault(r["equipment_id"], {
            "equipment_id": r["equipment_id"], "tag": r["tag_no"] or "",
            "location": r["location"] or "", "notes": "", "months": {},
            "shared": sorted(others.get((r["equipment_id"], plan_type), set()) - {dept})})
        if r["wr_no"] not in cache:
            cache[r["wr_no"]] = pm_status(r["wr_no"], pc)
        st_ = cache[r["wr_no"]]
        unexec = (r["year"] * 12 + r["month"]) < cur and st_ != "C"
        sym = PM_SYMBOL[st_]
        if unexec:        # شهره مضى ولم يكتمل: 🟧 بقي بقرار التخطيط مع سببه، 🟥 بانتظار القرار
            sym = "🟧" if r["decision"] == "KEPT" else "🟥"
        g["months"][r["month"]] = {"id": r["id"], "wr_no": r["wr_no"], "status": st_,
                                   "symbol": sym, "decision": r["decision"], "unexec": unexec,
                                   "reason": r["decision_note"] or ""}
        if r["notes"] and not g["notes"]:
            g["notes"] = r["notes"]
    return list(grid.values())


# ----------------------------------------------------------------------------
# تنفيذ الخطة: الاستحقاق من أول كل شهر؛ يرسل قسم الإنتاج المشغّل طلب عمل واحداً لكل بند،
# ثم يصدر التخطيط أوامر العمل وطلبات الخدمة المطلوبة (ولا يصدر شيئاً قبل وصول الطلب).
# البند = صف في القالب × شهر، وقد يضم عدة معدات. جهة Other: يصدر التخطيط طلب خدمة.
# ----------------------------------------------------------------------------
def _plan_groups(extra_sql="", params=()):
    rows = query(
        "SELECT i.*, e.tag_no, e.location FROM plan_items i"
        " JOIN equipment e ON e.id=i.equipment_id WHERE 1=1 " + extra_sql +
        " ORDER BY i.year, i.month, i.id", params)
    items = {}
    for r in rows:
        key = r["item_key"] or f"E{r['equipment_id']}|{r['plan_type']}"
        ref = f"{r['year']}|{r['prod_dept']}|{key}|{r['month']}"
        it = items.setdefault(ref, {
            "ref": ref, "year": r["year"], "month": r["month"], "prod_dept": r["prod_dept"],
            "eq_type": r["eq_type"] or "", "plan_type": r["plan_type"], "tags": [],
            "locations": [], "depts": [], "notes": "", "wr_no": None, "wr_nos": [],
            "wr_status": None, "wr_reason": "", "wr_conflict": False, "code": None,
            "cancelled_wr_no": None, "cancelled_wr_reason": "", "cancelled_wr_nos": [],
            "decision": None, "reason": ""})
        if r["decision"] and not it["decision"]:
            it["decision"], it["reason"] = r["decision"], r["decision_note"] or ""
        if r["plan_code"] and not it["code"]:
            it["code"] = r["plan_code"]
        if r["tag_no"] and r["tag_no"] not in it["tags"]:
            it["tags"].append(r["tag_no"])
        if r["location"] and r["location"] not in it["locations"]:
            it["locations"].append(r["location"])
        if r["dept"] not in it["depts"]:
            it["depts"].append(r["dept"])
        if r["notes"] and not it["notes"]:
            it["notes"] = r["notes"]
        if r["wr_no"] and r["wr_no"] not in ("PENDING",) and r["wr_no"] not in it["wr_nos"]:
            it["wr_nos"].append(r["wr_no"])
    linked = query(
        "SELECT doc_no, plan_ref, status, reject_reason, created_at FROM work_requests "
        "ORDER BY created_at, doc_no"
    )
    statuses = {row["doc_no"]: row for row in linked}
    for row in linked:
        item = items.get(row["plan_ref"])
        if item is not None and row["doc_no"] not in item["wr_nos"]:
            item["wr_nos"].append(row["doc_no"])
    for item in items.values():
        # CLOSED requests remain visible as completed history, but do not block
        # a new request when a new maintenance need is approved for this item.
        active = [
            no for no in item["wr_nos"]
            if statuses.get(no, {}).get("status") not in ("CANCELLED", "REJECTED", "CLOSED")
        ]
        completed = [
            no for no in item["wr_nos"]
            if statuses.get(no, {}).get("status") == "CLOSED"
        ]
        item["active_wr_no"] = active[0] if active else None
        item["wr_conflict"] = len(active) > 1
        item["wr_no"] = item["active_wr_no"] or (completed[-1] if completed else None)
        if item["wr_no"]:
            row = statuses.get(item["wr_no"], {})
            item["wr_status"] = row.get("status")
            item["wr_reason"] = row.get("reject_reason") or ""
        cancelled = [
            no for no in item["wr_nos"]
            if statuses.get(no, {}).get("status") == "CANCELLED"
        ]
        item["cancelled_wr_nos"] = cancelled
        if cancelled:
            item["cancelled_wr_no"] = cancelled[-1]
            item["cancelled_wr_reason"] = (
                statuses.get(cancelled[-1], {}).get("reject_reason") or ""
            )
    return items


def plan_due_items(prod_dept=None, on_date=None, plan_type="MAINTENANCE"):
    """Return due items from one annual-plan stream; inspection is opt-in and separate."""
    today = on_date or _today()
    cur = today.year * 12 + today.month
    plan_filter = (
        "i.plan_type LIKE 'INSPECTION:%'"
        if str(plan_type or "").upper() == "INSPECTION"
        else "i.plan_type IN ('OVERHAUL','PM')"
    )
    sql, par = (
        f" AND {plan_filter} AND (i.year*12+i.month) <= ? "
        "AND COALESCE(i.decision,'')!='CANCELLED'",
        [cur],
    )
    if prod_dept:
        sql += " AND i.prod_dept=?"
        par.append(prod_dept)
    out, pc = [], pm_status_cache()
    for it in _plan_groups(sql, par).values():
        it["late"] = cur - (it["year"] * 12 + it["month"])
        it["state"] = "SENT" if it["wr_no"] else ("OVERDUE" if it["late"] > 0 else "DUE")
        it["status"] = pm_status(it["wr_no"], pc) if it["wr_no"] else "PLANNED"
        it["unexec"] = it["late"] > 0 and it["status"] != "C"
        out.append(it)
    out.sort(key=lambda x: (x["year"], x["month"], x["eq_type"], x["tags"][:1]))
    return out


def plan_send_wr(ref, actor, note=None):
    """يرسل قسم الإنتاج المشغّل طلب عمل واحداً للبند (حتى لو ضم عدة معدات)."""
    parts = (ref or "").split("|")
    if len(parts) < 4:
        raise ValueError("Invalid plan item")
    prod = parts[1]
    if prod not in dept_codes("PRODUCTION") or actor != prod:
        raise ValueError("Annual Plan Work Requests can only be submitted by the operating Production department for equipment")
    it = next((x for x in (
        plan_due_items(prod) + plan_due_items(prod, plan_type="INSPECTION")
    ) if x["ref"] == ref), None)
    if not it:
        raise ValueError("This item is not yet due (due date is the first day of the month), or the item does not exist")
    if it.get("wr_conflict"):
        raise ValueError("Multiple active Work Requests are linked to this plan item; Planning review is required")
    if it.get("active_wr_no"):
        raise ValueError(
            f"A Work Request has already been submitted for this item ({it['active_wr_no']})"
        )
    year, month, key = int(parts[0]), int(parts[-1]), "|".join(parts[2:-1])
    where = (" WHERE year=? AND prod_dept=? AND month=? AND"
             " COALESCE(item_key, 'E'||equipment_id||'|'||plan_type)=?")
    par = (year, prod, month, key)
    with tx() as conn:       # تحقق من المستندات النشطة ثم احجز جميع صفوف البند
        active = conn.execute(
            "SELECT doc_no FROM work_requests WHERE plan_ref=? "
            "AND status NOT IN ('CANCELLED','REJECTED','CLOSED') ORDER BY created_at, doc_no",
            (ref,),
        ).fetchall()
        if active:
            raise ValueError(
                f"A Work Request is already active for this item ({active[0]['doc_no']})"
            )
        changed = conn.execute(
            "UPDATE plan_items SET wr_no='PENDING'" + where +
            " AND (wr_no IS NULL OR wr_no IN (SELECT doc_no FROM work_requests "
            "WHERE status IN ('CANCELLED','REJECTED','CLOSED')))",
            par,
        ).rowcount
        if changed == 0:
            raise ValueError("A Work Request has already been submitted for this item")
    try:
        is_inspection = str(it["plan_type"]).startswith("INSPECTION:")
        internal = [x for x in it["depts"] if x in ("M", "E", "I")]
        has_ext = "OTH" in it["depts"]
        if is_inspection:
            # Inspection plan items still create an ordinary WR. Planning selects
            # Inspection Request from the normal WR review actions.
            need, exec_dept = None, ""
            plan_label = f"Inspection — {it['eq_type'] or 'General'}"
        else:
            need = "BOTH" if internal and has_ext else ("WO" if internal else "SR")
            exec_dept = internal[0] if len(internal) == 1 else ""
            plan_label = PLAN_TYPES[it["plan_type"]].split(" (")[0]
        desc = (f"{plan_label} Planned ({MONTHS_EN[month - 1]} "
                f"{year}) — {it['eq_type'] or 'Equipment'}: {', '.join(it['tags'])}")
        if it["code"]:
            desc = f"{it['code']} — {desc}"
        if it["notes"]:
            desc += f" — Plan Notes: {it['notes']}"
        if _clean(note):
            desc += f" — Production Note: {_clean(note)}"
        no = create_wr(_today(), prod, exec_dept, desc, tag_no=it["tags"][0],
                       location=(it["locations"] or [""])[0], actor=prod, need=need,
                       plan_ref=ref, plan_code=it["code"])
        with tx() as conn:
            conn.execute("UPDATE plan_items SET wr_no=?" + where + " AND wr_no='PENDING'",
                         (no,) + par)
    except Exception:
        with tx() as conn:
            conn.execute("UPDATE plan_items SET wr_no=NULL" + where + " AND wr_no='PENDING'", par)
        raise
    return no


def plan_wr_info(wr_no):
    """بيانات بند الخطة الذي نشأ منه طلب العمل (للتخطيط عند الإصدار) أو None."""
    w = query("SELECT plan_ref FROM work_requests WHERE doc_no=?", (wr_no,))
    if not w or not w[0]["plan_ref"]:
        return None
    parts = w[0]["plan_ref"].split("|")
    key = "|".join(parts[2:-1])
    got = _plan_groups(" AND i.year=? AND i.prod_dept=? AND i.month=? AND"
                       " COALESCE(i.item_key, 'E'||i.equipment_id||'|'||i.plan_type)=?",
                       (int(parts[0]), parts[1], int(parts[-1]), key))
    return next(iter(got.values()), None)


def plan_items_list(year, prod_dept, dept=None, plan_type=None):
    """بنود الخطة (صف × شهر) بكودها وحالتها؛ dept/plan_type للتصفية (اختياريان)."""
    sql, par = " AND i.year=? AND i.prod_dept=?", [int(year), prod_dept]
    if plan_type:
        sql += " AND i.plan_type=?"
        par.append(plan_type)
    out, cache, pc = [], {}, pm_status_cache()
    for it in _plan_groups(sql, par).values():
        if dept and dept not in it["depts"]:
            continue
        w = it["wr_no"]
        if w not in cache:
            cache[w] = pm_status(w, pc)
        it["status"] = cache[w]
        it["unexec"] = (it["year"] * 12 + it["month"]) < (_today().year * 12 + _today().month) \
            and it["status"] != "C"
        out.append(it)
    out.sort(key=lambda x: (x["month"], x["eq_type"], x["code"] or ""))
    return out


def plan_code_docs(code):
    """كل مستندات بند الخطة: طلب العمل وأوامر العمل وطلبات الخدمة والتفتيش."""
    if not code:
        return []
    out = []
    for r in query("SELECT doc_no, doc_date, description, status FROM work_requests"
                   " WHERE plan_code=? ORDER BY doc_no", (code,)):
        out.append(dict(r, kind="Work Request", status_ar=WR_STATUS.get(r["status"], r["status"])))
    for r in query("SELECT doc_no, doc_date, description, status, progress FROM jobs"
                   " WHERE plan_code=? ORDER BY doc_no", (code,)):
        out.append(dict(r, kind="Work Order", status_ar=STATUS.get(r["status"], r["status"])))
    for r in query("SELECT doc_no, doc_date, description, status FROM service_requests"
                   " WHERE plan_code=? ORDER BY doc_no", (code,)):
        out.append(dict(r, kind="Service Request", status_ar=STATUS.get(r["status"], r["status"])))
    for r in query("SELECT doc_no, doc_date, scope AS description, status FROM"
                   " inspection_reports WHERE plan_code=? ORDER BY doc_no", (code,)):
        out.append(dict(r, kind="Inspection Request", status_ar=TIR_STATUS.get(r["status"], r["status"]),
                        description=TIR_SCOPE.get(r["description"], r["description"])))
    return out


def equipment_history(tag_no, limit=None):
    """سجل أعمال معدة: ما سُجّل باسمها مباشرة + ما صدر على بنود الخطة التي تضمها
    (حتى لو كانت ثاني معدة في بند متعدد المعدات)."""
    if not tag_no:
        return []
    codes = [r["plan_code"] for r in query(
        "SELECT DISTINCT i.plan_code FROM plan_items i JOIN equipment e ON e.id=i.equipment_id"
        " WHERE e.tag_no=? AND i.plan_code IS NOT NULL", (tag_no,))]
    cond, par = "tag_no=?", [tag_no]
    if codes:
        cond += f" OR plan_code IN ({','.join('?' * len(codes))})"
        par += codes
    out = []
    for kind, table, stat in (("Work Request", "work_requests", WR_STATUS),
                              ("Work Order / Job Card", "jobs", STATUS),
                              ("Service Request", "service_requests", STATUS),
                              ("Inspection Request", "inspection_reports", TIR_STATUS)):
        for r in query(f"SELECT doc_no, doc_date, status, plan_code FROM {table} WHERE {cond}", par):
            out.append(dict(r, kind=kind, status_ar=stat.get(r["status"], r["status"]),
                            via_plan=bool(r["plan_code"] and r["plan_code"] in codes)))
    out.sort(key=lambda r: (r["doc_date"], r["doc_no"]), reverse=True)
    return out[:limit] if limit else out


def _backfill_plan_codes(conn):
    """يعطي كوداً لبنود خطط قديمة بلا كود، ويعبّئه في طلباتها ومستنداتها."""
    todo = conn.execute("SELECT COUNT(*) n FROM plan_items WHERE plan_code IS NULL").fetchone()["n"]
    if not todo:
        return
    groups = {}
    for r in conn.execute("SELECT id, year, prod_dept, month, item_key, plan_type, equipment_id"
                          " FROM plan_items WHERE plan_code IS NULL ORDER BY year, month, id"):
        key = (r["year"], r["prod_dept"], r["item_key"] or f"E{r['equipment_id']}|{r['plan_type']}",
               r["month"])
        groups.setdefault(key, []).append(r["id"])
    for (year, prod, _k, _m), ids in groups.items():
        code = _next_number(conn, "AP", prod, date(year, 1, 1))
        conn.execute(f"UPDATE plan_items SET plan_code=? WHERE id IN ({','.join('?' * len(ids))})",
                     [code] + ids)
    # الطلبات التي نشأت من الخطة قبل وجود الكود
    for w in conn.execute("SELECT doc_no, plan_ref FROM work_requests"
                          " WHERE plan_ref IS NOT NULL AND plan_code IS NULL").fetchall():
        p = w["plan_ref"].split("|")
        row = conn.execute(
            "SELECT plan_code FROM plan_items WHERE year=? AND prod_dept=? AND month=? AND"
            " COALESCE(item_key, 'E'||equipment_id||'|'||plan_type)=? LIMIT 1",
            (int(p[0]), p[1], int(p[-1]), "|".join(p[2:-1]))).fetchone()
        if row:
            for t in ("work_requests", "jobs", "service_requests", "inspection_reports"):
                col = "doc_no" if t == "work_requests" else "wr_no"
                conn.execute(f"UPDATE {t} SET plan_code=? WHERE {col}=?", (row["plan_code"], w["doc_no"]))


# ----------------------------------------------------------------------------
# البند غير المنفذ: مضى شهره ولم يكتمل. قرار التخطيط: البقاء في الخطة مع تسجيل السبب
# (لا ترحيل ولا إلغاء). يبقى البند في مكانه ويظهر بسببه في الجدول وقوائم المتابعة.
# ----------------------------------------------------------------------------
def plan_unexecuted(prod_dept=None):
    """البنود التي مضى شهرها ولم تكتمل."""
    return [i for i in plan_due_items(prod_dept) if i["unexec"]]


def plan_add_note(code, note, actor):
    """يسجل ملاحظة متابعة من Planning دون تأجيل البند أو تغيير حالته."""
    if actor != "PLN":
        raise ValueError("Only Planning & Programming can record annual-plan notes")
    _require_daily_workday_type(_today(), actor, "recording annual-plan notes")
    note = " ".join((note or "").split())
    if not note:
        raise ValueError("Enter a Planning Note — required")
    with tx() as conn:
        exists = conn.execute(
            "SELECT 1 FROM plan_items WHERE plan_code=? LIMIT 1", (code,)
        ).fetchone()
        if not exists:
            raise ValueError("Annual plan item does not exist")
        conn.execute(
            "UPDATE plan_items SET decision='NOTE', decision_note=? WHERE plan_code=?",
            (note, code),
        )
        log_event(conn, code, "PLAN_NOTE", actor, note)


def plan_keep(code, reason, actor):
    """Compatibility wrapper: old retention action now records a Planning Note."""
    return plan_add_note(code, reason, actor)


def set_planning_report_significance(doc_no, selected, actor):
    """Record Planning's inclusion decision for an individual report activity."""
    if actor != "PLN":
        raise ValueError("Only Planning & Programming can select significant activities")
    selected = bool(selected)
    with tx() as conn:
        job = conn.execute(
            "SELECT doc_no,doc_type FROM jobs WHERE doc_no=?", (doc_no,)
        ).fetchone()
        if not job or job["doc_type"] not in ("WO", "JC"):
            raise ValueError("Select an existing Work Order or Job Card")
        log_event(
            conn, doc_no, "PLANNING_REPORT_SIGNIFICANT", actor,
            "Selected for the Planning management report" if selected
            else "Removed from the Planning management report",
            field="Significant report activity",
            old_value=None, new_value="SELECTED" if selected else "CLEARED",
        )




def plan_events(code):
    """سجل ملاحظات وقرارات التخطيط السابقة للبند."""
    return query(
        "SELECT ts, actor, note, event FROM events WHERE doc_no=? "
        "AND event IN ('PLAN_NOTE','PLAN_KEPT') ORDER BY id",
        (code,),
    )


# ----------------------------------------------------------------------------
# إعدادات التقارير الشهرية
# ----------------------------------------------------------------------------
def get_setting(key):
    """قيمة الإعداد (رقم إن أمكن)، وإلا القيمة الافتراضية."""
    r = query("SELECT value FROM settings WHERE key=?", (key,))
    v = r[0]["value"] if r else SETTINGS_DEFAULT[key][0]
    try:
        return float(v)
    except ValueError:
        return v


def settings_all():
    saved = {r["key"]: r["value"] for r in query("SELECT key, value FROM settings")}
    return [{"key": k, "label": lab, "value": saved.get(k, d), "default": d}
            for k, (d, lab) in SETTINGS_DEFAULT.items()
            if k not in ADMIN_ONLY_SETTING_KEYS]


def set_setting(key, value, actor=None):
    if actor != "PLN":
        raise ValueError("Only Planning & Programming changes settings")
    if key not in SETTINGS_DEFAULT:
        raise ValueError("Unknown setting")
    if key in ADMIN_ONLY_SETTING_KEYS:
        raise PermissionError("This setting can only be changed by the system administrator")
    value = str(value).strip()
    try:
        if float(value) <= 0:
            raise ValueError
    except ValueError:
        raise ValueError("Enter a positive number")
    with tx() as conn:
        conn.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key)"
                     " DO UPDATE SET value=excluded.value", (key, value))


def admin_set_suspension_alert_days(admin_token, days):
    """Update the long-suspension threshold using a live administrator session."""
    try:
        value = float(days)
    except (TypeError, ValueError):
        raise ValueError("Enter a valid number of days") from None
    if not math.isfinite(value) or value < 1 or value > 3650:
        raise ValueError("The threshold must be between 1 and 3650 days")
    normalized = f"{value:.2f}".rstrip("0").rstrip(".")
    with tx() as conn:
        admin = _admin_session_row(conn, admin_token)
        if not admin:
            raise PermissionError("A valid administrator session is required")
        old = conn.execute("SELECT value FROM settings WHERE key='suspension_alert_days'").fetchone()
        old_value = old["value"] if old else SETTINGS_DEFAULT["suspension_alert_days"][0]
        if str(old_value) == normalized:
            return
        conn.execute(
            "INSERT INTO settings(key,value) VALUES('suspension_alert_days',?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (normalized,)
        )
        conn.execute(
            "INSERT INTO admin_audit_log(username,action,old_value,new_value) VALUES(?,?,?,?)",
            (admin["username"], "LONG_SUSPENSION_THRESHOLD_CHANGED", str(old_value), normalized)
        )


def admin_set_labor_settings(admin_token, *, shift_hours, util_target,
                             supervisor_admin_min_hours):
    """Update plant-wide labor settings using a live administrator session."""
    values = {
        "shift_hours": shift_hours,
        "util_target": util_target,
        "supervisor_admin_min_hours": supervisor_admin_min_hours,
    }
    parsed = {}
    for key, value in values.items():
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"{SETTINGS_DEFAULT[key][1]} must be a number") from None
        if not math.isfinite(number) or number <= 0:
            raise ValueError(f"{SETTINGS_DEFAULT[key][1]} must be a finite number greater than zero")
        if key in ("shift_hours", "supervisor_admin_min_hours") and number > 24:
            raise ValueError(f"{SETTINGS_DEFAULT[key][1]} cannot exceed 24 hours")
        if key == "util_target" and number > 100:
            raise ValueError("Manpower utilization target cannot exceed 100%")
        parsed[key] = number
    if parsed["supervisor_admin_min_hours"] > parsed["shift_hours"]:
        raise ValueError("Supervisor administrative minimum cannot exceed the standard shift")
    normalized = {
        key: (f"{value:.4f}".rstrip("0").rstrip("."))
        for key, value in parsed.items()
    }

    with tx() as conn:
        admin = _admin_session_row(conn, admin_token)
        if not admin:
            raise PermissionError("A valid administrator session is required")
        for key, value in normalized.items():
            old = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
            old_value = old["value"] if old else SETTINGS_DEFAULT[key][0]
            if str(old_value) == value:
                continue
            conn.execute(
                "INSERT INTO settings(key,value) VALUES(?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )
            conn.execute(
                "INSERT INTO admin_audit_log(username,action,old_value,new_value) "
                "VALUES(?,?,?,?)",
                (admin["username"], f"LABOR_SETTING_{key.upper()}",
                 str(old_value), value),
            )


# ----------------------------------------------------------------------------
# بطاقات العمل السريع: يغلقها قسم الإنتاج الطالب يدوياً مع ملاحظة النتيجة.
# لا توجد حالة انتظار/تقدم أو إحالة تلقائية إلى التخطيط.
# ----------------------------------------------------------------------------
def close_job_card(doc_no, note, actor=None):
    """Production records the outcome and manually closes its Job Card."""
    _require_daily_workday_type(_today(), actor, "closing Job Cards")
    note = " ".join((note or "").split())
    if not note:
        raise ValueError("Enter an outcome note describing the work completed and anything remaining")
    with tx() as conn:
        job = conn.execute("SELECT * FROM jobs WHERE doc_no=?", (doc_no,)).fetchone()
        if not job:
            raise ValueError("Job Card does not exist")
        if job["doc_type"] != "JC":
            raise ValueError("Only a Job Card can be closed with this action")
        if job["status"] == "C":
            raise ValueError("This Job Card is already closed")
        if (not actor or actor not in dept_codes("PRODUCTION")
                or actor != job["requesting_dept"]):
            raise ValueError("Only the requesting Production department can close this Job Card")
        today = NOW_FN().date().isoformat()
        conn.execute(
            "UPDATE jobs SET status='C', start_date=COALESCE(start_date,doc_date),"
            " end_date=?, completed_at=?, close_note=?, accepted_date=NULL, accepted_by=NULL,"
            " updated_at=datetime('now') WHERE doc_no=?",
            (today, NOW_FN().isoformat(timespec="seconds"), note, doc_no),
        )
        log_event(conn, doc_no, "JC_CLOSED_BY_PRODUCTION", actor, note,
                  field="Outcome note", old_value=None, new_value=note)


def close_job_planning(doc_no, reason=None, note=None, actor=None):
    """Legacy compatibility guard: Maintenance cannot close a Job Card for Planning."""
    raise ValueError(
        "Job Cards are closed manually by the requesting Production department with an outcome note"
    )


def jc_auto_close(now=None):
    """Deprecated compatibility no-op: Job Cards are never closed automatically."""
    return 0


def link_wr_to_jc(wr_no, jc_no, actor=None):
    """Legacy compatibility guard: Work Requests are independent of Job Cards."""
    raise ValueError(
        "Work Requests must be issued independently; new Job Card source links are not supported"
    )
