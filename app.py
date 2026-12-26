# -*- coding: utf-8 -*-
"""
LERCO CMMS - Maintenance Work Management System (Maintenance Planning)
Run: streamlit run app.py --server.address 0.0.0.0 --server.port 8501
"""
from datetime import date

import pandas as pd
import streamlit as st

import database as db
from ui.database_runtime import initialize_database, cached_db_read
from ui.app_bootstrap import bootstrap_app
from ui.theme import apply_global_theme
from ui.app_config import build_app_config
import report
import monthly
import tir_form
from ui.charts import render_bar_chart, render_completion_bar
from ui.pages.planning_home_page_renderer import create_planning_home_page_renderer
from ui.kpi import render_kpi_cards
from ui.header import render_lerco_brand
from ui.pages.navigation_helpers import build_navigation_badges
from ui.pages.department_workspace_renderer import render_department_workspace
from ui.filters import apply_table_controls
from services.planning import build_planning_view_model
from ui.pages.production_dashboard import render_production_dashboard
from ui.pages.production_home import render_production_home
from ui.pages.planning_dashboard import render_planning_dashboard
from ui.planning import render_planning_home
from ui.pages.department_dashboard import render_department_dashboard
from ui.pages.inspection_home import render_inspection_home
from ui.pages.inspection_dashboard import render_inspection_dashboard
from ui.pages.inspection_daily import render_inspection_daily
from ui.pages.maintenance_home import render_maintenance_home
from ui.pages.daily_work_hours import render_daily_work_hours
from ui.pages.workday_type_controls import render_daily_workday_type_control
from ui.pages.workday_type_gate import render_daily_workday_gate
from ui.pages.maintenance_daily_report import render_maintenance_daily_report
from ui.pages.planning_settings import render_planning_settings
from ui.pages.monthly_report import render_monthly_report
from ui.pages.maintenance_plan import render_maintenance_plan
from ui.pages.planning_daily_report import render_planning_daily_report
from ui.pages.work_order_tracking import render_work_order_tracking
from ui.pages.other_work_request import render_other_work_request
from ui.pages.technical_inspection import render_technical_inspection
from ui.pages.work_groups import render_work_groups
from ui.pages.work_request_review import render_work_request_review
from ui.pages.service_requests import render_service_requests
from ui.pages.my_requests import render_my_requests
from ui.pages.my_requests_helpers import create_my_request_helpers
from ui.pages.job_details import create_job_detail_helpers
from ui.pages.master_data import render_master_data
from ui.pages.admin_helpers import create_admin_helpers
from ui.pages.admin_page_renderers import create_admin_page_renderers
from ui.pages.specialized_page_renderers import create_specialized_page_renderers
from ui.pages.document_dialogs import create_document_dialogs
from ui.pages.maintenance_page_renderers import create_maintenance_page_renderers
from ui.pages.shared_page_helpers import create_shared_page_helpers
from ui.authentication import resolve_department_user
from ui.session_cookies import create_session_cookie_manager
from ui.tab_identity import get_browser_tab_id

bootstrap_app(
    st=st,
    db=db,
    initialize_database=initialize_database,
    apply_global_theme=apply_global_theme,
)


def cdb(fn_name, *args):
    """Cached read of a heavy db function, invalidated by database writes and date changes."""
    return cached_db_read(fn_name, *args)


APP_CONFIG = build_app_config(db)
ROLES = APP_CONFIG["ROLES"]
PROD = APP_CONFIG["PROD"]
MAINT = APP_CONFIG["MAINT"]
NEED_LABELS = APP_CONFIG["NEED_LABELS"]
RECORD_BROWSER_PANEL_HEIGHT = APP_CONFIG["RECORD_BROWSER_PANEL_HEIGHT"]
RECORD_BROWSER_TABLE_HEIGHT = APP_CONFIG["RECORD_BROWSER_TABLE_HEIGHT"]
JOB_COLS = APP_CONFIG["JOB_COLS"]
MP_LABELS = APP_CONFIG["MP_LABELS"]
KIND_LABELS = APP_CONFIG["KIND_LABELS"]


# ----------------------------------------------------------------------------
# مصادقة المستخدم: كل حساب مرتبط بقسم واحد ولا يمكن اختيار قسم آخر
# ----------------------------------------------------------------------------
# Restore browser-persisted authentication before resolving the current user.
_BROWSER_TAB_ID = get_browser_tab_id(st)
if not _BROWSER_TAB_ID:
    st.stop()

_SESSION_COOKIES = create_session_cookie_manager(st, _BROWSER_TAB_ID)
if not _SESSION_COOKIES.ready():
    st.stop()

ADMIN_HELPERS = create_admin_helpers(st=st, pd=pd, db=db, ROLES=ROLES, MAINT=MAINT)
_render_department_user_admin = ADMIN_HELPERS["render_department_user_admin"]
_render_master_data_admin = ADMIN_HELPERS["render_master_data_admin"]
_render_admin_operations = ADMIN_HELPERS["render_admin_operations"]
_admin_session = ADMIN_HELPERS["admin_session"]


_dept_user = resolve_department_user(
    st=st,
    db=db,
    cookies=_SESSION_COOKIES,
    render_lerco_brand=render_lerco_brand,
    admin_session=_admin_session,
    render_department_user_admin=_render_department_user_admin,
    render_master_data_admin=_render_master_data_admin,
    render_admin_operations=_render_admin_operations,
)
_dept_token = st.session_state.get("department_token")


ROLE = _dept_user["dept"]
db.set_event_actor_identity(
    _dept_user.get("display_name"), ROLE, username=_dept_user.get("username")
)
st.session_state["_role"] = ROLE
_department_title = "Maintenance Planning" if ROLE == "PLN" else db.dept_en(ROLE)
_signout_clicked = render_lerco_brand(
    st, _department_title, _dept_user["display_name"],
    date.today().strftime("%d %b %Y") if ROLE == "PLN" else None
)

if _signout_clicked:
    db.department_user_logout(_dept_token)
    if _SESSION_COOKIES.get("department_session"):
        del _SESSION_COOKIES["department_session"]
        _SESSION_COOKIES.save()
    st.session_state.pop("department_token", None)
    st.session_state.pop("_role", None)
    st.rerun()

# Mandatory shared-day gate: no department can continue without selecting today's
# type or explicitly acknowledging the type selected by another department.
render_daily_workday_gate(
    st=st, db=db, role=ROLE, actor_name=_dept_user["display_name"],
    work_date=date.today(),
)

def render_home_daily_workday_settings():
    """Render the shared workday classification control on department Home pages only."""
    render_daily_workday_type_control(
        st=st, db=db, role=ROLE, actor_name=_dept_user["display_name"],
        work_date=date.today(), key_prefix="shared_day_type",
    )


SHARED_PAGE_HELPERS = create_shared_page_helpers(
    st=st,
    pd=pd,
    db=db,
    dept_user=_dept_user,
    role=ROLE,
)

COMMON_HELPERS = SHARED_PAGE_HELPERS["common"]
fmt_status = COMMON_HELPERS["fmt_status"]
fmt_cat = COMMON_HELPERS["fmt_cat"]
fmt_prio = COMMON_HELPERS["fmt_prio"]
ltr = COMMON_HELPERS["ltr"]
priority_badge = COMMON_HELPERS["priority_badge"]
ex_label = COMMON_HELPERS["ex_label"]
_h = COMMON_HELPERS["table_height"]
with_equip = COMMON_HELPERS["with_equip"]
rerun_current_page = COMMON_HELPERS["rerun_current_page"]
done = COMMON_HELPERS["done"]
phone_is_valid = COMMON_HELPERS["phone_is_valid"]

RUNTIME_HELPERS = SHARED_PAGE_HELPERS["runtime"]
_show_blank = RUNTIME_HELPERS["show_blank"]
seg = RUNTIME_HELPERS["seg"]
_num = RUNTIME_HELPERS["number_value"]
job_rows = RUNTIME_HELPERS["job_rows"]

TABLE_HELPERS = SHARED_PAGE_HELPERS["table"]
style_priority_df = TABLE_HELPERS["style_priority_df"]
add_priority_column = TABLE_HELPERS["add_priority_column"]
filter_bar = TABLE_HELPERS["filter_bar"]
show_df = TABLE_HELPERS["show_df"]
table_pick = TABLE_HELPERS["table_pick"]
record_browser = TABLE_HELPERS["record_browser"]
hint = TABLE_HELPERS["hint"]

EQUIPMENT_HELPERS = SHARED_PAGE_HELPERS["equipment"]
_master_select = EQUIPMENT_HELPERS["master_select"]
equip_inputs = EQUIPMENT_HELPERS["equipment_inputs"]
_register_equipment_master_values = EQUIPMENT_HELPERS["register_equipment_master_values"]

ACTIVITY_TIMELINE_HELPERS = SHARED_PAGE_HELPERS["activity_timeline"]
EVENT_AR = ACTIVITY_TIMELINE_HELPERS["event_labels"]
EVENT_CATEGORY = ACTIVITY_TIMELINE_HELPERS["event_categories"]
stepper = ACTIVITY_TIMELINE_HELPERS["stepper"]
show_timeline = ACTIVITY_TIMELINE_HELPERS["show_timeline"]
show_timeline_section = ACTIVITY_TIMELINE_HELPERS["show_timeline_section"]


@st.cache_data(show_spinner=False, max_entries=8)
def _cached_planning_home_view_model(data_version, day):
    """Cache the expensive Planning home data until the database or day changes."""
    return build_planning_view_model(
        cdb=cdb, db=db, job_rows=job_rows,
        fmt_prio=fmt_prio, fmt_status=fmt_status
    )

# ============================================================================
# النوافذ المنبثقة (كل إصدار جديد في أي قسم)
# ============================================================================
DOCUMENT_DIALOGS = create_document_dialogs(
    st=st, pd=pd, db=db, date=date, ROLE=ROLE, PROD=PROD, MAINT=MAINT,
    seg=seg, fmt_prio=fmt_prio, fmt_cat=fmt_cat, equip_inputs=equip_inputs,
    _master_select=_master_select,
    register_equipment_master_values=_register_equipment_master_values,
    phone_is_valid=phone_is_valid, done=done, tir_form=tir_form,
    dept_user=_dept_user,
)
dlg_wr = DOCUMENT_DIALOGS["wr"]
dlg_jc = DOCUMENT_DIALOGS["jc"]
dlg_wo = DOCUMENT_DIALOGS["wo"]
dlg_sr = DOCUMENT_DIALOGS["sr"]
dlg_reject = DOCUMENT_DIALOGS["reject"]
dlg_classify = DOCUMENT_DIALOGS["classify"]
dlg_tir = DOCUMENT_DIALOGS["tir"]
dlg_tir_study = DOCUMENT_DIALOGS["tir_study"]
dlg_tir_submit = DOCUMENT_DIALOGS["tir_submit"]
dlg_equipment = DOCUMENT_DIALOGS["equipment"]
dlg_labor = DOCUMENT_DIALOGS["labor"]
dlg_spare = DOCUMENT_DIALOGS["spare"]

ADMIN_PAGE_RENDERERS = create_admin_page_renderers(
    st=st, db=db, dept_user=_dept_user,
    admin_session=_admin_session,
    rerun_current_page=rerun_current_page,
    render_department_user_admin=_render_department_user_admin,
    render_master_data_admin=_render_master_data_admin,
    render_admin_operations=_render_admin_operations,
    render_master_data=render_master_data,
    role=ROLE, dlg_equipment=dlg_equipment,
    record_browser=record_browser, show_df=show_df,
    table_height=_h, done=done,
)
page_admin_control = ADMIN_PAGE_RENDERERS["page_admin_control"]
page_master = ADMIN_PAGE_RENDERERS["page_master"]

# ----------------------------------------------------------------------------
# Dashboard page adapters
# ----------------------------------------------------------------------------
from ui.pages.dashboard_page_renderers import create_dashboard_page_renderers

DASHBOARD_PAGE_RENDERERS = create_dashboard_page_renderers(
    st=st, pd=pd, db=db, date=date, role=ROLE, cdb=cdb,
    production_departments=PROD,
    render_planning_dashboard=render_planning_dashboard,
    render_department_dashboard=render_department_dashboard,
    render_production_dashboard=render_production_dashboard,
    render_inspection_dashboard=render_inspection_dashboard,
    render_inspection_daily=render_inspection_daily,
    render_kpi_cards=render_kpi_cards, render_bar_chart=render_bar_chart,
    render_completion_bar=render_completion_bar, fmt_status=fmt_status,
    show_df=show_df, table_height=_h, style_priority_df=style_priority_df,
)
page_dashboard = DASHBOARD_PAGE_RENDERERS["page_dashboard"]
page_department_dashboard = DASHBOARD_PAGE_RENDERERS["page_department_dashboard"]
page_inspection_dashboard = DASHBOARD_PAGE_RENDERERS["page_inspection_dashboard"]
page_inspection_daily = DASHBOARD_PAGE_RENDERERS["page_inspection_daily"]
page_production_dashboard = DASHBOARD_PAGE_RENDERERS["page_production_dashboard"]
_render_annual_plan_dashboard = DASHBOARD_PAGE_RENDERERS["render_annual_plan_dashboard"]
_annual_plan_dashboard_rows = DASHBOARD_PAGE_RENDERERS["annual_plan_dashboard_rows"]

MY_REQUEST_HELPERS = create_my_request_helpers(
    st=st, db=db, fmt_status=fmt_status, fmt_cat=fmt_cat,
    NEED_LABELS=NEED_LABELS, dlg_wr=dlg_wr,
)
MY_REQUEST_DETAIL_LABELS = MY_REQUEST_HELPERS["detail_labels"]
_my_request_detail_value = MY_REQUEST_HELPERS["detail_value"]
_render_my_request_record = MY_REQUEST_HELPERS["render_record"]
_render_my_request_summary = MY_REQUEST_HELPERS["render_summary"]
_sent_reports = MY_REQUEST_HELPERS["sent_reports"]

_job_readonly, _job_editable = create_job_detail_helpers(
    st=st, db=db, tir_form=tir_form, ROLE=ROLE, MAINT=MAINT, done=done,
    fmt_status=fmt_status, fmt_cat=fmt_cat, priority_badge=priority_badge,
    MY_REQUEST_DETAIL_LABELS=MY_REQUEST_DETAIL_LABELS,
    _my_request_detail_value=_my_request_detail_value,
    show_df=show_df, show_timeline=show_timeline, ex_label=ex_label,
    NEED_LABELS=NEED_LABELS, _h=_h, seg=seg,
    rerun_current_page=rerun_current_page, dlg_labor=dlg_labor,
    dlg_spare=dlg_spare, dlg_wr=dlg_wr,
)


page_planning_home = create_planning_home_page_renderer(
    st=st, pd=pd, db=db, date=date,
    cached_view_model=_cached_planning_home_view_model,
    render_planning_home=render_planning_home,
    render_home_daily_workday_settings=render_home_daily_workday_settings,
)
# الصيانة (M / E / I): Work Orders + Today's Hours
# ----------------------------------------------------------------------------

MAINTENANCE_PAGE_RENDERERS = create_maintenance_page_renderers(
    st=st, db=db, pd=pd, date=date, role=ROLE, dept_user=_dept_user,
    maint_depts=MAINT, manpower_labels=MP_LABELS,
    render_maintenance_home=render_maintenance_home,
    render_home_daily_workday_settings=render_home_daily_workday_settings,
    render_daily_work_hours=render_daily_work_hours,
    render_maintenance_daily_report=render_maintenance_daily_report,
    render_service_requests=render_service_requests,
    render_planning_settings=render_planning_settings,
    render_kpi_cards=render_kpi_cards, job_rows=job_rows,
    apply_table_controls=apply_table_controls, record_browser=record_browser,
    show_df=show_df, table_height=_h, job_readonly=_job_readonly, select_department=seg,
    number_value=_num, status_label=fmt_status, rerun_page=rerun_current_page,
    actor_name=_dept_user["display_name"], fmt_prio=fmt_prio, fmt_status=fmt_status,
    planning_home_view_model=lambda: _cached_planning_home_view_model(
        db.data_version(), date.today().isoformat()
    ),
    with_equip=with_equip, priority_badge=priority_badge, ltr=ltr, seg=seg,
    show_timeline=show_timeline,
    report_builder=report.build_daily_xlsx, done=done,
)
page_maint_home = MAINTENANCE_PAGE_RENDERERS["page_maint_home"]
page_hours = MAINTENANCE_PAGE_RENDERERS["page_hours"]
page_sr = MAINTENANCE_PAGE_RENDERERS["page_sr"]
page_daily = MAINTENANCE_PAGE_RENDERERS["page_daily"]
page_planning_settings = MAINTENANCE_PAGE_RENDERERS["page_planning_settings"]

from ui.pages.request_page_renderers import create_request_page_renderers

REQUEST_PAGE_RENDERERS = create_request_page_renderers(
    st=st, db=db, role=ROLE, maintenance_departments=MAINT, need_labels=NEED_LABELS,
    render_my_requests=render_my_requests, render_work_request_review=render_work_request_review,
    render_other_work_request=render_other_work_request,
    work_request_dialog=dlg_wr, job_card_dialog=dlg_jc,
    service_request_dialog=dlg_sr, work_order_dialog=dlg_wo,
    inspection_dialog=dlg_tir, reject_dialog=dlg_reject,
    with_equipment=with_equip, executor_label=ex_label, priority_label=fmt_prio,
    status_label=fmt_status, apply_table_controls=apply_table_controls, pd=pd,
    show_blank=_show_blank, priority_frame=style_priority_df,
    record_table_height=RECORD_BROWSER_TABLE_HEIGHT,
    record_panel_height=RECORD_BROWSER_PANEL_HEIGHT, rerun_page=rerun_current_page,
    render_request_record=_render_my_request_record, sent_reports=_sent_reports,
    record_browser=record_browser, show_df=show_df, table_height=_h, stepper=stepper,
    priority_badge=priority_badge, show_timeline=show_timeline,
)
page_my_requests = REQUEST_PAGE_RENDERERS["page_my_requests"]
page_other_wr = REQUEST_PAGE_RENDERERS["page_other_wr"]
page_wr_review = REQUEST_PAGE_RENDERERS["page_wr_review"]

# ----------------------------------------------------------------------------
# Master Data page adapters
# ----------------------------------------------------------------------------
# ----------------------------------------------------------------------------
# Work Groups: Link الطلبات والأوامر وحساب Overall Progress
# ----------------------------------------------------------------------------
from ui.pages.work_management_page_renderers import create_work_management_page_renderers

WORK_MANAGEMENT_PAGE_RENDERERS = create_work_management_page_renderers(
    st=st, db=db, cdb=cdb, date=date, pd=pd, role=ROLE,
    production_departments=PROD, seg=seg, equip_inputs=equip_inputs,
    register_equipment_master_values=_register_equipment_master_values,
    table_pick=table_pick, done=done,
    render_work_groups=render_work_groups,
    render_planning_daily_report=render_planning_daily_report,
    fmt_status=fmt_status, record_browser=record_browser, table_height=_h,
    show_df=show_df, show_timeline=show_timeline,
    excel_builder=report.build_planning_daily_xlsx,
    render_kpi_cards=render_kpi_cards,
)
page_groups = WORK_MANAGEMENT_PAGE_RENDERERS["page_groups"]
page_planning_daily = WORK_MANAGEMENT_PAGE_RENDERERS["page_planning_daily"]


# ----------------------------------------------------------------------------
# Technical Inspection and Annual Plan page adapters
# ----------------------------------------------------------------------------
SPECIALIZED_PAGE_RENDERERS = create_specialized_page_renderers(
    st=st, pd=pd, db=db, report=report, date=date, role=ROLE,
    production_departments=PROD, maintenance_departments=MAINT,
    render_technical_inspection=render_technical_inspection,
    render_maintenance_plan=render_maintenance_plan,
    tir_form=tir_form, priority_badge=priority_badge, fmt_prio=fmt_prio,
    rerun_current_page=rerun_current_page, show_df=show_df,
    table_height=_h, dlg_tir_study=dlg_tir_study, dlg_wo=dlg_wo,
    dlg_sr=dlg_sr, dlg_tir_submit=dlg_tir_submit, done=done,
    show_timeline=show_timeline, cdb=cdb, render_kpi_cards=render_kpi_cards,
    ltr=ltr, seg=seg, add_priority_column=add_priority_column,
    filter_bar=filter_bar, show_blank=_show_blank, record_browser=record_browser,
)
page_tir = SPECIALIZED_PAGE_RENDERERS["page_tir"]
page_pm_plan = SPECIALIZED_PAGE_RENDERERS["page_pm_plan"]


# ----------------------------------------------------------------------------
# Production, Inspection, and Work Order page adapters
# ----------------------------------------------------------------------------
from ui.pages.operational_page_renderers import create_operational_page_renderers

OPERATIONAL_PAGE_RENDERERS = create_operational_page_renderers(
    st=st, db=db, date=date, role=ROLE, maintenance_departments=MAINT,
    render_production_home=render_production_home,
    render_inspection_home=render_inspection_home,
    render_work_order_tracking=render_work_order_tracking,
    render_kpi_cards=render_kpi_cards,
    render_my_requests=lambda read_only=False: page_my_requests(read_only=read_only),
    render_inspection_page=lambda read_only=False: page_tir(read_only=read_only),
    fmt_status=fmt_status, fmt_category=fmt_cat, with_equipment=with_equip,
    apply_table_controls=apply_table_controls, record_browser=record_browser,
    show_df=show_df, table_height=_h, job_readonly=_job_readonly, job_editable=_job_editable,
)
page_production_home = OPERATIONAL_PAGE_RENDERERS["page_production_home"]
page_inspection_home = OPERATIONAL_PAGE_RENDERERS["page_inspection_home"]
page_tracking = OPERATIONAL_PAGE_RENDERERS["page_tracking"]


# ----------------------------------------------------------------------------
# القوائم حسب الدور (تنقل علوي مباشر)
# ----------------------------------------------------------------------------
from ui.pages.monthly_page_renderer import create_monthly_page_renderer

page_monthly = create_monthly_page_renderer(
    st=st, pd=pd, date=date, role=ROLE,
    planning_departments=MAINT, production_departments=PROD,
    db=db, monthly=monthly, report=report,
    render_monthly_report=render_monthly_report,
    render_kpi_cards=render_kpi_cards, show_df=show_df,
    table_height=_h, show_blank=_show_blank, actor_name=_dept_user["display_name"],
)


@st.cache_data(show_spinner=False, max_entries=32)
def _badges(role, data_version, day):
    """Cache navigation counts until a database change or a new day."""
    return build_navigation_badges(db=db, role=role, production_departments=PROD)


PAGES = {
    "production_home": page_production_home,
    "my_requests": page_my_requests,
    "production_dashboard": page_production_dashboard,
    "maintenance_plan": page_pm_plan,
    "monthly_report": page_monthly,
    "planning_home": page_planning_home,
    "other_work_request": page_other_wr,
    "work_request_review": page_wr_review,
    "service_requests": page_sr,
    "work_order_tracking": page_tracking,
    "work_groups": page_groups,
    "technical_inspection": page_tir,
    "planning_daily_report": page_planning_daily,
    "planning_settings": page_planning_settings,
    "planning_dashboard": page_dashboard,
    "inspection_home": page_inspection_home,
    "inspection_dashboard": page_inspection_dashboard,
    "inspection_daily_report": page_inspection_daily,
    "maintenance_home": page_maint_home,
    "daily_work_hours": page_hours,
    "department_dashboard": page_department_dashboard,
    "maintenance_daily_report": page_daily,
}

# Administrator functions are available only from the dedicated administrator sign-in screen.
# Never expose the administrator page in a department user's navigation menu.

_badge_version = db.data_version()
_APP_DAY = date.today().isoformat()
_badge = _badges(ROLE, _badge_version, _APP_DAY)
# Deadline-based badge helpers may write to the database; read the final version
# after calculating them so page caches use the latest committed state.
_APP_DATA_VERSION = db.data_version()

render_department_workspace(
    st=st,
    role=ROLE,
    production_departments=PROD,
    pages=PAGES,
    badges=_badge,
)
