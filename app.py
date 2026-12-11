# -*- coding: utf-8 -*-
"""
LERCO CMMS - Maintenance Work Management System (Maintenance Planning)
Run: streamlit run app.py --server.address 0.0.0.0 --server.port 8501
"""
from datetime import date

import altair as alt
import pandas as pd
import streamlit as st

import database as db
import report
import monthly
import tir_form
from ui.charts import render_bar_chart, render_completion_bar, render_line_chart
from ui.planning import render_planning_home
from ui.kpi import render_kpi_cards
from ui.header import render_lerco_brand
from ui.navigation import render_navigation
from ui.theme import apply_global_theme
from ui.filters import apply_table_controls
from services.planning import build_planning_view_model

st.set_page_config(page_title="LERCO CMMS", page_icon="🛠️", layout="wide",
                   initial_sidebar_state="collapsed")

apply_global_theme(st)


@st.cache_resource
def _init():
    db.init_db()
    return True


_init()
db.jc_auto_close()      # safety net: closes Job Cards left open at the end of their day
db.auto_close_unaccepted_jobs()  # apply the requester acceptance deadline


@st.cache_data(show_spinner=False, max_entries=64)
def _cached(fn_name, args, ver, day):
    return getattr(db, fn_name)(*args)


def cdb(fn_name, *args):
    """Cached read of a heavy db function. The cache key includes db.data_version(), which changes on
    ANY write (from any user), so results are never stale; unchanged data is served from memory."""
    return _cached(fn_name, args, db.data_version(), date.today().isoformat())


ROLES = ["REF", "OM", "PLN", "M", "E", "I", "INSP"]
PROD = db.dept_codes("PRODUCTION")
MAINT = db.dept_codes("MAINTENANCE")


def ltr(x):
    """Return a value without RTL isolation; the interface is left-to-right."""
    return str(x)


def _show_blank(df):
    """Replace empty values (None) with an em dash in displayed tables."""
    for c in df.columns:
        if not pd.api.types.is_numeric_dtype(df[c]):
            df[c] = df[c].astype(object).where(df[c].notna(), "—").replace("", "—")
    return df


def seg(label, options, key, fmt=str, default=None):
    """Direct selection using buttons instead of a dropdown."""
    d = default if default in options else options[0]
    v = st.segmented_control(label, options, format_func=fmt, default=d, key=key)
    return v or d


# ----------------------------------------------------------------------------
# مصادقة المستخدم: كل حساب مرتبط بقسم واحد ولا يمكن اختيار قسم آخر
# ----------------------------------------------------------------------------
def _render_department_user_admin(admin_token):
    st.subheader("Department User Accounts")
    with st.form("create_department_user_form"):
        c1, c2 = st.columns(2)
        username = c1.text_input("Username", key="new_dept_username")
        display_name = c2.text_input("Employee / User Name", key="new_dept_display")
        c3, c4, c5 = st.columns([2, 2, 3])
        password = c3.text_input("Initial Password (10+ characters)", type="password",
                                 key="new_dept_password")
        dept = c4.selectbox("Assigned Department", ROLES, format_func=db.dept_en,
                            key="new_dept_code")
        create = c5.form_submit_button("Create Account", type="primary")
    if create:
        try:
            db.create_department_user(admin_token, username, password, dept, display_name)
            st.success(f"Account created for {db.dept_en(dept)}.")
            st.rerun()
        except (ValueError, PermissionError) as exc:
            st.error(str(exc))

    users = db.list_department_users(admin_token)
    if users:
        st.markdown("**Existing Accounts**")
        st.dataframe(pd.DataFrame(users).rename(columns={
            "username": "Username", "display_name": "User", "dept": "Department",
            "active": "Active", "created_at": "Created", "updated_at": "Updated"
        }), hide_index=True, width="stretch")
        names = [u["username"] for u in users]
        selected = st.selectbox("Select Account", names, key="admin_selected_dept_user")
        current = next(u for u in users if u["username"] == selected)
        with st.form("department_user_status_form"):
            active = st.checkbox("Account enabled", value=bool(current["active"]))
            save_status = st.form_submit_button("Save Account Status")
        if save_status:
            try:
                db.set_department_user_active(admin_token, selected, active)
                st.success("Account status updated.")
                st.rerun()
            except (ValueError, PermissionError) as exc:
                st.error(str(exc))
        with st.form("department_user_password_form"):
            new_password = st.text_input("New Password (10+ characters)", type="password")
            reset = st.form_submit_button("Reset Password")
        if reset:
            try:
                db.reset_department_user_password(admin_token, selected, new_password)
                st.success("Password reset; existing sessions for this account were revoked.")
                st.rerun()
            except (ValueError, PermissionError) as exc:
                st.error(str(exc))
    else:
        st.info("No department accounts have been created yet.")



def _render_master_data_admin(admin_token):
    st.subheader("Shared Master Data Review")
    st.caption("All departments use the same reference lists. Departments add entries during their workflow; administrators can correct or deactivate records.")
    labels = {"LOCATION": "Locations / Zones", "EQUIPMENT_NAME": "Equipment Names",
              "TAG": "Tag Numbers", "EXECUTOR": "Companies / Contractors"}
    category = st.selectbox("Data Category", list(labels), format_func=labels.get,
                            key="admin_master_category")
    rows = db.list_master_data(category, include_inactive=True)
    if not rows:
        st.info("No records in this category yet.")
        return
    selected_id = st.selectbox("Select Record", [r["id"] for r in rows],
                               format_func=lambda rid: next(
                                   f"{r['value']} — {'Active' if r['active'] else 'Inactive'}"
                                   for r in rows if r["id"] == rid),
                               key=f"admin_master_record_{category}")
    current = next(r for r in rows if r["id"] == selected_id)
    with st.form(f"admin_master_edit_{selected_id}"):
        corrected = st.text_input("Corrected Value", value=current["value"])
        active = st.checkbox("Active", value=bool(current["active"]))
        save = st.form_submit_button("Save Master Data Changes", type="primary")
    st.caption(f"Created by: {current.get('created_by') or '—'} · Department: "
               f"{current.get('created_dept') or '—'} · Date: {current.get('created_at') or '—'}")
    if save:
        try:
            db.admin_update_master_data(admin_token, selected_id, corrected)
            db.admin_set_master_data_active(admin_token, selected_id, active)
            st.success("Master data record updated.")
            st.rerun()
        except (ValueError, PermissionError) as exc:
            st.error(str(exc))


def _render_admin_operations(admin_token):
    """Render administrator-only establishment controls and the audit log."""
    st.subheader("Approved Technician Headcount")
    st.caption("Set the approved technician establishment for each maintenance department. Daily department users cannot change this value.")
    dept = st.selectbox("Maintenance Department", MAINT, format_func=db.dept_en,
                        key="admin_approved_dept")
    current = db.get_department_approved(dept)
    with st.form("admin_approved_form"):
        approved = st.number_input("Approved Technicians", min_value=0, step=1, value=current)
        save = st.form_submit_button("Save Approved Headcount", type="primary")
    if save:
        try:
            db.set_department_approved(dept, approved, admin_token)
            st.success(f"Approved headcount for {db.dept_en(dept)} saved.")
            st.rerun()
        except (ValueError, PermissionError) as exc:
            st.error(str(exc))

    st.subheader("Administrative Audit Log")
    audit = db.admin_audit_log()
    if audit:
        st.dataframe(pd.DataFrame(audit).rename(columns={
            "created_at": "Date / Time", "username": "Administrator",
            "action": "Action", "dept": "Department",
            "old_value": "Previous Value", "new_value": "New Value"
        }), hide_index=True, width="stretch", height=min(300, 42 + 35 * len(audit)))
    else:
        st.info("No administrative actions have been recorded yet.")


def _admin_session():
    token = st.session_state.get("admin_token")
    if token and not db.admin_session_valid(token):
        st.session_state.pop("admin_token", None)
        token = None
    return token


_dept_token = st.session_state.get("department_token")
_dept_user = db.department_user_session(_dept_token) if _dept_token else None

# Repair any mixed session left by an earlier application version or browser state.
# A valid department session always takes precedence and revokes administrator access.
if _dept_user:
    stale_admin_token = st.session_state.pop("admin_token", None)
    if stale_admin_token:
        db.admin_logout(stale_admin_token)

if not _dept_user:
    st.session_state.pop("department_token", None)
    _dept_token = None
    _admin_token = _admin_session()
    render_lerco_brand(st)


    admin_count = db.query("SELECT COUNT(*) AS n FROM admin_accounts")[0]["n"]
    if not admin_count:
        with st.container(border=True):
            st.warning("First-time setup: create the system administrator account.")
            with st.form("first_admin_setup_form"):
                setup_user = st.text_input("Administrator Username")
                setup_pass = st.text_input("Administrator Password (12+ characters)", type="password")
                setup_confirm = st.text_input("Confirm Administrator Password", type="password")
                setup_submit = st.form_submit_button("Create Administrator", type="primary")
            if setup_submit:
                if setup_pass != setup_confirm:
                    st.error("Passwords do not match.")
                else:
                    try:
                        db.create_admin_account(setup_user, setup_pass)
                        st.success("Administrator created. Sign in below.")
                        st.rerun()
                    except ValueError as exc:
                        st.error(str(exc))

    if _admin_token:
        with st.container(border=True):
            st.success("Administrator session is active.")
            _render_department_user_admin(_admin_token)
            _render_master_data_admin(_admin_token)
            _render_admin_operations(_admin_token)
            if st.button("Administrator Sign Out", key="admin_login_screen_signout"):
                db.admin_logout(_admin_token)
                st.session_state.pop("admin_token", None)
                st.rerun()
    else:
        st.markdown('<div class="login-top-space"></div>', unsafe_allow_html=True)
        _left, _login_col, _right = st.columns([1.15, 1.0, 1.15], gap="large")
        with _login_col:
            with st.container(border=True):
                login_type = st.segmented_control(
                    "Account Type", ["Department", "Administrator"],
                    default="Department", key="unified_login_type",
                    format_func=lambda v: "Department" if v == "Department" else "Administrator"
                )
                with st.form("unified_login_form"):
                    login_user = st.text_input("Username", key="unified_login_user")
                    login_pass = st.text_input("Password", type="password", key="unified_login_pass")
                    login_submit = st.form_submit_button("Sign In", type="primary", use_container_width=True)
            if login_submit:
                if login_type == "Administrator":
                    token = db.admin_login(login_user, login_pass)
                    if token:
                        st.session_state["admin_token"] = token
                        st.rerun()
                    else:
                        st.error("Invalid administrator username or password.")
                else:
                    token = db.department_user_login(login_user, login_pass)
                    if token:
                        old_admin_token = st.session_state.pop("admin_token", None)
                        if old_admin_token:
                            db.admin_logout(old_admin_token)
                        st.session_state["department_token"] = token
                        st.rerun()
                    else:
                        st.error("Invalid username or password, or the account is disabled.")
    st.stop()

ROLE = _dept_user["dept"]
db.set_event_actor_identity(_dept_user.get("display_name"), ROLE)
st.session_state["_role"] = ROLE
_department_title = "Maintenance Planning" if ROLE == "PLN" else db.dept_en(ROLE)
_signout_clicked = render_lerco_brand(
    st, _department_title, _dept_user["display_name"],
    date.today().strftime("%d %b %Y") if ROLE == "PLN" else None
)
if _signout_clicked:
    db.department_user_logout(_dept_token)
    st.session_state.pop("department_token", None)
    st.session_state.pop("_role", None)
    st.rerun()


def fmt_status(c): return db.STATUS.get(c, c)
def fmt_cat(c): return db.CATEGORY.get(c, c) if c else "Unclassified"
def fmt_prio(c): return db.PRIORITY.get(c, c)


@st.cache_data(show_spinner=False, max_entries=8)
def _cached_planning_home_view_model(data_version, day):
    """Cache the expensive Planning home data until the database or day changes."""
    return build_planning_view_model(
        cdb=cdb, db=db, job_rows=job_rows,
        fmt_prio=fmt_prio, fmt_status=fmt_status
    )




def style_priority_df(df):
    """Apply the approved priority row tint and strong Priority-cell palette."""
    if "Priority" not in df.columns:
        return df
    palette = {
        "Emergency": ("#FFD6D6", "#FF4C4C", "#FFFFFF"),
        "Urgent": ("#FFF7B8", "#FFFF4C", "#493800"),
        "Shutdown": ("#FFE2B5", "#FDBA55", "#56300B"),
        "Normal": ("#FFFFFF", "#FFFFFF", "#354A39"),
    }

    def _priority_row(row):
        value = str(row.get("Priority", "")).strip()
        row_color, cell_color, cell_text = palette.get(
            value, ("#FFFFFF", "#FFFFFF", "#354A39"))
        styles = [f"background-color:{row_color};color:#26352A;"] * len(row)
        if "Priority" in row.index:
            styles[list(row.index).index("Priority")] = (
                f"background-color:{cell_color};color:{cell_text};"
                "font-weight:800;text-align:center;border:1px solid #D7E2CF;")
        return styles

    return df.style.apply(_priority_row, axis=1)


def add_priority_column(rows, rename):
    """Expose stored priority on operational tables whenever the source rows contain it."""
    if not rows:
        return rows, rename
    rename = dict(rename or {})
    if "priority" in rows[0] and "priority" not in rename:
        rename["priority"] = "Priority"
    if "priority" in rename:
        rows = [dict(row, priority=fmt_prio(row.get("priority"))) for row in rows]
    return rows, rename


def priority_badge(value):
    """Return a compact label using the approved priority palette."""
    priority = str(fmt_prio(value) or "—")
    palette = {
        "Emergency": ("#FF4C4C", "#FFFFFF"),
        "Urgent": ("#FFFF4C", "#493800"),
        "Shutdown": ("#FDBA55", "#56300B"),
        "Normal": ("#FFFFFF", "#354A39"),
    }
    if priority not in palette:
        return priority
    background, foreground = palette[priority]
    return (f'<span style="display:inline-block;padding:3px 10px;border-radius:7px;'
            f'background:{background};color:{foreground};font-weight:800;'
            f'border:1px solid #D7E2CF;">{priority}</span>')
NEED_LABELS = {"": "", "WO": "Work Order (Maintenance)", "SR": "Service Request",
           "BOTH": "Work Order + Service Request"}


def ex_label(code, short=False):
    if not code:
        return "Not specified"
    return db.dept_en(code) if short else db.dept_label(code)


def _h(n, mx=330):
    """Set table height based on row count, with a maximum to avoid page scrollbars."""
    return int(min(42 + 35 * max(n, 1), mx))


def with_equip(rows):
    """Add a display column for equipment: Tag No. or name with location."""
    for r in rows:
        r["equip"] = db.equipment_label(r.get("tag_no"), r.get("equipment_name"),
                                        r.get("location"))
    return rows


_FSEQ = {}                    # عدّاد يضمن مفتاحاً ثابتاً وفريداً لشريط كل جدول
MAX_ROWS = 300                # أقصى عدد صفوف يُرسل للمتصفح (البحث يعمل على كل السجلات)
MIN_ROWS_FILTER = 8           # الجداول الفرعية الأصغر من هذا لا تحتاج شريط بحث
DATE_KEYS = ("doc_date", "work_date", "from_date")


def _fkey(rename):
    import hashlib
    sig = "|".join(map(str, (rename or {}).values())) or "x"
    h = hashlib.md5(sig.encode("utf-8")).hexdigest()[:8]
    _FSEQ[h] = _FSEQ.get(h, 0) + 1
    return f"flt_{h}_{_FSEQ[h]}"


def _cap(rows, base):
    """Send at most MAX_ROWS rows to the browser unless the user asks for all."""
    if len(rows) <= MAX_ROWS:
        return rows
    if st.toggle(f"Show all {len(rows)} rows (slower)", key=base + "_all"):
        return rows
    st.caption(f"Showing the first {MAX_ROWS} of {len(rows)} — use search / date range to find older records.")
    return rows[:MAX_ROWS]


def filter_bar(rows, rename, always=True):
    """Filter bar above the table: text search across all columns and a date range when a date column exists.
    Return only matching rows."""
    if not rows or (not always and len(rows) < MIN_ROWS_FILTER):
        return rows
    base = _fkey(rename)
    dkey = next((c for c in (rename or {}) if c in DATE_KEYS), None)
    cols = st.columns([5, 3] if dkey else [1])
    q = cols[0].text_input("🔍 Search", key=base + "_q", placeholder="Enter part of a number, description, or equipment name...")
    rng = ()
    if dkey:
        rng = cols[1].date_input("📅 Date range (from – to)", value=(), key=base + "_d")
    terms = (q or "").lower().split()
    start = rng[0].isoformat() if len(rng) >= 1 else None
    end = rng[1].isoformat() if len(rng) == 2 else None
    keys = list(rename) if rename else list(rows[0])
    out = []
    for r in rows:
        if terms:
            text = " ".join(str(r.get(k) if r.get(k) is not None else "") for k in keys).lower()
            if not all(t in text for t in terms):
                continue
        if dkey and (start or end):
            v = str(r.get(dkey) or "")[:10]
            if not v or (start and v < start) or (end and v > end):
                continue
        out.append(r)
    if terms or start or end:
        st.caption(f"Showing {len(out)} of {len(rows)}")
        if not out:
            st.info("No results match the selected filters.")
    return _cap(out, base)


def show_df(rows, rename=None, height=None):
    if not rows:
        st.info("No data available.")
        return
    rows, rename = add_priority_column(rows, rename)
    rows = filter_bar(rows, rename, always=False)
    if not rows:
        return
    df = pd.DataFrame(rows)
    if rename:
        df = df[[c for c in rename if c in df.columns]].rename(columns=rename)
    df = _show_blank(df)
    st.dataframe(style_priority_df(df), hide_index=True, width="stretch", height=height or _h(len(df)))


def table_pick(rows, rename, key, height=None, progress=None):
    """Table where a row is selected by clicking; returns the selected row or None."""
    if not rows:
        st.info("No data available.")
        return None
    rows, rename = add_priority_column(rows, rename)
    rows = filter_bar(rows, rename)
    if not rows:
        return None
    key = f"{key}_{len(rows)}"            # يتصفّر التحديد عند تغيّر نتيجة الفلتر
    df = pd.DataFrame(rows)
    df = _show_blank(df[[c for c in rename if c in df.columns]].rename(columns=rename))
    cfg = {}
    if progress and progress in df.columns:
        cfg[progress] = st.column_config.ProgressColumn(min_value=0, max_value=100,
                                                        format="%d%%")
    ev = st.dataframe(style_priority_df(df), hide_index=True, width="stretch", height=height or _h(len(df)),
                      on_select="rerun", selection_mode="single-row", key=key,
                      column_config=cfg)
    idx = ev.selection.rows
    return rows[idx[0]] if idx and idx[0] < len(rows) else None


RECORD_BROWSER_PANEL_HEIGHT = 900
RECORD_BROWSER_TABLE_HEIGHT = 800


def record_browser(rows, rename, key, title="Records", height=None, progress=None, filter_rows=True, details_expanded=False, panel_height=None, table_height=None):
    """Render a paired list/details view with page-specific height and aligned panels."""
    if not rows:
        st.info("No data available.")
        return None, None

    # Keep the table and details frame aligned. Page-specific values can increase
    # the available space, while the table retains room for its title and caption.
    panel_height = int(panel_height or RECORD_BROWSER_PANEL_HEIGHT)
    table_height = int(table_height or RECORD_BROWSER_TABLE_HEIGHT)
    table_height = max(300, min(table_height, panel_height - 100))

    rows, rename = add_priority_column(rows, rename)
    filtered = filter_bar(rows, rename) if filter_rows else list(rows)
    if not filtered:
        return None, None

    import hashlib
    identity_key = next((k for k in ("doc_no", "group_no", "tag_no", "code", "id")
                         if k in filtered[0]), None)
    identity = [str(r.get(identity_key, "")) for r in filtered] if identity_key else [repr(r) for r in filtered]
    signature = hashlib.md5("|".join(identity).encode("utf-8")).hexdigest()[:10]
    table_key = f"rb_{key}_{signature}"
    hide_key = f"_rb_hide_{key}"
    if st.session_state.pop(hide_key, False):
        st.session_state.pop(table_key, None)

    state = st.session_state.get(table_key, {})
    try:
        indexes = list(state["selection"]["rows"])
    except (KeyError, TypeError, AttributeError):
        try:
            indexes = list(state.selection.rows)
        except (AttributeError, TypeError):
            indexes = []
    selected = filtered[indexes[0]] if indexes and indexes[0] < len(filtered) else None

    def render_table():
        df = pd.DataFrame(filtered)
        cols = [c for c in rename if c in df.columns]
        df = _show_blank(df[cols].rename(columns=rename))
        cfg = {}
        if progress and progress in df.columns:
            cfg[progress] = st.column_config.ProgressColumn(min_value=0, max_value=100,
                                                            format="%d%%")
        st.dataframe(style_priority_df(df), hide_index=True, width="stretch", height=table_height,
                     on_select="rerun", selection_mode="single-row", key=table_key,
                     column_config=cfg)

    if selected is None:
        with st.container(border=True, height=panel_height):
            st.markdown(f"### {title}")
            st.caption(f"{len(filtered)} records — Select a row to view its details and available actions.")
            render_table()
        return None, None

    left, right = st.columns([1, 1], gap="medium")
    with left:
        with st.container(border=True, height=panel_height or RECORD_BROWSER_PANEL_HEIGHT):
            st.markdown(f"### {title}")
            st.caption(f"{len(filtered)} records — Select another row to change the details.")
            render_table()
    detail_panel = right.container(border=True, height=panel_height)
    with detail_panel:
        head, close = st.columns([5, 2])
        head.markdown("### Selected Record")
        if close.button("↩ Hide Details", key=f"{key}_hide_details", use_container_width=True):
            st.session_state[hide_key] = True
            rerun_current_page()
    return selected, detail_panel


def hint(txt="Select a row to view its details and available actions."):
    st.caption("👈 " + txt)


def rerun_current_page():
    """Rerun after an action without resetting the selected department page."""
    role = st.session_state.get("role", "PLN")
    menu_key = f"menu_{role}"
    st.session_state["_return_menu_role"] = role
    st.session_state["_return_menu"] = st.session_state.get(menu_key)
    st.rerun()


def done(msg):
    """Close the dialog and display a brief notification after rerunning."""
    st.session_state["_flash"] = msg
    rerun_current_page()


def phone_is_valid(value):
    """Phone/contact field accepts digits only; an empty optional value is valid."""
    value = (value or "").strip()
    return not value or value.isdigit()


def _master_select(category, label, current, key):
    """Choose an existing shared value or type a new one without leaving the form."""
    rows = db.list_master_data(category)
    values = [r["value"] for r in rows]
    current = (current or "").strip()
    if current and current not in values:
        values.append(current)
    c1, c2 = st.columns([3, 2])
    selected = c1.selectbox(
        label, [""] + sorted(values, key=str.casefold),
        index=(sorted([""] + values, key=str.casefold).index(current)
               if current in values else 0),
        key=f"{key}_select", placeholder="Search or select…")
    typed = c2.text_input(f"Add new {label}", key=f"{key}_new",
                          placeholder="Type a new value…").strip()
    if typed and selected and typed.casefold() != selected.casefold():
        st.warning(f"New value will be used: {typed}")
    return typed or selected


def equip_inputs(base, key="equipment"):
    """Equipment identification from shared searchable catalogs with in-form entry."""
    c1, c2 = st.columns([3, 2])
    tag_values = [r["value"] for r in db.list_master_data("TAG")]
    current_tag = (base.get("tag_no") or "").strip()
    if current_tag and current_tag not in tag_values:
        tag_values.append(current_tag)
    tag_selected = c1.selectbox(
        "Equipment Tag No. (if available)",
        [""] + sorted(tag_values, key=str.casefold),
        index=(sorted([""] + tag_values, key=str.casefold).index(current_tag)
               if current_tag in tag_values else 0),
        key=f"{key}_tag", placeholder="Search or select Tag No.")
    tag_typed = c2.text_input("Add new Tag No.", key=f"{key}_tag_new",
                              placeholder="Type a new Tag No.…").strip()
    tag = tag_typed or tag_selected
    name = _master_select("EQUIPMENT_NAME", "Equipment Name",
                          base.get("name") or base.get("equipment_name"),
                          f"{key}_name")
    loc = _master_select("LOCATION", "Location / Zone", base.get("location"),
                         f"{key}_location")
    return tag or "", name or "", loc or ""


def _register_equipment_master_values(tag, name, location):
    """Publish newly entered equipment identifiers to the shared catalog."""
    actor = _dept_user["username"]
    for category, value in (("TAG", tag), ("EQUIPMENT_NAME", name), ("LOCATION", location)):
        value = (value or "").strip()
        if not value:
            continue
        existing = [r for r in db.list_master_data(category, include_inactive=True)
                    if r["value"].casefold() == value.casefold()]
        if existing:
            if not existing[0]["active"]:
                raise ValueError(f"{category} '{value}' is inactive; contact the administrator.")
            continue
        db.add_master_data(category, value, actor, ROLE)


# ----------------------------------------------------------------------------
# مكونات مشتركة: مراحل الطلب والسجل الزمني
# ----------------------------------------------------------------------------
EVENT_AR = {
    "WR_CREATED": "📨 Work Request submitted to Planning", "WR_STUDY": "🔎 Planning review started",
    "WR_REJECTED": "⛔ Request rejected", "WR_CONVERTED": "📋 Work Order issued",
    "WR_TO_SR": "🚧 Converted to Service Request",
    "WO_ISSUED": "📋 Work Order issued", "JC_ISSUED": "⚡ Job Card issued",
    "JOB_CLASSIFIED": "🏷️ Planning set the maintenance category",
    "JOB_REMARKS_UPDATED": "📝 Work Order remarks updated",
    "WO_INSPECTED": "✅ Theoretical stock check confirmed",
    "WO_STOCK_CHECK_REVOKED": "↩️ Theoretical stock check confirmation revoked",
    "JOB_STARTED": "🛠️ Work started", "JOB_PENDING": "⏸️ Work set to Pending",
    "JOB_PROGRESS": "📈 Progress updated", "JOB_COMPLETED": "🏁 Work completed",
    "JOB_REOPENED": "↩️ Work reopened", "JOB_ACCEPTED": "🤝 Requesting Department accepted the work; closed",
    "JOB_RETURNED": "↩️ Requesting Department returned the work to Maintenance",
    "JOB_AUTO_CLOSED": "⏱️ Work administratively closed — requester did not confirm acceptance",
    "SR_ISSUED": "🚧 Service Request issued",
    "SR_STATUS": "🚧 Service Request status updated",
    "SR_PENDING": "⏸️ Service Request set to Pending",
    "SR_PROGRESS": "📈 Service Request progress updated",
    "SR_REMARKS_UPDATED": "📝 Service Request remarks updated",
    "SR_COMPLETED": "🏁 Service completed — awaiting requester acceptance",
    "SR_ACCEPTED": "✅ Service accepted by requester",
    "SR_RETURNED": "↩️ Service returned to executing company / contractor",
    "WG_CREATED": "🧩 Work Group created", "WG_LINKED": "🔗 Document linked to Work Group",
    "WG_UNLINKED": "✂️ Document unlinked", "WG_STATUS": "🧩 Work Group status updated",
    "TIR_ISSUED": "🔬 Technical Inspection Request issued",
    "TIR_SUBMITTED": "📋 Inspection Department submitted the technical report",
    "TIR_STATUS": "🔬 Inspection Request status updated",
    "TIR_FORM_SAVED": "📝 Inspection form draft saved",
    "JC_CLOSED_PLN": "⛔ Job Card closed — the work needs Planning",
    "JC_AUTO_CLOSED": "⏱️ Job Card closed automatically (end of day)",
    "WR_FROM_JC": "📨 Work Request raised from a Job Card",
    "TIR_STUDIED": "🔎 Inspection studied the request and sent its requirements to Planning",
    "TIR_REQ_LINKED": "🔗 Planning issued a document for an inspection requirement",
    "TIR_SENT": "📤 Planning sent the inspection report to the requesting department",
    "WR_FROM_TIR": "📨 Work Request raised following an inspection report",
    "PLAN_IMPORTED": "🗓️ Annual Plan approved",
    "PLAN_KEPT": "📝 Plan item retained with reason",
    "WR_STATUS": "📨 Work Request status updated",
    "JOB_STATUS": "🛠️ Work Order status updated",
    "LABOR_RECORDED": "🕒 Daily labor recorded",
    "LABOR_UPDATED": "🕒 Daily labor updated",
    "LABOR_REMOVED": "↩️ Daily labor entry removed",
    "SPARE_ADDED": "🔩 Spare part recorded",
    "SR_LABOR_RECORDED": "🕒 Service labor recorded",
    "SR_LABOR_UPDATED": "🕒 Service labor updated",
    "SR_LABOR_REMOVED": "↩️ Service labor entry removed",
    "TIR_EQUIPMENT_UPDATED": "🔧 Equipment data updated from inspection",
    "SR_MATERIAL_ADDED": "📦 Service material recorded"}


def stepper(step):
    cells = []
    for n, name in enumerate(db.STEP_NAMES, 1):
        cls = "todo" if step == 0 else ("done" if n < step else ("cur" if n == step else "todo"))
        cells.append(f'<div class="stp {cls}"><b>{n}</b>{name}</div>')
    st.markdown('<div class="stepper">' + "".join(cells) + "</div>", unsafe_allow_html=True)


EVENT_CATEGORY = {
    "WR_CREATED": "Workflow", "WR_STUDY": "Workflow", "WR_REJECTED": "Workflow",
    "WR_CONVERTED": "Workflow", "WR_TO_SR": "Workflow", "WO_ISSUED": "Workflow",
    "JC_ISSUED": "Workflow", "JOB_STARTED": "Workflow", "JOB_COMPLETED": "Workflow",
    "JOB_REOPENED": "Workflow", "JOB_ACCEPTED": "Workflow", "JOB_RETURNED": "Workflow",
    "JOB_AUTO_CLOSED": "Workflow", "JOB_STATUS": "Workflow", "JOB_PENDING": "Workflow",
    "JOB_CLASSIFIED": "Workflow", "WO_INSPECTED": "Workflow",
    "WR_STATUS": "Workflow", "WO_STOCK_CHECK_REVOKED": "Workflow",
    "JOB_PROGRESS": "Updates", "JOB_REMARKS_UPDATED": "Updates",
    "SR_ISSUED": "Workflow", "SR_STATUS": "Workflow",
    "SR_PENDING": "Workflow", "SR_PROGRESS": "Updates",
    "SR_REMARKS_UPDATED": "Updates", "SR_COMPLETED": "Workflow",
    "SR_ACCEPTED": "Workflow", "SR_RETURNED": "Workflow", "WG_CREATED": "Workflow",
    "WG_LINKED": "Workflow", "WG_UNLINKED": "Workflow", "TIR_ISSUED": "Workflow",
    "TIR_SUBMITTED": "Workflow", "TIR_STUDIED": "Workflow", "TIR_SENT": "Workflow",
    "TIR_REQ_LINKED": "Workflow", "TIR_STATUS": "Workflow", "TIR_FORM_SAVED": "Updates",
    "WR_FROM_TIR": "Workflow", "WR_FROM_JC": "Workflow",
    "JC_CLOSED_PLN": "Workflow", "JC_AUTO_CLOSED": "Workflow",
    "LABOR_RECORDED": "Resources", "LABOR_UPDATED": "Resources",
    "LABOR_REMOVED": "Resources", "SPARE_ADDED": "Resources", "SR_LABOR_RECORDED": "Resources",
    "SR_LABOR_UPDATED": "Resources", "SR_LABOR_REMOVED": "Resources",
    "SR_MATERIAL_ADDED": "Resources", "TIR_EQUIPMENT_UPDATED": "Updates",
    "PLAN_IMPORTED": "Workflow", "PLAN_KEPT": "Workflow",
}


def show_timeline(doc_no, height=400):
    """Render a readable, oldest-first activity feed inside the selected record."""
    from html import escape as html_escape

    with st.container(height=height, border=True):
        evs = db.timeline(doc_no)
        if not evs:
            st.caption("No events recorded.")
            return

        cards = []
        for e in evs:
            category = EVENT_CATEGORY.get(e["event"], "Updates")
            label = EVENT_AR.get(e["event"], e["event"])
            timestamp = html_escape(str(e.get("ts") or ""))
            category_text = html_escape(str(category))
            label_text = html_escape(str(label))
            doc_text = html_escape(str(e.get("doc_no") or ""))

            body = []
            if e.get("note"):
                body.append(
                    '<div style="margin-top:7px;color:#344238;font-size:14px;'
                    'line-height:1.55;overflow-wrap:anywhere">'
                    + html_escape(str(e["note"])) + '</div>'
                )
            if e.get("field"):
                old_value = html_escape(str(e.get("old_value") or "—"))
                new_value = html_escape(str(e.get("new_value") or "—"))
                field = html_escape(str(e["field"]))
                body.append(
                    '<div style="margin-top:7px;padding:7px 9px;border-radius:5px;'
                    'background:#f1f4e8;color:#263b2d;font-size:13px">'
                    f'<strong>{field}:</strong> {old_value} → {new_value}</div>'
                )
            if e.get("actor"):
                body.append(
                    '<div style="margin-top:8px;color:#58665b;font-size:11px">'
                    'Recorded by: ' + html_escape(str(e["actor"])) + '</div>'
                )

            cards.append(
                '<div style="border:1px solid #c4cda9;border-left:3px solid #8eaa55;'
                'border-radius:7px;padding:10px 12px;margin:0 0 9px 0;'
                'background:#fbfcf5;text-align:left">'
                '<div style="display:flex;flex-wrap:wrap;align-items:center;'
                'justify-content:space-between;gap:6px;margin-bottom:6px">'
                f'<span style="font-size:11px;color:#596657;direction:ltr;'
                f'text-align:left">{timestamp}</span>'
                f'<span style="font-size:10px;font-weight:600;color:#405b36;'
                f'background:#e8eedb;border-radius:10px;padding:3px 8px">'
                f'{category_text}</span></div>'
                f'<div style="font-size:13px;font-weight:650;color:#263b2d;'
                f'line-height:1.45;overflow-wrap:anywhere">{label_text}</div>'
                f'<div style="margin-top:3px;font-size:11px;color:#687568">'
                f'Document: {doc_text}</div>'
                + "".join(body) + '</div>'
            )

        st.markdown(
            '<div style="width:100%;text-align:left;direction:ltr">'
            + "".join(cards) + '</div>',
            unsafe_allow_html=True,
        )


def show_timeline_section(doc_no, title="Activity Timeline", expanded=False, height=400):
    """Display the shared activity timeline in a collapsible section."""
    with st.expander(title, expanded=expanded):
        show_timeline(doc_no, height)


JOB_COLS = {"doc_no": "No.", "doc_type": "Type", "doc_date": "Date", "equip": "Equipment",
            "description": "Description", "category": "Maintenance", "priority": "Priority",
            "stage": "Stage", "progress": "Progress %", "age": "Age (days)"}


def job_rows(jobs):
    out = with_equip([dict(j) for j in jobs])
    for j in out:
        j["category"] = fmt_cat(j["category"] if j.get("cat_set", 1) else None)
        j["priority"] = fmt_prio(j["priority"])
    return out


# ============================================================================
# النوافذ المنبثقة (كل إصدار جديد في أي قسم)
# ============================================================================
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
def dlg_wr(parent=None, from_tir=None, from_jc=None, external=False):
    """A Work Request can be submitted by any department for equipment maintenance or assistance. Planning determines the required document(s)."""
    maint_req = ROLE in MAINT
    if parent:
        st.info(f"Request from {db.dept_en(ROLE)} Related to Job {parent['doc_no']} — "
                "Planning reviews it and issues a Work Order, Service Request, or both.")
        eq = {}
        base = {"tag_no": parent["tag_no"], "name": parent["equipment_name"],
                "location": parent["location"]}
    elif from_tir:
        st.info(f"Work Request to carry out the recommendations of Inspection Report {from_tir['doc_no']} — "
                "Planning reviews it and issues the Work Order / Service Request.")
        eq = {}
        base = {"tag_no": from_tir.get("tag_no"), "name": from_tir.get("equipment_name"),
                "location": from_tir.get("location")}
    elif from_jc:
        st.info(f"Work Request to continue the work of Job Card {from_jc['doc_no']}, which was closed because it needed "
                f"Planning ({db.JC_CLOSE_REASONS.get(from_jc.get('close_reason'), '')}).")
        eq = {}
        base = {"tag_no": from_jc.get("tag_no"), "name": from_jc.get("equipment_name"),
                "location": from_jc.get("location")}
    else:
        st.caption("For equipment maintenance or assistance. Planning issues a Work Order and/or Service Request "
                   "(crane, scaffolding, transport, contractor, etc.) as required.")
        eq = {}
        base = {}
    with st.form(f"wr_form_{eq.get('id', 0)}_{(parent or {}).get('doc_no', '')}_{'external' if external else 'standard'}"
                 f"_{(from_tir or {}).get('doc_no', '')}_{(from_jc or {}).get('doc_no', '')}", border=False):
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
        desc = st.text_area("Work or assistance description", height=80,
                            value=(f"Per Inspection Report {from_tir['doc_no']}:\n"
                                   + (from_tir.get("recommendations") or "")) if from_tir else
                            (f"Continuation of Job Card {from_jc['doc_no']} ({from_jc['description']}).\n"
                             f"Closed because: {db.JC_CLOSE_REASONS.get(from_jc.get('close_reason'), '')} — "
                             f"{from_jc.get('close_note') or ''}") if from_jc else "")
        k1, k2, k3 = st.columns(3)
        cc = k1.text_input("Benefiting Cost Center", value=(from_jc or {}).get("cost_center") or "")
        mats = k2.text_input("Materials (if known)")
        spec = k3.text_input("Special equipment (if known)")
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
                                  requesting_entity=requesting_entity, notes=notes)
                if from_jc:
                    db.link_wr_to_jc(no, from_jc["doc_no"], ROLE)
                if from_tir:
                    db.link_wr_to_tir(no, from_tir["doc_no"], ROLE)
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
def dlg_wo(wr=None):
    if not wr or not wr.get("doc_no"):
        st.error("A Work Order cannot be issued without a Work Request.")
        return
    extra = wr.get("status") in ("CONVERTED", "SERVICE")
    st.info(f"Additional Work Order for request {wr['doc_no']}" if extra
            else f"Convert request {wr['doc_no']} to a Work Order")
    pinfo = db.plan_wr_info(wr["doc_no"])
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
        _reqs = {r["tir_no"] + "|" + r["id"]: r["label"] for r in db.tir_open_reqs(wr.get("doc_no"))}
        sel_req = st.selectbox("Satisfies Inspection requirement (optional)", [""] + list(_reqs),
                               format_func=lambda k: "—" if not k else _reqs[k]) if _reqs else ""
        if st.form_submit_button("Issue Work Order", type="primary"):
            try:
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
def dlg_sr(wr=None, job_no=None):
    if not wr or not wr.get("doc_no"):
        st.error("A Service Request cannot be issued without a Work Request.")
        return
    wr = wr or {}
    if wr:
        extra = wr.get("status") in ("CONVERTED", "SERVICE")
        st.info(f"Additional Service Request for request {wr['doc_no']}" if extra
                else f"Convert request {wr['doc_no']} directly to a Service Request (without a Work Order)")
    pinfo = db.plan_wr_info(wr["doc_no"])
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
        _reqs = {r["tir_no"] + "|" + r["id"]: r["label"] for r in db.tir_open_reqs(wr.get("doc_no"))}
        sel_req = st.selectbox("Satisfies Inspection requirement (optional)", [""] + list(_reqs),
                               format_func=lambda k: "—" if not k else _reqs[k]) if _reqs else ""
        if st.form_submit_button("Issue Service Request", type="primary"):
            try:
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


@st.dialog("Reject Work Request")
def dlg_reject(wr_no):
    st.markdown(f"**{wr_no}**")
    reason = st.text_input("Rejection Reason (visible to requester)")
    if st.button("Confirm Rejection", type="primary"):
        try:
            db.wr_review(wr_no, "REJECT", ROLE, reason)
            done(f"Request rejected {wr_no}")
        except ValueError as e:
            st.error(str(e))


@st.dialog("Set Maintenance Category")
def dlg_classify(job):
    st.markdown(f"**{job['doc_no']}** — {job['description'][:80]}")
    cat = seg("Maintenance Category", list(db.CATEGORY), f"cls_{job['doc_no']}", fmt_cat, default="CM")
    if st.button("Save Classification", type="primary"):
        db.set_job_category(job["doc_no"], cat, ROLE)
        done(f"Classified {job['doc_no']}: {fmt_cat(cat)}")


@st.dialog("New Work Group", width="large")
def dlg_group():
    free = db.query("SELECT doc_no, description FROM work_requests WHERE group_no IS NULL"
                    " AND status!='REJECTED' ORDER BY doc_date DESC, doc_no DESC")
    names = {w["doc_no"]: f"{w['doc_no']} — {(w['description'] or '')[:45]}" for w in free}
    with st.form("wg_form", border=False):
        c1, c2 = st.columns(2)
        d = c1.date_input("Issue Date", value=date.today(), disabled=True)
        title = c2.text_input("Work Title")
        req = seg("Requesting Department", [""] + PROD, "wg_req",
                  lambda x: "—" if not x else db.dept_en(x))
        tag, ename, loc = equip_inputs({}, 'equip_group')
        notes = st.text_area("Notes", height=75, key="wg_notes",
                             help="Optional notes about this combined job.")
        wrs = st.multiselect("Link Work Requests (WR)", list(names), format_func=names.get,
                             help="Only the Work Request is linked; its Work Orders, Services, and Inspections appear "
                                  "under the Work Group automatically.")
        if st.form_submit_button("Create", type="primary"):
            try:
                _register_equipment_master_values(tag, ename, loc)
                no = db.create_group(d, title, req or None, tag, ename, loc, actor=ROLE,
                                     wr_nos=wrs, notes=notes)
                done(f"Created — {no}" + (f" and linked {len(wrs)} Work Request(s)" if wrs else ""))
            except ValueError as e:
                st.error(str(e))


@st.dialog("Link Work Requests to Work Group", width="large")
def dlg_link(group_no):
    st.markdown(f"Work Group: **{group_no}** — select a Work Request from the table:")
    rows = db.query("SELECT doc_no, doc_date, requesting_dept, description, notes, status, group_no"
                    " FROM work_requests ORDER BY doc_date DESC, doc_no DESC")
    for r in rows:
        r["requesting_dept"] = db.dept_en(r["requesting_dept"])
        r["status"] = db.WR_STATUS.get(r["status"], r["status"])
    sel = table_pick(rows, {"doc_no": "No.", "doc_date": "Date", "requesting_dept": "Requester",
                            "description": "Description", "notes": "Notes", "status": "Status",
                            "group_no": "Work Group"}, "lnk_tbl", height=300)
    if sel:
        if sel.get("notes"):
            st.info(f"Notes: {sel['notes']}")
        c1, c2 = st.columns(2)
        if sel["group_no"] != group_no and c1.button(f"🔗 Link {sel['doc_no']}", type="primary"):
            try:
                db.link_to_group(sel["doc_no"], group_no, ROLE)
                done(f"Linked {sel['doc_no']} to {group_no}")
            except ValueError as e:
                st.error(str(e))
        if sel["group_no"] == group_no and c2.button("✂️ Unlink"):
            db.link_to_group(sel["doc_no"], None, ROLE)
            done(f"Unlinked {sel['doc_no']}")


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
    """Inspection studies the request and tells Planning what must be prepared before the inspection."""
    st.markdown(f"**{tir['doc_no']}** — {tir['types_ar']}")
    if tir.get("requesting_note"):
        st.info(f"Planning Note: {tir['requesting_note']}")
    st.caption("Record what Planning must arrange before inspection (scaffolding, opening a tank / vessel, surface "
               "cleaning, insulation removal, isolation...). Planning issues the Service Request or Work Order on the "
               "main Work Request. Leave the table empty if no preparation is needed.")
    kinds = list(db.REQ_KINDS.values())
    code = {v: k for k, v in db.REQ_KINDS.items()}
    base = pd.DataFrame([{"id": r["id"], "kind": db.REQ_KINDS.get(r["kind"]), "detail": r["detail"],
                          "state": r["state_ar"]} for r in tir["reqs"]],
                        columns=["id", "kind", "detail", "state"])
    ed = st.data_editor(base, key=f"treq_{tir['doc_no']}", num_rows="dynamic", hide_index=True,
                        width="stretch", disabled=["id", "state"],
                        column_config={"id": st.column_config.TextColumn("Ref"),
                                       "kind": st.column_config.SelectboxColumn("Requirement", options=kinds),
                                       "detail": st.column_config.TextColumn("Location / details", width="large"),
                                       "state": st.column_config.TextColumn("Planning document")})
    rows = [{"id": (r["id"] if isinstance(r["id"], str) and r["id"] else None), "kind": code.get(r["kind"], ""),
             "detail": r["detail"] if isinstance(r["detail"], str) else ""}
            for r in ed.to_dict("records") if isinstance(r["kind"], str) and r["kind"]]
    label = "📤 Send Requirements to Planning" if rows else "Confirm: no preparation required"
    if st.button(label, type="primary", key=f"treq_send_{tir['doc_no']}"):
        try:
            db.tir_study(tir["doc_no"], rows, ROLE)
            done(f"Requirements sent to Planning for {tir['doc_no']}" if rows
                 else f"Study recorded for {tir['doc_no']} — no preparation required")
        except ValueError as e:
            st.error(str(e))


@st.dialog("Technical Inspection Report", width="large")
def dlg_tir_submit(tir):
    """INSP records the summary of its (paper) report: save a draft or submit and close."""
    st.markdown(f"**{tir['doc_no']}** — {tir.get('types_ar') or '—'}")
    if tir.get("requesting_note"):
        st.info(f"Planning Note: {tir['requesting_note']}")
    form = tir_form.edit_form(tir, tir_form.load(tir))
    errs, warns = tir_form.validate(form)
    for e in errs:
        st.error(e)
    for w in warns:
        st.warning(w)
    c1, c2 = st.columns(2)
    if c1.button("💾 Save Draft", key=f"tf_draft_{tir['doc_no']}", use_container_width=True):
        try:
            db.save_tir_form(tir["doc_no"], form, ROLE)
            done(f"Draft saved {tir['doc_no']}")
        except ValueError as e:
            st.error(str(e))
    if c2.button("Submit Report to Planning", type="primary", disabled=bool(errs),
                 key=f"tf_submit_{tir['doc_no']}", use_container_width=True):
        s_ = tir_form.summarize(form)
        try:
            db.submit_tir(tir["doc_no"], s_["findings"], s_["recommendations"] or None, actor=ROLE,
                          form_data=form)
            done(f"✅ Inspection report {tir['doc_no']} submitted to Planning")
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


# ----------------------------------------------------------------------------
# Annual Plan dashboard summary (shared across Planning, Production and Maintenance)
# ----------------------------------------------------------------------------
def _annual_plan_dashboard_rows(prod_dept=None, maint_dept=None):
    """Return current-year plan items, scoped to the requesting or executing department."""
    year = date.today().year
    products = [prod_dept] if prod_dept else PROD
    rows = []
    for production in products:
        for item in db.plan_items_list(year, production, dept=maint_dept):
            rows.append(dict(item, prod_dept=production))
    return rows


def _render_annual_plan_dashboard(prod_dept=None, maint_dept=None):
    """Show annual-plan KPIs and item-level follow-up on operational dashboards."""
    today = date.today()
    items = _annual_plan_dashboard_rows(prod_dept=prod_dept, maint_dept=maint_dept)
    st.divider()
    st.subheader(f"Annual Plan — {today.year}")
    if not items:
        st.info("No Annual Plan items are registered for this department and year.")
        return

    due_month = [item for item in items if item["month"] == today.month]
    submitted = sum(1 for item in items if item.get("wr_no"))
    completed = sum(1 for item in items if item.get("status") == "C")
    overdue = sum(1 for item in items
                  if item["month"] < today.month and item.get("status") != "C")

    render_kpi_cards(st, [
        ("Planned Items (Year)", len(items), "Items registered in the annual plan", "", "equipment"),
        ("Due This Month", len(due_month), "Planned items scheduled for this month", "", "clock"),
        ("Work Requests Submitted", submitted, "Items with a work request issued", "", "request"),
        ("Completed", completed, "Annual plan items marked completed", "", "check"),
        ("Overdue", overdue, "Earlier-month items not yet completed", "", "alert"),
    ])

    detail_rows = [{
        "Item Code": item.get("code") or "—",
        "Production": db.dept_en(item["prod_dept"]),
        "Month": db.MONTHS_EN[item["month"] - 1],
        "Equipment": ", ".join(item.get("tags") or []) or item.get("eq_type") or "—",
        "Plan Type": db.PLAN_TYPES.get(item.get("plan_type"), item.get("plan_type") or "—"),
        "Work Request": item.get("wr_no") or "Not submitted",
        "Status": db.PM_STATUS_AR.get(item.get("status"), item.get("status") or "—"),
        "Overdue": "Yes" if item["month"] < today.month and item.get("status") != "C" else "No",
    } for item in items]
    show_df(detail_rows, height=_h(len(detail_rows), 360))


# ----------------------------------------------------------------------------
# لوحة المتابعة
# ----------------------------------------------------------------------------
def page_dashboard():
    """Detailed Maintenance Planning dashboard. Home remains KPI-only."""
    today = date.today()
    ov = cdb("planning_overview")
    groups = cdb("list_groups", False)

    wr_counts = {r["status"]: int(r["n"] or 0) for r in db.query(
        "SELECT status, COUNT(*) n FROM work_requests GROUP BY status")}
    wr_pending = wr_counts.get("NEW", 0)
    wr_study = wr_counts.get("STUDY", 0)
    wr_converted = wr_counts.get("CONVERTED", 0) + wr_counts.get("SERVICE", 0)
    wr_rejected = wr_counts.get("REJECTED", 0)
    wr_total = sum(wr_counts.values())

    wo_rows = db.query(
        """SELECT exec_dept, status, COUNT(*) AS n FROM jobs
           WHERE doc_type='WO' GROUP BY exec_dept, status
           ORDER BY exec_dept, status""")
    wo_total = sum(int(r["n"] or 0) for r in wo_rows)
    wo_open = sum(int(r["n"] or 0) for r in wo_rows if r["status"] != "C")
    wo_completed = sum(int(r["n"] or 0) for r in wo_rows if r["status"] == "C")

    sr_rows = db.query("SELECT status, COUNT(*) n FROM service_requests GROUP BY status")
    sr_counts = {r["status"]: int(r["n"] or 0) for r in sr_rows}
    sr_total = sum(sr_counts.values())
    sr_open = sum(n for status, n in sr_counts.items() if status != "C")
    sr_completed = sr_counts.get("C", 0)

    group_total = len(groups)
    group_in_progress = sum(1 for g in groups if g["status"] == "O")
    group_pending = sum(1 for g in groups if g["status"] == "P")
    group_progress = (sum(float(g.get("progress") or 0) for g in groups) / group_total
                      if group_total else 0)

    st.header("Maintenance Planning — Overview Dashboard")
    st.caption(f"Detailed operational analysis · {today.isoformat()}")
    _render_annual_plan_dashboard()

    st.subheader("Work Request Pipeline")
    render_kpi_cards(st, [
        ("Total Work Requests", wr_total, "All work requests in the system", "", "request"),
        ("New / Pending Review", wr_pending, "Requests awaiting initial review", "", "clock"),
        ("Under Study", wr_study, "Requests being assessed by Planning", "gold", "clock"),
        ("Converted to WO / SR", wr_converted, "Requests converted to execution documents", "blue", "work"),
        ("Rejected", wr_rejected, "Requests not accepted for execution", "", "alert"),
    ], columns=5, top_margin=14)

    st.subheader("Execution Documents")
    render_kpi_cards(st, [
        ("Total Work Orders", wo_total, "All work orders issued", "", "work"),
        ("Open Work Orders", wo_open, "Work orders not yet completed", "", "clock"),
        ("Total Service Requests", sr_total, "All service requests issued", "", "request"),
        ("Open Service Requests", sr_open, "Service requests not yet completed", "", "clock"),
    ])

    st.subheader("Work Groups — Overall Progress")
    render_kpi_cards(st, [
        ("Active Work Groups", group_total, "Work groups currently registered", "", "people"),
        ("Not Started", group_pending, "Work groups awaiting execution", "", "clock"),
        ("In Progress", group_in_progress, "Work groups with execution underway", "blue", "work"),
        ("Average Progress", f"{group_progress:.1f}%" if group_total else "—", "Mean recorded progress across work groups", "", "check"),
    ])

    t1, t2, t3, t4 = st.tabs([
        "Work Request Status", "Work Orders by Department",
        "Service Request Status", "Work Group Progress"
    ])
    with t1:
        rows = [{"Status": label, "Count": count} for label, count in [
            ("New", wr_pending), ("Under Study", wr_study),
            ("Converted", wr_converted), ("Rejected", wr_rejected)] if count]
        if rows:
            render_bar_chart(st, pd, rows, "Status", "Count", height=320,
                                 chart_width=850, bar_size=60,
                                 chart_background="#FFFFFF", band_padding_inner=0.0)
        else:
            st.info("No Work Requests recorded.")
    with t2:
        if wo_rows:
            chart_rows = [{"Department": db.dept_en(r["exec_dept"]),
                "Status": fmt_status(r["status"]), "Work Orders": int(r["n"])}
                for r in wo_rows]
            render_bar_chart(st, pd, chart_rows, "Department", "Work Orders",
                                 color_col="Status", color_domain=["Completed", "In Progress", "Pending"],
                                 color_range=["#4E7A3E", "#A6CC3A", "#87957D"],
                                 height=330, chart_width=850, bar_size=60,
                                 chart_background="#FFFFFF", band_padding_inner=0.0)
        else:
            st.info("No Work Orders recorded.")
        st.caption(f"Completed Work Orders: {wo_completed} · Open Work Orders: {wo_open} · "
            f"Average response time: {ov['avg_response_h'] if ov['avg_response_h'] is not None else '—'} hours")
    with t3:
        rows = [{"Status": fmt_status(status), "Count": count}
                for status, count in sorted(sr_counts.items()) if count]
        if rows:
            render_bar_chart(st, pd, rows, "Status", "Count", height=320,
                                 chart_width=850, bar_size=60,
                                 chart_background="#FFFFFF", band_padding_inner=0.0)
        else:
            st.info("No Service Requests recorded.")
        st.caption(f"Completed Service Requests: {sr_completed} · Open: {sr_open}")
    with t4:
        if groups:
            group_rows = [{"Work Group": g["group_no"], "Work Description": g["title"],
                "Status": fmt_status(g["status"]),
                "Overall Progress (%)": float(g.get("progress") or 0),
                "Work Requests": len(g.get("wrs", [])), "Documents": len(g.get("docs", []))}
                for g in groups]
            group_df = pd.DataFrame(group_rows).sort_values(
                ["Overall Progress (%)", "Work Group"], ascending=[True, True])
            st.dataframe(group_df, hide_index=True, width="stretch",
                height=_h(len(group_df), 460),
                column_config={"Overall Progress (%)": st.column_config.ProgressColumn(
                    min_value=0, max_value=100, format="%.1f%%")})
            st.caption("Overall progress is weighted by estimated document duration. "
                "Individual document progress is available in Work Groups and the Daily Report.")
        else:
            st.info("No active Work Groups recorded.")

    st.divider()
    st.subheader("Current Planning Follow-up")
    render_kpi_cards(st, [
        ("Work Requests Awaiting Review", wr_pending + wr_study, "New and under-study requests", "", "clock"),
        ("Open Work Orders", wo_open, "Work orders not yet completed", "", "work"),
        ("Open Service Requests", sr_open, "Service requests awaiting completion", "", "request"),
    ])
    if ov["open_wo"]:
        st.caption(f"Open Work Order backlog: {ov['backlog_hours']:g} estimated hours · "
                   f"{ov['aged']} Work Orders older than 14 days.")




def page_department_dashboard():
    """Detailed KPI dashboard scoped to the signed-in maintenance department role."""
    dept = ROLE
    today = date.today()
    st.header(f"{db.dept_en(dept)} — Department Dashboard")
    st.caption("Department KPIs include Work Orders and direct Job Cards assigned to this department.")
    _render_annual_plan_dashboard(maint_dept=dept)

    doc_counts = db.query(
        """SELECT doc_type, status, COUNT(*) AS n FROM jobs
           WHERE exec_dept=? AND doc_type IN ('WO','JC')
           GROUP BY doc_type, status""", (dept,))
    summary = {"WO": {}, "JC": {}}
    for row in doc_counts:
        summary.setdefault(row["doc_type"], {})[row["status"]] = int(row["n"] or 0)

    def doc_total(kind):
        return sum(summary.get(kind, {}).values())

    def doc_open(kind):
        return sum(n for status, n in summary.get(kind, {}).items() if status != "C")

    wo_total, jc_total = doc_total("WO"), doc_total("JC")
    wo_completed = summary.get("WO", {}).get("C", 0)
    wo_pending = summary.get("WO", {}).get("P", 0)
    wo_progress = summary.get("WO", {}).get("O", 0)
    wo_completion = (wo_completed / wo_total * 100) if wo_total else 0.0
    jc_today = db.query(
        "SELECT COUNT(*) AS issued, "
        "SUM(CASE WHEN status='C' THEN 1 ELSE 0 END) AS completed "
        "FROM jobs WHERE exec_dept=? AND doc_type='JC' AND doc_date=?",
        (dept, today.isoformat()))[0]
    jc_issued_today = int(jc_today["issued"] or 0)
    jc_completed_today = int(jc_today["completed"] or 0)

    mp = db.get_manpower(today, dept)
    labor = db.query(
        """SELECT COALESCE(SUM(l.spv_hours),0) AS spv,
                  COALESCE(SUM(l.tech_hours),0) AS tech,
                  COALESCE(SUM(l.ot_hours),0) AS ot,
                  COALESCE(SUM(l.cont_hours),0) AS cont
           FROM labor_log l JOIN jobs j ON j.doc_no=l.job_no
           WHERE j.exec_dept=? AND l.work_date=?""", (dept, today.isoformat()))[0]
    capacity = db.get_daily_labor_capacity(today, dept)

    st.subheader("Work Orders")
    render_kpi_cards(st, [
        ("Total Work Orders", wo_total, "Work orders assigned to this department", "", "work"),
        ("Open Work Orders", doc_open("WO"), "Work orders not yet completed", "", "clock"),
        ("Completed", wo_completed, "Work orders closed successfully", "", "check"),
        ("Pending", wo_pending, "Work orders awaiting execution", "", "clock"),
        ("In Progress", wo_progress, "Work orders currently being executed", "blue", "work"),
        ("Work Order Completion Rate", f"{wo_completion:.1f}%", "Completed work orders as a share of total", "", "check"),
    ])
    if wo_total:
        st.progress(wo_completion / 100)

    st.subheader("Job Cards — Daily Activity")
    render_kpi_cards(st, [
        ("Job Cards Issued Today", jc_issued_today, "Job cards issued on the selected date", "", "request"),
        ("Job Cards Completed Today", jc_completed_today, "Job cards completed on the selected date", "", "check"),
    ])

    st.subheader("Work Order Completion Rate")
    chart_rows = []
    for label, total, completed_count in (
        ("Work Orders", wo_total, wo_completed),
    ):
        if total:
            completed_pct = completed_count / total * 100
            chart_rows.extend([
                {"Document Type": label, "Status": "Completed",
                 "Percentage": completed_pct, "Count": completed_count, "Total": total},
                {"Document Type": label, "Status": "Remaining",
                 "Percentage": 100 - completed_pct, "Count": total - completed_count, "Total": total},
            ])
    if chart_rows:
        render_completion_bar(st, pd, chart_rows, height=135)
    else:
        st.info("No Work Orders or Job Cards are assigned to this department yet.")

    st.subheader(f"Manpower & Hours — {today.isoformat()}")
    render_kpi_cards(st, [
        ("Approved Technicians", mp.get("approved", 0), "Approved technician strength for this department", "", "people"),
        ("Technicians Present", mp.get("technicians", 0), "Technicians recorded as present today", "", "people"),
        ("Regular Hours Capacity", f'{capacity["capacity"]:g} h', "Present technicians × standard daily hours", "", "hours"),
        ("Regular Technician Hours Used", f'{capacity["used"]:g} h', "Regular technician hours recorded today", "", "hours"),
    ])
    if int(mp.get("technicians", 0) or 0) < int(mp.get("approved", 0) or 0):
        st.warning(f'Technician attendance is below approved strength by {int(mp.get("approved",0))-int(mp.get("technicians",0))} technician(s).')
    render_kpi_cards(st, [
        ("Supervisor Hours", f'{labor["spv"]:g} h', "Supervisor hours recorded today", "", "people"),
        ("Technician Hours", f'{labor["tech"]:g} h', "Technician execution hours recorded today", "", "hours"),
        ("Overtime Hours", f'{labor["ot"]:g} h', "Overtime hours recorded today", "", "hours"),
        ("Contractor Hours", f'{labor["cont"]:g} h', "Contractor hours recorded today", "", "people"),
        ("Total Hours Today", f'{sum(float(labor[k] or 0) for k in ("spv","tech","ot","cont")):g} h', "Combined hours across workforce categories today", "", "hours"),
    ])

    st.subheader("Open Work Orders & Job Cards")
    open_rows = db.query(
        """SELECT doc_no, doc_type, doc_date, description, status, progress, est_hours
           FROM jobs WHERE exec_dept=? AND doc_type='WO' AND status!='C'
           ORDER BY doc_date, doc_no""", (dept,))
    show_df(open_rows, {"doc_no":"Document No.","doc_date":"Issue Date",
                        "description":"Description","status":"Status","progress":"Progress %",
                        "est_hours":"Estimated Hours"})


# ----------------------------------------------------------------------------
# متابعة الأعمال: عرض فقط للتخطيط , وإدخال لأقسام الصيانة
# ----------------------------------------------------------------------------
def _jc_close_ui(job):
    """Maintenance closes a Job Card whose work turned out to need Planning (spare parts, welding...)."""
    if job["doc_type"] != "JC" or job["status"] == "C":
        return
    no = job["doc_no"]
    with st.expander("⛔ Close — this work needs Planning (spare parts, welding...)"):
        st.caption("The Job Card closes today and the requesting department starts a Work Request. "
                   "If the work is finished, set the status to Completed instead.")
        reasons = [k for k in db.JC_CLOSE_REASONS if k != "AUTO"]
        r = st.selectbox("Reason", reasons, format_func=db.JC_CLOSE_REASONS.get, key=f"jcr_{no}")
        note = st.text_area("Notes * (what was done and what remains)", height=70, key=f"jcn_{no}")
        if st.button("Close Job Card", key=f"jcc_{no}"):
            try:
                db.close_job_planning(no, r, note, ROLE)
                done(f"Job Card {no} closed — the requesting department will raise a Work Request")
            except ValueError as e:
                st.error(str(e))


def _job_tir(job):
    """Inspection verdict + welding / coating requirements for this job. Maintenance sees a report only after
    Planning sent it with recommendations; Planning and Inspection see it as soon as it is submitted."""
    for t in db.tir_for_job(job):
        data = tir_form.load(t)
        if t["status"] != "C" or not data:
            continue
        if ROLE in MAINT and not (t.get("sent_at") and t.get("sent_with_recs")):
            continue
        with st.expander(f"🔬 {t['doc_no']} — Inspection Requirements", expanded=False):
            tir_form.requirements_card(data)


def _render_job_detail_group(record, title, keys, wide_keys=()):
    """Render a compact, grouped set of Work Order fields."""
    entries = []
    boolean_keys = {"cat_set", "need_crane", "need_forklift", "need_scaffold",
                    "need_transport"}
    for key in keys:
        if key not in record:
            continue
        value = record.get(key)
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        if key in boolean_keys:
            value = bool(value)
        entries.append((key, value))

    if not entries:
        return

    with st.container(border=True):
        st.markdown(f"**{title}**")
        compact = [(key, value) for key, value in entries if key not in wide_keys]
        for start in range(0, len(compact), 2):
            cols = st.columns(2)
            for col, (key, value) in zip(cols, compact[start:start + 2]):
                label = MY_REQUEST_DETAIL_LABELS.get(
                    key, key.replace("_", " ").strip().title()
                )
                with col:
                    st.caption(label)
                    st.write(_my_request_detail_value(key, value))
        for key, value in entries:
            if key in wide_keys:
                st.caption(MY_REQUEST_DETAIL_LABELS.get(
                    key, key.replace("_", " ").strip().title()
                ))
                st.write(_my_request_detail_value(key, value))


def _render_job_full_details(job):
    """Render all non-tabular Work Order fields in four compact sections."""
    record = dict(job)
    if job.get("wr_no"):
        requests = db.query(
            "SELECT requesting_dept, requesting_entity FROM work_requests WHERE doc_no=?",
            (job["wr_no"],))
        if requests:
            request = requests[0]
            record["requesting_entity"] = request.get("requesting_entity")
            record["requesting_dept"] = (
                record.get("requesting_dept") or request.get("requesting_dept")
            )

    _render_job_detail_group(
        record, "General Information",
        ("doc_no", "doc_type", "doc_date", "wr_no", "requesting_dept",
         "requesting_entity", "exec_dept", "tag_no", "equipment_name",
         "location", "cost_center", "contact", "description"),
        wide_keys=("description",),
    )
    _render_job_detail_group(
        record, "Planning & Requirements",
        ("category", "cat_set", "priority", "est_hours", "plan_code",
         "group_no", "planning_note", "need_crane", "need_forklift",
         "need_scaffold", "need_transport", "stock_checked"),
        wide_keys=("planning_note",),
    )
    _render_job_detail_group(
        record, "Execution Details",
        ("start_date", "end_date", "completed_at", "accepted_date",
         "accepted_by", "auto_closed_at", "close_reason", "close_note"),
        wide_keys=("close_note",),
    )
    _render_job_detail_group(
        record, "Additional Information",
        ("legacy_no", "remarks", "notes", "created_at", "updated_at"),
        wide_keys=("remarks", "notes"),
    )


def _render_job_current_status(job):
    """Render status, progress, and priority as consistent compact cards."""
    progress = 100 if job.get("status") == "C" else max(
        0, min(100, int(job.get("progress") or 0))
    )
    status = fmt_status(job.get("status")) or "—"
    with st.container(border=True):
        st.markdown("**Current Status**")
        status_col, progress_col, priority_col = st.columns(3)
        with status_col:
            with st.container(border=True, height=105):
                st.caption("Status")
                st.markdown(
                    f'<div style="text-align:center;padding:5px 2px;">'
                    f'<span style="display:inline-block;padding:5px 12px;border-radius:7px;'
                    f'background:#E8EEE7;color:#354A39;font-weight:800;'
                    f'border:1px solid #C9D6C7;">{status}</span></div>',
                    unsafe_allow_html=True,
                )
        with progress_col:
            with st.container(border=True, height=105):
                st.caption("Progress")
                st.markdown(
                    f'<div style="text-align:center;padding:5px 2px;">'
                    f'<span style="display:inline-block;padding:5px 12px;border-radius:7px;'
                    f'background:#E8EEE7;color:#354A39;font-weight:800;'
                    f'border:1px solid #C9D6C7;">{progress}%</span></div>',
                    unsafe_allow_html=True,
                )
        with priority_col:
            with st.container(border=True, height=105):
                st.caption("Priority")
                st.markdown(
                    f'<div style="text-align:center;padding:5px 2px;">'
                    f'{priority_badge(job.get("priority"))}</div>',
                    unsafe_allow_html=True,
                )


def _render_job_overview(job):
    """Show the Work Order summary and linked-document references by default."""
    request_dept = job.get("requesting_dept")
    request_entity = job.get("requesting_entity")
    if job.get("wr_no"):
        requests = db.query(
            "SELECT requesting_dept, requesting_entity FROM work_requests WHERE doc_no=?",
            (job["wr_no"],))
        if requests:
            request_dept = request_dept or requests[0].get("requesting_dept")
            request_entity = request_entity or requests[0].get("requesting_entity")

    if request_entity and request_dept:
        requester = f"{db.dept_en(request_dept)} — {request_entity}"
    elif request_entity:
        requester = request_entity
    elif request_dept:
        requester = db.dept_en(request_dept)
    else:
        requester = "—"

    # Keep document identity and key equipment/requester details compact.
    with st.container(border=True):
        header = st.columns(3)
        for col, label, value in zip(
            header,
            ("Work Order", "Issue Date", "Document Type"),
            (job.get("doc_no") or "—", job.get("doc_date") or "—", "Work Order"),
        ):
            col.caption(label)
            col.markdown(f"**{value}**")

        info = st.columns(3)
        for col, label, value in zip(
            info,
            ("Equipment / Location", "Requesting Department / Entity", "Executing Department"),
            (
                db.equipment_label(
                    job.get("tag_no"), job.get("equipment_name"), job.get("location")
                ) or "—",
                requester,
                db.dept_en(job.get("exec_dept")) or "—",
            ),
        ):
            with col:
                st.caption(label)
                st.write(value)

        st.caption("Description")
        st.write(job.get("description") or "—")

    # Status, progress, and priority are visible immediately for both read-only
    # and editable department views, without requiring the Status tab.
    _render_job_current_status(job)

    with st.expander("Full Details", expanded=False):
        _render_job_full_details(job)

    links = []
    if job.get("wr_no"):
        links.append(("Work Request", job["wr_no"]))
    if job.get("group_no"):
        links.append(("Work Group", job["group_no"]))

    service_rows = db.query(
        "SELECT doc_no, service_type, status FROM service_requests "
        "WHERE job_no=? OR (? IS NOT NULL AND wr_no=?) ORDER BY doc_no",
        (job["doc_no"], job.get("wr_no"), job.get("wr_no")),
    )
    if service_rows:
        links.append((
            "Service Requests",
            ", ".join(
                f"{row['doc_no']} ({db.SERVICE_TYPES.get(row['service_type'], '')} — "
                f"{fmt_status(row['status'])})" for row in service_rows
            ),
        ))

    inspection_rows = db.tir_for_job(job)
    if inspection_rows:
        links.append(("Inspection Reports", ", ".join(
            row["doc_no"] for row in inspection_rows
        )))

    raised_requests = db.query(
        "SELECT doc_no, requesting_dept, exec_dept FROM work_requests "
        "WHERE parent_job=? ORDER BY doc_no", (job["doc_no"],)
    )
    if raised_requests:
        links.append((
            "Work Requests Raised During Execution",
            ", ".join(
                f"{row['doc_no']} ({db.dept_en(row['requesting_dept'])} → "
                f"{db.dept_en(row['exec_dept'])})" for row in raised_requests
            ),
        ))

    st.markdown("**Linked Documents**")
    if links:
        for start in range(0, len(links), 2):
            cols = st.columns(2)
            for col, (label, value) in zip(cols, links[start:start + 2]):
                with col:
                    st.caption(label)
                    st.write(value)
    else:
        st.caption("No linked documents.")


def _render_job_card_overview(job):
    """Show a Job Card header and concise information; details remain collapsed."""
    request_dept = job.get("requesting_dept")
    request_entity = job.get("requesting_entity")
    if job.get("wr_no"):
        requests = db.query(
            "SELECT requesting_dept, requesting_entity FROM work_requests WHERE doc_no=?",
            (job["wr_no"],)
        )
        if requests:
            request_dept = request_dept or requests[0].get("requesting_dept")
            request_entity = request_entity or requests[0].get("requesting_entity")

    if request_entity and request_dept:
        requester = f"{db.dept_en(request_dept)} — {request_entity}"
    elif request_entity:
        requester = request_entity
    elif request_dept:
        requester = db.dept_en(request_dept)
    else:
        requester = "—"

    st.markdown("**Document Header**")
    header = st.columns(3)
    for col, label, value in (
        (header[0], "Document Number", job.get("doc_no") or "—"),
        (header[1], "Issue Date", job.get("doc_date") or "—"),
        (header[2], "Document Type", "Job Card"),
    ):
        col.caption(label)
        col.markdown(f"**{value}**")

    st.markdown("**Basic Information**")
    basic_left, basic_right = st.columns(2)
    with basic_left:
        st.caption("Equipment")
        st.write(db.equipment_label(
            job.get("tag_no"), job.get("equipment_name"), job.get("location")
        ) or "—")
        st.caption("Requesting Department / Entity")
        st.write(requester)
        st.caption("Description")
        st.write(job.get("description") or "—")
    with basic_right:
        st.caption("Executing Department")
        st.write(db.dept_en(job.get("exec_dept")) or "—")
        st.caption("Priority")
        st.markdown(priority_badge(job.get("priority")), unsafe_allow_html=True)
        st.caption("Cost Center")
        st.write(job.get("cost_center") or "—")

    with st.expander("Full Details", expanded=False):
        detail_record = dict(job)
        if not detail_record.get("cat_set"):
            detail_record["category"] = None
        _render_job_full_details(detail_record)


def _job_readonly(job):
    """Display a selected Work Order or Job Card in its document-specific read-only layout."""
    if job["doc_type"] == "WO":
        _render_job_overview(job)

        # Non-maintenance roles review inspection requirements without the
        # maintenance status workflow; only maintenance departments receive Status.
        if ROLE not in MAINT:
            _job_tir(job)
            tab_labels = ["Hours", "Spare Parts", "Activity Timeline"]
        else:
            tab_labels = ["Status", "Hours", "Spare Parts", "Activity Timeline"]

        tab_items = st.tabs(tab_labels)
        if ROLE not in MAINT:
            hours_tab, parts_tab, timeline_tab = tab_items
        else:
            status_tab, hours_tab, parts_tab, timeline_tab = tab_items
            with status_tab:
                _job_tir(job)

        with hours_tab:
            rows = db.query(
                "SELECT work_date, workers, spv_hours, tech_hours, ot_hours, cont_hours"
                " FROM labor_log WHERE job_no=? ORDER BY work_date DESC", (job["doc_no"],))
            show_df(rows, {"work_date": "Date", "workers": "Workers", "spv_hours": "SPV",
                           "tech_hours": "TECH", "ot_hours": "OV.T", "cont_hours": "CONT"}, 220)
        with parts_tab:
            show_df(db.query("SELECT * FROM spare_parts WHERE job_no=?", (job["doc_no"],)),
                    {"stock_no": "Stock No.", "description": "Description", "unit": "Unit",
                     "qty": "Quantity", "returned": "Returned"}, 220)
        with timeline_tab:
            show_timeline(job["doc_no"])
        return

    # Job Cards are one-day work records: no status, progress, or spare-parts workflow.
    _render_job_card_overview(job)
    details_tab, hours_tab, documents_tab, timeline_tab = st.tabs(
        ["Work Details", "Work Hours", "Related Documents", "Activity Timeline"]
    )
    with details_tab:
        _job_tir(job)
        info = [
            ("Executing Department", db.dept_en(job.get("exec_dept"))),
            ("Maintenance Category", fmt_cat(job.get("category")) if job.get("cat_set") else None),
            ("Work Date", job.get("doc_date")),
            ("Estimated Hours", job.get("est_hours")),
            ("Work Group", job.get("group_no")),
        ]
        for start_index in range(0, len(info), 2):
            cols = st.columns(2)
            for col, (label, value) in zip(cols, info[start_index:start_index + 2]):
                with col:
                    st.caption(label)
                    st.write(value if value not in (None, "") else "—")
        if job.get("close_reason"):
            st.caption("Reason Referred to Planning")
            st.write(db.JC_CLOSE_REASONS.get(job.get("close_reason"), job.get("close_reason")))
        if job.get("close_note"):
            st.caption("Closure Notes")
            st.write(job.get("close_note"))
        if job.get("remarks"):
            st.caption("Notes")
            st.write(job.get("remarks"))

    with hours_tab:
        rows = db.query(
            "SELECT work_date, workers, spv_hours, tech_hours, ot_hours, cont_hours"
            " FROM labor_log WHERE job_no=? ORDER BY work_date DESC", (job["doc_no"],)
        )
        show_df(rows, {"work_date": "Date", "workers": "Workers", "spv_hours": "SPV",
                       "tech_hours": "TECH", "ot_hours": "OV.T", "cont_hours": "CONT"}, 220)

    with documents_tab:
        raised_requests = db.query(
            "SELECT doc_no, doc_date, exec_dept, need, description, status, reject_reason "
            "FROM work_requests WHERE src_jc=? ORDER BY doc_no", (job["doc_no"],)
        )
        if raised_requests:
            st.markdown("**Work Requests Raised from this Job Card**")
            show_df(
                [{"No.": row["doc_no"], "Date": row.get("doc_date") or "—",
                  "Executing Department": ex_label(row.get("exec_dept"), True),
                  "Requested Item": NEED_LABELS.get(row.get("need"), row.get("need") or "—"),
                  "Description": row.get("description") or "—",
                  "Status": db.WR_STATUS.get(row.get("status"), row.get("status")),
                  "Rejection Reason": row.get("reject_reason") or "—"}
                 for row in raised_requests],
                height=_h(len(raised_requests), 220),
            )
        else:
            st.caption("No Work Requests have been raised from this Job Card.")
        inspection_rows = db.tir_for_job(job)
        if inspection_rows:
            st.markdown("**Related Inspection Requests**")
            show_df(
                [{"No.": row["doc_no"], "Inspection Types": row.get("types_ar") or "—",
                  "Status": row.get("status_ar") or "—"}
                 for row in inspection_rows],
                height=_h(len(inspection_rows), 180),
            )

    with timeline_tab:
        show_timeline(job["doc_no"])
def _job_editable(job):
    """Track and update jobs (Maintenance departments)."""
    no = job["doc_no"]
    if job.get("status") == "C" and (job.get("accepted_date") or job.get("auto_closed_at")):
        if job.get("auto_closed_at"):
            st.warning(f"🔒 Administratively closed on {job['auto_closed_at']} because the requesting "
                       "department did not confirm acceptance within the allowed period. "
                       "This is not an actual acceptance.")
        else:
            st.success(f"🔒 Work is complete and finally accepted on {job['accepted_date']} "
                       f"({job.get('accepted_by') or ''}) — closed and cannot be modified.")
        _job_readonly(job)
        return
    if job["doc_type"] == "WO":
        _render_job_overview(job)
    else:
        _render_job_card_overview(job)
    tabs = ["Status" if job["doc_type"] == "WO" else "Work Details", "Work Hours"] + (["Spare Parts"] if job["doc_type"] == "WO" else []) + ["Related Requests", "Activity Timeline"]
    tab_items = st.tabs(tabs)
    t1, t2 = tab_items[0], tab_items[1]
    if job["doc_type"] == "WO":
        t3, t4, t5 = tab_items[2], tab_items[3], tab_items[4]
    else:
        t4, t5 = tab_items[2], tab_items[3]
    with t1:
        _job_tir(job)
        if job["doc_type"] == "WO":
            chk = st.checkbox("Theoretical stock check completed", value=bool(job["stock_checked"]),
                              key=f"chk_{no}")
            if chk != bool(job["stock_checked"]):
                db.set_stock_checked(no, chk, ROLE)
                rerun_current_page()
        _jc_close_ui(job)
        if job["doc_type"] == "WO":
            new = seg("New Status", list(db.STATUS), f"st_{no}", fmt_status, default=job["status"])
            prog = st.slider("Completion Percentage", 0, 99,
                             min(99, int(job["progress"] or 0)), key=f"pg_{no}")
            rem = st.text_input("Notes / Reason", value=job["remarks"] or "", key=f"rm_{no}")
            if st.button("Update Status and Progress", type="primary", key=f"up_{no}"):
                try:
                    db.set_job_status(no, new, prog, rem or None, actor=ROLE)
                    st.session_state["_flash"] = "Updated"
                    rerun_current_page()
                except ValueError as e:
                    st.error(str(e))
    with t2:
        if st.button("➕ Record Hours", key=f"labbtn_{no}"):
            dlg_labor(no)
        show_df(db.query("SELECT * FROM labor_log WHERE job_no=? ORDER BY work_date DESC", (no,)),
                {"work_date": "Date", "workers": "Workers", "spv_hours": "SPV",
                 "tech_hours": "TECH", "ot_hours": "OV.T", "cont_hours": "CONT",
                 "note": "Note"}, 190)
    if job["doc_type"] == "WO":
        with t3:
            if st.button("➕ Spare Part", key=f"spbtn_{no}"):
                dlg_spare(no)
            show_df(db.query("SELECT * FROM spare_parts WHERE job_no=?", (no,)),
                    {"stock_no": "Stock No.", "description": "Description", "unit": "Unit",
                     "qty": "Quantity", "returned": "Returned"}, 190)
    with t4:
        if job.get("plan_code"):
            st.warning(f"🔒 Work scheduled in the Annual Plan (item code {job['plan_code']}): Maintenance Planning "
                       "is responsible for issuing all required Work Orders, Service Requests, and Inspections. Maintenance departments must not submit requests for this item. "
                       "Maintenance departments must not submit requests against it. Enter requirements in the Status tab Notes for Planning to follow up.")
        else:
            st.caption("Need equipment maintenance or assistance during execution? Submit a Work Request — Planning will review it "
                       "and issue a Work Order and/or Service Request, or assign the executing department if not specified.")
            if st.button("➕ Work Request / Assistance", key=f"subwr_{no}", type="primary"):
                dlg_wr(parent=job)
        wrs = db.query("SELECT * FROM work_requests WHERE parent_job=? ORDER BY doc_no", (no,))
        show_df([dict(w, status=db.WR_STATUS.get(w["status"], w["status"]),
                      target=ex_label(w["exec_dept"], True),
                      need_ar=NEED_LABELS.get(w["need"], w["need"] or ""),
                      docs=", ".join(x["doc_no"] for x in
                                     db.wr_children(w["doc_no"])[0] + db.wr_children(w["doc_no"])[1]))
                 for w in wrs],
                {"doc_no": "Request", "target": "Executor", "need_ar": "Requested",
                 "description": "Description", "status": "Status", "docs": "Issued Documents"}, 150)
        sr_rows = db.query("SELECT * FROM service_requests WHERE job_no=? ORDER BY doc_no", (no,))
        show_df([dict(r, service_type=db.SERVICE_TYPES.get(r["service_type"], ""),
                      status=fmt_status(r["status"])) for r in sr_rows],
                {"doc_no": "Service Request", "service_type": "Service", "description": "Description",
                 "status": "Status"}, 130)
    with t5:
        show_timeline(no)


def page_tracking():
    # Primary controls: status, search, and sort. Department, type, and priority
    # remain available as secondary filters where the user's role permits them.
    params = []
    sql = "SELECT * FROM jobs WHERE 1=1"
    if ROLE in MAINT:
        sql += " AND exec_dept=?"
        params.append(ROLE)
    jobs = db.query(sql + " ORDER BY doc_date DESC, doc_no DESC", params)

    view = [dict(j,
                 status="" if j["doc_type"] == "JC" else fmt_status(j["status"]),
                 status_code=j["status"],
                 doc_type_code=j["doc_type"],
                 progress=None if j["doc_type"] == "JC" else j["progress"],
                 category=fmt_cat(j["category"] if j["cat_set"] else None),
                 exec_dept=db.dept_en(j["exec_dept"])) for j in with_equip(jobs)]
    # Keep the tracking table focused on the fields needed for daily review.
    # Department is shown to Planning; maintenance departments already know their own scope.
    tracking_columns = {
        "doc_no": "No.",
        "doc_date": "Issue Date",
        "equip": "Equipment",
        "description": "Description",
        "status": "Status",
    }
    if any(j["doc_type"] == "WO" for j in jobs):
        tracking_columns["progress"] = "Progress %"
    if ROLE == "PLN":
        tracking_columns["exec_dept"] = "Department"
    tracking_columns["notes"] = "Notes"
    tracking_columns["priority"] = "Priority"

    filters = [
        {"key": "status", "label": "Status", "field": "status_code", "inline": True,
         "width": 1.2, "options": ["P", "O", "C"],
         "format_func": lambda value: fmt_status(value)},
        {"key": "type", "label": "Document Type", "field": "doc_type_code",
         "options": ["WO", "JC"],
         "format_func": lambda value: {"All": "All", "WO": "Work Orders", "JC": "Job Card"}.get(value, str(value)),
         "default": "All"},
        {"key": "priority", "label": "Priority", "field": "priority"},
    ]
    if ROLE not in MAINT:
        filters.insert(1, {
            "key": "department", "label": "Executing Department", "field": "exec_dept",
        })

    view = apply_table_controls(
        st, view, tracking_columns, key="work_order_tracking",
        filters=filters,
        sort_options=["date_desc", "date_asc", "priority", "progress_asc", "doc_asc"],
        default_sort="date_desc",
        date_key="doc_date",
        search_placeholder="Search number, description, or equipment...",
        show_sort=True,
    )
    st.caption(f"{len(view)} records")

    sel, detail = record_browser(
        view, tracking_columns, "work_order_tracking", title="Work Order & Job Card List",
        height=_h(len(view), 520),
        progress="Progress %" if "progress" in tracking_columns else None,
        filter_rows=False,
        panel_height=900,
        table_height=800,
    )
    if sel:
        with detail:
            job = db.get_job(sel["doc_no"])
            if not job:
                st.warning("The selected record could not be loaded.")
            elif job.get("doc_type") == "WO":
                if ROLE == "PLN":
                    _job_readonly(job)
                else:
                    _job_editable(job)
            else:
                if ROLE == "PLN":
                    _job_readonly(job)
                else:
                    _job_editable(job)
    
def page_production_home():
    """Concise home indicators for the selected Production department."""
    dept = ROLE
    counts = {r["status"]: int(r["n"] or 0) for r in db.query(
        "SELECT status, COUNT(*) n FROM work_requests WHERE requesting_dept=? GROUP BY status",
        (dept,))}
    wr_nos = [r["doc_no"] for r in db.query(
        "SELECT doc_no FROM work_requests WHERE requesting_dept=?", (dept,))]
    if wr_nos:
        marks = ",".join("?" for _ in wr_nos)
        wo = db.query(
            f"SELECT COUNT(*) n FROM jobs WHERE doc_type='WO' AND status!='C' "
            f"AND (requesting_dept=? OR wr_no IN ({marks}))", [dept] + wr_nos)[0]["n"]
        sr = db.query(
            f"SELECT COUNT(*) n FROM service_requests WHERE status!='C' "
            f"AND (requesting_dept=? OR wr_no IN ({marks}))", [dept] + wr_nos)[0]["n"]
    else:
        wo = db.query("SELECT COUNT(*) n FROM jobs WHERE doc_type='WO' AND status!='C' "
                      "AND requesting_dept=?", (dept,))[0]["n"]
        sr = db.query("SELECT COUNT(*) n FROM service_requests WHERE status!='C' "
                      "AND requesting_dept=?", (dept,))[0]["n"]

    wr_marks = ",".join("?" for _ in wr_nos)
    if wr_nos:
        jc_rows = db.query(
            f"SELECT doc_no, doc_date, status FROM jobs WHERE doc_type='JC' "
            f"AND (requesting_dept=? OR wr_no IN ({wr_marks}))", [dept] + wr_nos)
    else:
        jc_rows = db.query(
            "SELECT doc_no, doc_date, status FROM jobs WHERE doc_type='JC' AND requesting_dept=?",
            (dept,))
    today_iso = date.today().isoformat()
    jc_issued_today = sum(1 for j in jc_rows if j["doc_date"] == today_iso)
    jc_completed_today = sum(1 for j in jc_rows if j["doc_date"] == today_iso and j["status"] == "C")

    st.header(f"{db.dept_en(dept)} — Home")
    st.caption(f"Key operational indicators · {today_iso}")
    render_kpi_cards(st, [
        ("Total Work Requests", sum(counts.values()), "All requests submitted by this department", "", "request"),
        ("New Requests", counts.get("NEW", 0), "Requests awaiting Planning review", "", "clock"),
        ("Under Review", counts.get("STUDY", 0), "Requests currently under assessment", "gold", "clock"),
        ("Open Work Orders", int(wo or 0), "Work orders not yet completed", "", "work"),
        ("Open Service Requests", int(sr or 0), "Service requests not yet completed", "", "request"),
    ])
    render_kpi_cards(st, [
        ("Job Cards Issued Today", jc_issued_today, "Job cards issued today", "", "request"),
        ("Job Cards Completed Today", jc_completed_today, "Job cards completed today", "", "check"),
    ])
    st.divider()
    page_my_requests(read_only=True)


def page_inspection_home():
    """Concise operational indicators for the Inspection department."""
    rows = db.list_tirs()
    today = date.today().isoformat()
    open_rows = [r for r in rows if r["status"] != "C"]
    overdue = [r for r in open_rows if r.get("due_date") and r["due_date"] < today]
    counts = {k: sum(1 for r in rows if r["status"] == k) for k in ("P", "O", "C")}
    st.header("Technical Inspection — Home")
    st.caption(f"Key operational indicators · {today}")
    render_kpi_cards(st, [
        ("Total Inspection Requests", len(rows), "All technical inspection requests", "", "request"),
        ("Awaiting Inspection", counts["P"], "Requests waiting for Inspection action", "", "clock"),
        ("Inspection in Progress", counts["O"], "Requests currently being inspected", "blue", "work"),
        ("Reports Issued", counts["C"], "Requests with reports issued", "", "check"),
        ("Overdue Requests", len(overdue), "Open requests past their required date", "", "alert"),
    ])
    st.divider()
    page_tir(read_only=True)


def page_inspection_dashboard():
    """Read-only overview of Inspection requests, stages, and preparation requirements."""
    rows = db.list_tirs()
    today = date.today().isoformat()
    open_rows = [r for r in rows if r["status"] != "C"]
    overdue = [r for r in open_rows if r.get("due_date") and r["due_date"] < today]
    stages = {}
    types = {}
    req_total = req_waiting = req_done = 0
    for r in rows:
        stages[r["stage_ar"]] = stages.get(r["stage_ar"], 0) + 1
        for typ in r.get("types", []):
            label = db.INSP_TYPES.get(typ, typ)
            types[label] = types.get(label, 0) + 1
        for req in r.get("reqs", []):
            req_total += 1
            if not req.get("doc_no"):
                req_waiting += 1
            elif req.get("done"):
                req_done += 1

    st.header("Technical Inspection — Dashboard")
    st.caption("Read-only overview of inspection workload, request stages and preparation requirements.")
    render_kpi_cards(st, [
        ("Total Requests", len(rows), "All inspection requests recorded", "", "request"),
        ("Open Requests", len(open_rows), "Requests not yet closed", "", "clock"),
        ("Overdue Requests", len(overdue), "Open requests past their required date", "", "alert"),
        ("Requirements", req_total, "Preparation requirements recorded in requests", "", "equipment"),
        ("Requirements Awaiting Planning Document", req_waiting, "Requirements without a linked planning document", "", "clock"),
    ])

    left, right = st.columns(2)
    with left:
        st.subheader("Requests by Stage")
        if stages:
            render_bar_chart(st, pd, [{"Stage": x, "Requests": n} for x, n in stages.items()], "Stage", "Requests", height=210)
        else:
            st.info("No inspection requests available.")
    with right:
        st.subheader("Requested Inspection Types")
        if types:
            render_bar_chart(st, pd, [{"Inspection Type": x, "Requests": n} for x, n in types.items()], "Inspection Type", "Requests", height=210)
        else:
            st.info("No inspection types recorded.")

    st.subheader("Preparation Requirements")
    st.dataframe(pd.DataFrame([
        {"Metric": "Total requirements", "Count": req_total},
        {"Metric": "Awaiting Planning document", "Count": req_waiting},
        {"Metric": "Completed linked documents", "Count": req_done},
        {"Metric": "Linked but not completed", "Count": req_total - req_waiting - req_done},
    ]), hide_index=True, width="stretch")
    if overdue:
        st.subheader("Overdue Inspection Requests")
        show_df(overdue, {"doc_no": "No.", "doc_date": "Issue Date", "due_date": "Required By",
                          "equip": "Equipment", "types_ar": "Inspection Types", "priority": "Priority", "stage_ar": "Stage"})


def page_inspection_daily():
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


def page_production_dashboard():
    """Read-only dashboard scoped to the signed-in Production department."""
    dept = ROLE
    dept_name = db.dept_en(dept)
    wrs = db.query(
        "SELECT * FROM work_requests WHERE requesting_dept=? ORDER BY doc_date DESC, doc_no DESC",
        (dept,))
    wr_nos = [w["doc_no"] for w in wrs]
    wr_counts = {r["status"]: int(r["n"] or 0) for r in db.query(
        "SELECT status, COUNT(*) n FROM work_requests WHERE requesting_dept=? GROUP BY status",
        (dept,))}
    wr_total = sum(wr_counts.values())
    new_count = wr_counts.get("NEW", 0)
    study_count = wr_counts.get("STUDY", 0)

    if wr_nos:
        marks = ",".join("?" for _ in wr_nos)
        jobs = db.query(
            f"SELECT * FROM jobs WHERE doc_type='WO' AND (requesting_dept=? OR wr_no IN ({marks})) "
            "ORDER BY doc_date DESC, doc_no DESC", [dept] + wr_nos)
        srs = db.query(
            f"SELECT * FROM service_requests WHERE (requesting_dept=? OR wr_no IN ({marks})) "
            "ORDER BY doc_date DESC, doc_no DESC", [dept] + wr_nos)
    else:
        jobs = db.query(
            "SELECT * FROM jobs WHERE doc_type='WO' AND requesting_dept=? ORDER BY doc_date DESC, doc_no DESC",
            (dept,))
        srs = db.query(
            "SELECT * FROM service_requests WHERE requesting_dept=? ORDER BY doc_date DESC, doc_no DESC",
            (dept,))

    wo_open = sum(1 for j in jobs if j["status"] != "C")
    wo_done = sum(1 for j in jobs if j["status"] == "C")
    sr_open = sum(1 for x in srs if x["status"] != "C")
    sr_done = sum(1 for x in srs if x["status"] == "C")

    st.header(f"{dept_name} — Department Dashboard")
    st.caption(f"Read-only operational overview for {dept_name}. Data is restricted to this requesting department.")
    _render_annual_plan_dashboard(prod_dept=dept)
    all_groups_for_dept = cdb("list_groups", True)
    dept_groups_for_kpi = [
        g for g in all_groups_for_dept
        if g.get("requesting_dept") == dept
        or any(w.get("requesting_dept") == dept for w in g.get("wrs", []))
    ]
    render_kpi_cards(st, [
        ("Work Requests", wr_total, "Requests submitted by this department", "", "request"),
        ("New / Under Review", new_count + study_count, "Requests awaiting or undergoing review", "", "clock"),
        ("Open Work Orders", wo_open, "Work orders not yet completed", "", "work"),
        ("Open Service Requests", sr_open, "Service requests awaiting completion", "", "request"),
        ("Active Work Groups", sum(1 for g in dept_groups_for_kpi if g.get("status") != "C"), "Work groups linked to this department and still active", "", "people"),
    ])

    st.divider()
    left, right = st.columns(2)
    with left:
        st.subheader("Work Request Status")
        wr_labels = {"NEW": "New", "STUDY": "Under Review", "CONVERTED": "Converted to WO",
                     "SERVICE": "Converted to Service", "REJECTED": "Rejected"}
        wr_data = [{"Status": wr_labels.get(code, code), "Requests": wr_counts.get(code, 0)}
                   for code in wr_labels]
        show_df(wr_data, height=220)
        if wr_total:
            render_bar_chart(st, pd, wr_data, "Status", "Requests", height=190)
    with right:
        st.subheader("Work Orders by Maintenance Department")
        wo_by_dept = {}
        for j in jobs:
            code = j.get("exec_dept") or "Other"
            wo_by_dept.setdefault(code, {"Open": 0, "Completed": 0})
            wo_by_dept[code]["Completed" if j["status"] == "C" else "Open"] += 1
        wo_data = [{"Maintenance Department": db.dept_en(code),
                    "Open": vals["Open"], "Completed": vals["Completed"]}
                   for code, vals in sorted(wo_by_dept.items())]
        if wo_data:
            chart_rows = [
                {"Maintenance Department": row["Maintenance Department"],
                 "Status": status, "Work Orders": row[status]}
                for row in wo_data for status in ("Completed", "Open")
                if row[status]
            ]
            render_bar_chart(st, pd, chart_rows, "Maintenance Department", "Work Orders",
                             color_col="Status", color_domain=["Completed", "Open"],
                             color_range=["#4E7A3E", "#A6CC3A"], height=185)
        else:
            st.info("No Work Orders have been issued for this department.")

    st.divider()
    left, right = st.columns(2)
    with left:
        st.subheader("External Service Requests")
        sr_counts = {}
        for service in srs:
            sr_counts[service["status"]] = sr_counts.get(service["status"], 0) + 1
        sr_labels = {"P": "Pending", "O": "In Progress", "C": "Completed"}
        sr_data = [{"Status": sr_labels.get(code, code), "Requests": sr_counts.get(code, 0)}
                   for code in ("P", "O", "C")]
        show_df(sr_data, height=180)
        if srs:
            render_bar_chart(st, pd, sr_data, "Status", "Requests", height=180)
        else:
            st.info("No external Service Requests have been recorded.")
    with right:
        st.subheader("Work Order Summary")
        wo_data_status = [
            {"Status": "Pending", "Work Orders": sum(1 for j in jobs if j["status"] == "P")},
            {"Status": "In Progress", "Work Orders": sum(1 for j in jobs if j["status"] == "O")},
            {"Status": "Completed", "Work Orders": wo_done}]
        show_df(wo_data_status, height=180)

    st.divider()
    st.subheader("Work Groups & Overall Progress")
    all_groups = all_groups_for_dept
    dept_groups = []
    for group in all_groups:
        group_wrs = [w for w in group.get("wrs", [])
                     if w.get("requesting_dept") == dept]
        if group.get("requesting_dept") == dept or group_wrs:
            docs = [doc for w in group_wrs for doc in w.get("children", [])]
            group_view = dict(group)
            group_view["department_wrs"] = group_wrs
            group_view["department_docs"] = docs
            group_view["department_progress"] = db.calc_progress(docs) if docs else 0
            dept_groups.append(group_view)

    active_groups = [g for g in dept_groups if g.get("status") != "C"]
    if dept_groups:
        group_rows = [{
            "Work Group": g["group_no"], "Title": g["title"],
            "Status": fmt_status(g.get("status")),
            "Group Overall Progress %": g.get("progress", 0),
            "Department Progress %": g["department_progress"],
            "Work Requests": len(g["department_wrs"]),
            "Documents": len(g["department_docs"])
        } for g in dept_groups]
        show_df(group_rows, height=_h(len(group_rows), 360))
        if active_groups:
            st.metric("Active Work Groups", len(active_groups))
        for group in dept_groups:
            with st.expander(
                f"{group['group_no']} — {group['title']} · "
                f"Department {group['department_progress']}% / Overall {group.get('progress', 0)}%"
            ):
                st.caption(
                    f"Department progress: {group['department_progress']}% · "
                    f"Overall Work Group progress: {group.get('progress', 0)}%"
                )
                docs = group["department_docs"]
                if docs:
                    doc_rows = [{
                        "Document": d.get("doc_no"), "Type": d.get("kind"),
                        "Executing Department": d.get("party") or
                            (db.dept_en(d.get("dept")) if d.get("dept") else "External Service"),
                        "Status": fmt_status(d.get("status")),
                        "Progress %": 100 if d.get("status") == "C" else (d.get("progress") or 0),
                        "Estimated Hours": d.get("est_hours") or 0
                    } for d in docs]
                    show_df(doc_rows, height=_h(len(doc_rows), 260))
                    st.progress(max(0, min(100, group["department_progress"])) / 100)
                else:
                    st.info("No execution documents have been issued for this Work Group yet.")
    else:
        st.info("No Work Groups are currently linked to this department.")

    st.divider()
    st.subheader("Recent Work Requests")
    if wrs:
        request_rows = [{
            "Request": w["doc_no"], "Date": w["doc_date"],
            "Description": w["description"],
            "Requested Executor": db.dept_en(w["exec_dept"]),
            "Status": db.WR_STATUS.get(w["status"], w["status"])
        } for w in wrs[:30]]
        show_df(request_rows, height=_h(len(request_rows), 360))
    else:
        st.info("No Work Requests have been submitted by this department.")



MY_REQUEST_DETAIL_LABELS = {
    "doc_no": "Document Number", "doc_date": "Issue Date", "requesting_dept": "Requesting Department",
    "requesting_entity": "Requesting Entity", "exec_dept": "Executing Department", "tag_no": "Tag No.",
    "equipment_name": "Equipment Name", "location": "Location", "description": "Description",
    "priority": "Priority", "contact": "Contact / Phone", "status": "Status",
    "linked_wo": "Linked Work Order", "linked_sr": "Linked Service Request", "parent_job": "Parent Job",
    "need": "Requested Assistance", "plan_ref": "Plan Reference", "plan_code": "Plan Code",
    "legacy_no": "Legacy Reference", "submitted_at": "Submitted At", "reviewed_at": "Reviewed At",
    "reject_reason": "Rejection Reason", "group_no": "Work Group", "src_tir": "Source Inspection",
    "src_jc": "Source Job Card", "cost_center": "Cost Center", "materials": "Materials",
    "special_equip": "Special Equipment", "notes": "Notes", "created_at": "Created At",
    "doc_type": "Document Type", "wr_no": "Related Work Request", "category": "Maintenance Category",
    "est_hours": "Estimated Hours", "planning_note": "Planning Notes", "need_crane": "Crane Required",
    "need_forklift": "Forklift Required", "need_scaffold": "Scaffolding Required",
    "need_transport": "Transport Required", "stock_checked": "Theoretical Stock Check",
    "start_date": "Start Date", "end_date": "End Date", "completed_at": "Completed At",
    "progress": "Progress %", "remarks": "Remarks", "accepted_date": "Accepted Date",
    "accepted_by": "Accepted By", "auto_closed_at": "Administrative Close Date",
    "cat_set": "Maintenance Category Confirmed", "close_reason": "Closure Reason",
    "close_note": "Closure Notes", "updated_at": "Last Updated",
    "service_type": "Service Type", "from_date": "From Date", "to_date": "To Date",
    "executor": "External Executor", "accepted_date": "Accepted Date",
}

def _my_request_detail_value(key, value):
    if value is None or value == "":
        return "—"
    if key in ("requesting_dept", "exec_dept") and value:
        return db.dept_en(value)
    if key == "status":
        return db.WR_STATUS.get(value, fmt_status(value) if value in db.STATUS else value)
    if key == "priority":
        return str(value)
    if key == "category":
        return fmt_cat(value)
    if key == "need":
        return NEED_LABELS.get(value, value)
    if key == "close_reason":
        return db.JC_CLOSE_REASONS.get(value, value)
    if key in ("need_crane", "need_forklift", "need_scaffold", "need_transport",
               "stock_checked", "cat_set"):
        return "Yes" if bool(value) else "No"
    if isinstance(value, (dict, list, tuple)):
        return str(value)
    return str(value)

def _render_my_request_record(title, record):
    """Display every stored field for a selected My Requests record."""
    if not record:
        st.caption("No additional record details are available.")
        return
    st.markdown(f"**{title}**")
    entries = list(record.items())
    for start in range(0, len(entries), 2):
        cols = st.columns(2)
        for col, (key, value) in zip(cols, entries[start:start + 2]):
            label = MY_REQUEST_DETAIL_LABELS.get(
                key, key.replace("_", " ").strip().title()
            )
            with col:
                st.caption(label)
                st.write(_my_request_detail_value(key, value))

def _render_my_request_summary(record):
    """Show concise Work Request information in My Requests without expanding every DB field."""
    if not record:
        st.caption("No additional request details are available.")
        return
    st.markdown("**Request Details**")
    preferred = (
        "doc_no", "doc_date", "tag_no", "equipment_name", "location",
        "description", "requesting_dept", "requester_name", "priority",
        "need", "required_by", "notes",
    )
    entries = [(key, record.get(key)) for key in preferred
               if key in record and record.get(key) not in (None, "")]
    for start in range(0, len(entries), 2):
        cols = st.columns(2)
        for col, (key, value) in zip(cols, entries[start:start + 2]):
            label = MY_REQUEST_DETAIL_LABELS.get(
                key, key.replace("_", " ").strip().title()
            )
            with col:
                st.caption(label)
                st.write(_my_request_detail_value(key, value))


def _sent_reports(wr_no):
    """Show inspection reports that Planning has formally sent to this Work Request's requester."""
    reports = db.tir_sent_for_wr(wr_no)
    if not reports:
        return
    with st.expander(f"Inspection Reports Sent to Requester ({len(reports)})", expanded=False):
        for report in reports:
            title = f"{report['doc_no']} — Sent {report.get('sent_at') or '—'}"
            with st.expander(title, expanded=False):
                st.caption(
                    f"Sent by: {report.get('sent_by') or '—'} · "
                    f"Inspection: {report.get('types_ar') or report.get('scope_ar') or '—'}"
                )
                st.markdown("**Findings**")
                st.write(report.get("findings") or "—")
                st.markdown("**Recommendations**")
                st.write(report.get("recommendations") or "No recommendations recorded.")
                if report.get("sent_with_recs"):
                    st.info("This report was sent with recommendations.")
                else:
                    st.caption("This report was sent without recommendations.")


def page_my_requests(read_only=False):
    items = db.my_items(ROLE)
    is_maint = ROLE in MAINT
    h = st.columns([6, 2, 2])
    h[0].subheader(f"Requests — {db.dept_label(ROLE)}")
    if not read_only:
        if h[1].button("➕ Work Request / Assistance", type="primary"):
            dlg_wr()
        if not is_maint and h[2].button("⚡ Job Card"):
            dlg_jc()

    rows = [dict(
        item,
        kind_ar="Job Card" if item["kind"] == "JC" else "Work Request",
        equip=db.equipment_label(item["tag_no"], item["equipment_name"], item["location"]),
        ex=ex_label(item["exec_dept"], True),
    ) for item in items]
    if not rows:
        st.info("No requests have been submitted.")
        return

    stage_options = list(range(len(db.STEP_NAMES)))
    stage_labels = {index: label for index, label in enumerate(db.STEP_NAMES)}
    kind_options = ["WR", "JC"]
    kind_labels = {"WR": "Work Request", "JC": "Job Card"}
    executor_options = sorted({row["exec_dept"] for row in rows if row.get("exec_dept")})
    executor_labels = {code: db.dept_en(code) for code in executor_options}

    filtered = apply_table_controls(
        st, rows,
        {"doc_no": "No.", "doc_date": "Date", "equip": "Equipment",
         "description": "Description", "stage": "Stage", "progress": "Progress %",
         "ex": "Executor", "notes": "Notes"},
        key=f"my_requests_{ROLE}",
        filters=[
            {
                "key": "stage", "label": "Request Stage", "field": "step",
                "inline": True, "width": 1.7, "options": stage_options,
                "default": "All",
                "format_func": lambda value: stage_labels.get(value, value),
            },
            {
                "key": "kind", "label": "Document Type", "field": "kind",
                "options": kind_options,
                "format_func": lambda value: kind_labels.get(value, value),
            },
            {
                "key": "executor", "label": "Executing Department", "field": "exec_dept",
                "options": executor_options,
                "format_func": lambda value: executor_labels.get(value, value),
            },
        ],
        sort_options=["date_desc", "date_asc", "progress_asc", "progress_desc", "doc_asc"],
        default_sort="date_desc",
        date_key="doc_date",
        search_placeholder="Search request number, equipment, description...",
        show_sort=True,
    )
    if not filtered:
        return

    sel, detail = record_browser(
        filtered,
        {"doc_no": "No.", "doc_date": "Date", "equip": "Equipment",
         "description": "Description", "stage": "Stage", "progress": "Progress %",
         "ex": "Executor", "notes": "Notes"},
        f"my_{ROLE}_filtered", title="My Requests",
        height=_h(len(filtered), 480), progress="Progress %",
        filter_rows=False,
        details_expanded=read_only,
        panel_height=1350 if is_maint else 1100,
        table_height=1250 if is_maint else 1000,
    )
    if not sel:
        return

    # Load the selected source document and prepare references only.
    selected_is_wr = sel["kind"] == "WR"
    selected_record = None
    parent_request = None
    work_request_numbers = []
    work_order_numbers = []
    service_request_numbers = set()
    inspection_numbers = set()

    if selected_is_wr:
        wr_rows = db.query(
            "SELECT * FROM work_requests WHERE doc_no=?", (sel["doc_no"],)
        )
        selected_record = wr_rows[0] if wr_rows else None
        if selected_record:
            related_jobs = db.query(
                "SELECT * FROM jobs WHERE wr_no=? AND doc_type='WO' ORDER BY doc_no",
                (sel["doc_no"],)
            )
            related_srs = db.query(
                "SELECT doc_no FROM service_requests WHERE wr_no=? ORDER BY doc_no",
                (sel["doc_no"],)
            )
            work_order_numbers = [row["doc_no"] for row in related_jobs]
            service_request_numbers.update(row["doc_no"] for row in related_srs)

            # Include Service Requests and Inspections issued against child Work Orders.
            for related_job in related_jobs:
                job_srs = db.query(
                    "SELECT doc_no FROM service_requests WHERE job_no=? ORDER BY doc_no",
                    (related_job["doc_no"],)
                )
                service_request_numbers.update(row["doc_no"] for row in job_srs)
                inspection_numbers.update(
                    row["doc_no"] for row in db.tir_for_job(related_job)
                )
            inspection_numbers.update(
                row["doc_no"] for row in db.tir_children(sel["doc_no"])
            )
    else:
        selected_record = db.get_job(sel["doc_no"])
        if selected_record and selected_record.get("wr_no"):
            parent_rows = db.query(
                "SELECT * FROM work_requests WHERE doc_no=?",
                (selected_record["wr_no"],)
            )
            parent_request = parent_rows[0] if parent_rows else None
            work_request_numbers.append(selected_record["wr_no"])

        if selected_record:
            raised_requests = db.query(
                "SELECT * FROM work_requests WHERE src_jc=? ORDER BY doc_no",
                (selected_record["doc_no"],)
            )
            for raised_wr in raised_requests:
                work_request_numbers.append(raised_wr["doc_no"])
                raised_jobs, raised_srs = db.wr_children(raised_wr["doc_no"])
                work_order_numbers.extend(
                    job["doc_no"] for job in raised_jobs
                    if job.get("doc_type") == "WO"
                )
                service_request_numbers.update(
                    row["doc_no"] for row in raised_srs
                )
                inspection_numbers.update(
                    row["doc_no"] for row in db.tir_children(raised_wr["doc_no"])
                )
                for raised_job in raised_jobs:
                    job_srs = db.query(
                        "SELECT doc_no FROM service_requests WHERE job_no=? ORDER BY doc_no",
                        (raised_job["doc_no"],)
                    )
                    service_request_numbers.update(row["doc_no"] for row in job_srs)
                    inspection_numbers.update(
                        row["doc_no"] for row in db.tir_for_job(raised_job)
                    )

            service_request_numbers.update(
                row["doc_no"] for row in db.query(
                    "SELECT doc_no FROM service_requests WHERE job_no=? ORDER BY doc_no",
                    (selected_record["doc_no"],)
                )
            )
            inspection_numbers.update(
                row["doc_no"] for row in db.tir_for_job(selected_record)
            )

    work_request_numbers = list(dict.fromkeys(work_request_numbers))
    work_order_numbers = list(dict.fromkeys(work_order_numbers))
    service_request_numbers = sorted(service_request_numbers)
    inspection_numbers = sorted(inspection_numbers)

    with detail:
        with st.container(border=True):
            if not selected_record:
                st.warning("The selected document could not be loaded.")
                return

            # Document Header
            st.markdown("**Document Header**")
            header_cols = st.columns(3)
            header_values = (
                ("Document Number", selected_record.get("doc_no") or "—"),
                ("Issue Date", selected_record.get("doc_date") or "—"),
                ("Document Type", "Work Request" if selected_is_wr else "Job Card"),
            )
            for col, (label, value) in zip(header_cols, header_values):
                with col:
                    st.caption(label)
                    st.markdown(f"**{value}**")

            # Basic Information
            requesting_dept = (
                selected_record.get("requesting_dept")
                or (parent_request.get("requesting_dept") if parent_request else None)
            )
            requesting_entity = (
                selected_record.get("requesting_entity")
                or (parent_request.get("requesting_entity") if parent_request else None)
            )
            requester = (
                requesting_entity or db.dept_label(requesting_dept)
                if requesting_dept else requesting_entity or "—"
            )
            equipment = db.equipment_label(
                selected_record.get("tag_no"),
                selected_record.get("equipment_name"),
                selected_record.get("location"),
            ) or "—"
            st.markdown("**Basic Information**")
            basic_left, basic_right = st.columns(2)
            with basic_left:
                st.caption("Equipment")
                st.write(equipment)
                st.caption("Requesting Department / Entity")
                st.write(requester)
            with basic_right:
                st.caption("Executing Department")
                st.write(ex_label(selected_record.get("exec_dept"), True))
                st.caption("Cost Center")
                st.write(selected_record.get("cost_center") or "—")
            st.caption("Description")
            st.write(selected_record.get("description") or "—")

            with st.expander("Full Details", expanded=False):
                _render_my_request_record(
                    "Work Request Details" if selected_is_wr else "Job Card Details",
                    selected_record,
                )

            status_tab, documents_tab, timeline_tab = st.tabs(
                ["Status", "Related Documents", "Activity Timeline"]
            )

            with status_tab:
                st.markdown("**Current Status**")
                stepper(sel["step"])
                status_col, progress_col = st.columns(2)
                with status_col:
                    st.caption("Workflow Stage")
                    st.markdown(f"**{sel['stage']}**")
                progress = max(0, min(100, int(sel.get("progress") or 0)))
                with progress_col:
                    st.caption("Progress")
                    st.markdown(f"**{progress}%**")
                st.progress(progress / 100)

                if not selected_is_wr and selected_record.get("close_reason"):
                    st.warning(
                        f"Closed: {db.JC_CLOSE_REASONS.get(selected_record['close_reason'], '')}"
                        + (f" — {selected_record['close_note']}"
                           if selected_record.get("close_note") else "")
                    )
                    raised = db.query(
                        "SELECT doc_no FROM work_requests WHERE src_jc=? ORDER BY doc_no",
                        (selected_record["doc_no"],)
                    )
                    if not raised and not read_only:
                        if st.button(
                            "➕ Raise Work Request from this Job Card",
                            type="primary", key=f"fromjc_{selected_record['doc_no']}",
                        ):
                            dlg_wr(from_jc=selected_record)

                # Requester acceptance remains available in the Status tab.
                if sel.get("awaiting_sr"):
                    for sr_no in sel["awaiting_sr"]:
                        if read_only:
                            st.info(
                                f"Service {sr_no} completed — awaiting requester acceptance."
                            )
                        else:
                            st.success(
                                f"Service completed {sr_no} — Do you accept the completed service?"
                            )
                            sr_note = st.text_input(
                                "Reason (required when returning the service)",
                                key=f"sr_acc_{sr_no}",
                            )
                            sr_cols = st.columns(2)
                            if sr_cols[0].button(
                                "Accept Service", type="primary", key=f"sr_ok_{sr_no}"
                            ):
                                try:
                                    db.accept_sr(sr_no, ROLE, True)
                                    rerun_current_page()
                                except ValueError as exc:
                                    st.error(str(exc))
                            if sr_cols[1].button(
                                "Return Service", key=f"sr_back_{sr_no}"
                            ):
                                try:
                                    db.accept_sr(sr_no, ROLE, False, sr_note)
                                    rerun_current_page()
                                except ValueError as exc:
                                    st.error(str(exc))

                for job_no in sel.get("awaiting", []):
                    if read_only:
                        st.info(
                            f"Work {job_no} completed — awaiting requester acceptance."
                        )
                    else:
                        st.success(
                            f"Work completed {job_no} — Do you accept the completed work?"
                        )
                        note = st.text_input(
                            "Note (required when returning to Maintenance)",
                            key=f"acc_{job_no}",
                        )
                        accept_col, return_col = st.columns(2)
                        if accept_col.button(
                            "✅ Confirm Acceptance", type="primary",
                            key=f"ok_{job_no}",
                        ):
                            db.accept_job(job_no, ROLE, True, note or None)
                            rerun_current_page()
                        if return_col.button(
                            "↩️ Return to Maintenance", key=f"back_{job_no}"
                        ):
                            try:
                                db.accept_job(job_no, ROLE, False, note)
                                rerun_current_page()
                            except ValueError as exc:
                                st.error(str(exc))

            with documents_tab:
                if work_request_numbers:
                    st.markdown("**Work Requests**")
                    st.write(" · ".join(work_request_numbers))
                if work_order_numbers:
                    st.markdown("**Work Orders**")
                    st.write(" · ".join(work_order_numbers))
                if service_request_numbers:
                    st.markdown("**Service Requests**")
                    st.write(" · ".join(service_request_numbers))
                if inspection_numbers:
                    st.markdown("**Inspection Requests**")
                    st.write(" · ".join(inspection_numbers))
                if not any((
                    work_request_numbers, work_order_numbers,
                    service_request_numbers, inspection_numbers,
                )):
                    st.caption("No related documents have been issued.")
                if selected_is_wr:
                    _sent_reports(sel["doc_no"])

            with timeline_tab:
                show_timeline(sel["doc_no"])


# ----------------------------------------------------------------------------
# التخطيط: الرئيسية + مراجعة الطلبات
def _render_planning_home_details(item):
    """Show only supplementary information already not visible in the queue table."""
    doc_type = item.get("type") or "Transaction"
    st.caption("Additional information")
    st.caption("Equipment / Location")
    st.write(item.get("equipment") or "—")

    st.caption("Work Description")
    st.write(item.get("description") or "—")

    if doc_type == "Work Order" and item.get("status") == "Suspended":
        st.warning("Planning follow-up required: this Work Order has remained suspended beyond the configured threshold.")
        pending_cols = st.columns(2)
        with pending_cols[0]:
            st.caption("Suspended Since")
            st.write(item.get("pending_since") or "—")
        with pending_cols[1]:
            st.caption("Continuous Suspension")
            st.write(f"{item.get('pending_days', 0)} days")
        st.caption("Suspension Reason")
        st.write(item.get("pending_reason") or "—")

    if item.get("notes"):
        st.caption("Additional Notes")
        st.write(item.get("notes"))

    st.caption("Read-only summary. Use the relevant Planning workspace to perform operational actions.")

# ----------------------------------------------------------------------------
def _render_planning_queue_details(item):
    """Render the selected Work Queue record with consistent, read-only details."""
    doc_no = item.get("reference")
    doc_type = item.get("type")

    if doc_type == "Work Order":
        job = db.get_job(doc_no)
        if not job:
            st.warning("The selected Work Order could not be found.")
            return
        job = with_equip([dict(job)])[0]
        _job_readonly(job)
        return

    if doc_type == "Work Request":
        rows = db.query("SELECT * FROM work_requests WHERE doc_no=?", (doc_no,))
        if not rows:
            st.warning("The selected Work Request could not be found.")
            return
        w = with_equip(rows)[0]
        requester = w.get("requesting_entity") or db.dept_label(w.get("requesting_dept"))
        status_name = db.WR_STATUS.get(w.get("status"), w.get("status") or "—")

        st.markdown(f"**Work Request:** {ltr(w['doc_no'])}")
        left, right = st.columns(2)
        with left:
            st.caption("Issue Date")
            st.write(ltr(w.get("doc_date") or "—"))
            st.caption("Requesting Department / Entity")
            st.write(requester or "—")
            st.caption("Equipment")
            st.write(w.get("equip") or "—")
        with right:
            st.caption("Current Status")
            st.write(status_name)
            st.caption("Executing Department")
            st.write(ex_label(w.get("exec_dept"), True) or "—")
            st.caption("Priority")
            st.markdown(priority_badge(w.get("priority")), unsafe_allow_html=True)
        st.caption("Work Description")
        st.write(w.get("description") or "—")

        with st.expander("Full Details", expanded=False):
            detail_rows = [
                ("Requested Item", NEED_LABELS.get(w.get("need"), w.get("need") or "—")),
                ("Contact", w.get("contact") or "—"),
                ("Cost Center", w.get("cost_center") or "—"),
                ("Materials", w.get("materials") or "—"),
                ("Special Equipment", w.get("special_equip") or "—"),
                ("Notes", w.get("notes") or "—"),
                ("Required By", w.get("required_by") or "—"),
            ]
            for offset in range(0, len(detail_rows), 2):
                cols = st.columns(2)
                for col, (label, value) in zip(cols, detail_rows[offset:offset + 2]):
                    with col:
                        st.caption(label)
                        st.write(value)
            if w.get("parent_job"):
                st.caption("Parent Work Order")
                st.write(w["parent_job"])
            if w.get("src_tir"):
                st.caption("Source Inspection Report")
                st.write(w["src_tir"])
            if w.get("src_jc"):
                st.caption("Source Job Card")
                st.write(w["src_jc"])
            pinfo = db.plan_wr_info(w["doc_no"]) if w.get("plan_ref") else None
            if pinfo:
                st.markdown("**Annual Plan Link Details**")
                st.write({
                    "Item Code": pinfo.get("code") or "—",
                    "Equipment Type": pinfo.get("eq_type") or "Equipment",
                    "Plan Type": db.PLAN_TYPES.get(pinfo.get("plan_type"), pinfo.get("plan_type")),
                    "Month": db.MONTHS_EN[pinfo["month"] - 1] if pinfo.get("month") else "—",
                    "Year": pinfo.get("year") or "—",
                    "Equipment Tags": ", ".join(pinfo.get("tags") or []),
                    "Executing Departments": " + ".join(
                        db.plan_dept_en(x) for x in pinfo.get("depts") or []
                    ),
                    "Plan Notes": pinfo.get("notes") or "—",
                })

        status_tab, related_tab, timeline_tab = st.tabs(
            ["Status", "Related Documents", "Activity Timeline"]
        )
        with status_tab:
            st.markdown("**Current Status**")
            st.write(status_name)
            if w.get("reject_reason"):
                st.warning(f"Rejection / Return Reason: {w['reject_reason']}")
            if w.get("review_note"):
                st.caption("Planning Review Notes")
                st.write(w["review_note"])
        with related_tab:
            jobs, srs = db.wr_children(w["doc_no"])
            related = [
                {"Document No.": x["doc_no"], "Type": "Work Order",
                 "Department / Company": db.dept_en(x.get("exec_dept")) or "—",
                 "Status": fmt_status(x.get("status"))}
                for x in jobs
            ] + [
                {"Document No.": x["doc_no"], "Type": "Service Request",
                 "Department / Company": x.get("executor") or "—",
                 "Status": fmt_status(x.get("status"))}
                for x in srs
            ]
            if related:
                show_df(related, height=_h(len(related), 220))
            else:
                st.caption("No related documents have been issued.")
            _sent_reports(w["doc_no"])
        with timeline_tab:
            show_timeline(w["doc_no"])
        return

    if doc_type == "Service Request":
        rows = with_equip(db.query("SELECT * FROM service_requests WHERE doc_no=?", (doc_no,)))
        if not rows:
            st.warning("The selected Service Request could not be found.")
            return
        sr = rows[0]
        service_name = db.SERVICE_TYPES.get(
            sr.get("service_type"), sr.get("service_type") or "—"
        )
        status_name = (
            "Awaiting Requester Acceptance"
            if sr.get("status") == "C" and not sr.get("accepted_date")
            else fmt_status(sr.get("status"))
        )
        st.markdown(f"**Service Request:** {ltr(sr['doc_no'])} · {service_name}")
        left, right = st.columns(2)
        with left:
            st.caption("Issue Date")
            st.write(ltr(sr.get("doc_date") or "—"))
            st.caption("Requesting Department")
            st.write(db.dept_en(sr.get("requesting_dept")) or "—")
            st.caption("Equipment")
            st.write(sr.get("equip") or "—")
        with right:
            st.caption("Current Status")
            st.write(status_name or "—")
            st.caption("Executing Party")
            st.write(sr.get("executor") or "—")
            st.caption("Progress")
            progress = max(0, min(100, int(sr.get("progress") or 0)))
            st.write(f"{progress}%")
        st.caption("Description")
        st.write(sr.get("description") or "—")

        with st.expander("Full Details", expanded=False):
            details = [
                ("From Date", sr.get("from_date") or "—"),
                ("To Date", sr.get("to_date") or "—"),
                ("Work Request", sr.get("wr_no") or "—"),
                ("Work Order", sr.get("job_no") or "—"),
                ("Remarks", sr.get("remarks") or "—"),
                ("Cost Center", sr.get("cost_center") or "—"),
            ]
            for offset in range(0, len(details), 2):
                cols = st.columns(2)
                for col, (label, value) in zip(cols, details[offset:offset + 2]):
                    with col:
                        st.caption(label)
                        st.write(value)
            if sr.get("accepted_date"):
                st.caption("Acceptance")
                st.write(
                    f"Accepted by {db.dept_en(sr.get('accepted_by')) or sr.get('accepted_by') or '—'} "
                    f"on {sr['accepted_date']}."
                )

        status_tab, hours_tab, materials_tab, related_tab, timeline_tab = st.tabs(
            ["Status", "Work Hours", "Inventory & Materials",
             "Related Documents", "Activity Timeline"]
        )
        with status_tab:
            st.markdown("**Current Status**")
            st.write(status_name or "—")
            st.progress(progress / 100)
            if sr.get("accepted_date"):
                st.success(
                    f"Accepted by {db.dept_en(sr.get('accepted_by')) or sr.get('accepted_by') or '—'} "
                    f"on {sr['accepted_date']}."
                )
            elif sr.get("status") == "C":
                st.warning("Service completed — awaiting acceptance by the requesting department.")
        with hours_tab:
            hrs = db.query(
                "SELECT work_date, workers, hours, note FROM sr_labor_log "
                "WHERE sr_no=? ORDER BY work_date DESC", (doc_no,)
            )
            if hrs:
                st.metric("Total Hours", f"{sum(float(x.get('hours') or 0) for x in hrs):g}")
            show_df(hrs, {"work_date": "Date", "workers": "Workers",
                          "hours": "Hours", "note": "Note"}, 190)
        with materials_tab:
            materials = db.query("SELECT * FROM sr_materials WHERE sr_no=?", (doc_no,))
            show_df(materials, {"stock_no": "Stock No.", "description": "Description",
                                "unit": "Unit", "qty": "Quantity", "returned": "Returned"}, 190)
        with related_tab:
            related = []
            if sr.get("wr_no"):
                related.append({"Type": "Work Request", "Document No.": sr["wr_no"]})
            if sr.get("job_no"):
                related.append({"Type": "Work Order", "Document No.": sr["job_no"]})
            if related:
                show_df(related, height=_h(len(related), 180))
            else:
                st.caption("No related documents are linked.")
        with timeline_tab:
            show_timeline(sr["doc_no"])
        return

    st.info("Select a Work Request, Work Order, or Service Request to view its details.")

@st.fragment
def page_planning_home():
    """Render Planning home in isolation; widget changes rerun this fragment only."""
    current_version = db.data_version()
    current_day = date.today().isoformat()
    view_model = _cached_planning_home_view_model(
        current_version, current_day
    )
    render_planning_home(
        st=st, pd=pd, view_model=view_model,
        render_details=_render_planning_home_details
    )
def page_other_wr():
    """Planning issues a standard Work Request on behalf of an external requester."""
    st.subheader("Other — External Work Request")
    st.caption("Use this page to register a maintenance request received from a department or entity outside the system. "
               "The request follows the standard Work Request review and conversion workflow.")
    if st.button("Issue Work Request", type="primary", key="issue_external_wr"):
        dlg_wr(external=True)


REVIEW_VIEWS = {"pending": ("Pending Review", ("NEW", "STUDY")),
                "follow": ("Converted — Follow-up", ("CONVERTED", "SERVICE")),
                "all": ("All", ("NEW", "STUDY", "CONVERTED", "SERVICE", "REJECTED"))}


def page_wr_review():
    st.markdown("## Work Request Review")
    st.caption("Browse requests by status, then select a request to view its details and available actions.")
    cnt = {k: db.query("SELECT COUNT(*) n FROM work_requests WHERE status IN (%s)" %
                       ",".join("?" * len(v[1])), v[1])[0]["n"] for k, v in REVIEW_VIEWS.items()}

    all_statuses = tuple(dict.fromkeys(code for _, codes in REVIEW_VIEWS.values() for code in codes))
    wrs = db.query("SELECT * FROM work_requests WHERE status IN (%s) ORDER BY doc_date DESC,"
                   " doc_no DESC" % ",".join("?" * len(all_statuses)), all_statuses)
    if not wrs:
        st.success("No Work Requests recorded.")
        return

    rows = with_equip([dict(w, req=(w.get("requesting_entity") or db.dept_en(w["requesting_dept"])),
                            src=("External" if w["requesting_dept"] == "OTH" else
                                 "Maintenance" if w["requesting_dept"] in MAINT else "Production"),
                            ex=ex_label(w["exec_dept"], True),
                            need_ar=NEED_LABELS.get(w["need"], w["need"] or ""),
                            prio=fmt_prio(w["priority"]),
                            status=w["status"],
                            st_ar=db.WR_STATUS.get(w["status"], w["status"])) for w in wrs])
    rename = {"doc_no": "No.", "doc_date": "Date", "req": "Requester",
              "st_ar": "Status", "ex": "Executor", "equip": "Equipment",
              "description": "Description", "notes": "Notes", "prio": "Priority"}

    # عند طلب العودة إلى عرض الجدول , نمسح اختيار الصف قبل إنشاء الجدول مجدداً.
    if st.session_state.pop("_rev_force_list", False):
        for state_key in list(st.session_state.keys()):
            if str(state_key).startswith("rev_pick_"):
                del st.session_state[state_key]

    filtered = apply_table_controls(
        st, rows, rename, key="work_request_review",
        filters=[
            {"key": "status", "label": "Request Status", "field": "status", "inline": True,
             "width": 1.75, "options": ["Pending Review", "Converted — Follow-up"],
             "default": "Pending Review",
             "format_func": lambda value: (f"{value} ({cnt['pending']})" if value == "Pending Review"
                                           else f"{value} ({cnt['follow']})" if value == "Converted — Follow-up"
                                           else value),
             "predicate": lambda row, value: row.get("status") in (
                 REVIEW_VIEWS["pending"][1] if value == "Pending Review"
                 else REVIEW_VIEWS["follow"][1] if value == "Converted — Follow-up"
                 else REVIEW_VIEWS["all"][1])},
            {"key": "priority", "label": "Priority", "field": "prio"},
            {"key": "requester", "label": "Requesting Department / Entity", "field": "req"},
            {"key": "executor", "label": "Executing Department", "field": "ex"},
        ],
        sort_options=["date_desc", "date_asc", "priority", "doc_asc"],
        default_sort="date_desc",
        search_placeholder="Search request number, requester, equipment, description...",
        show_sort=True,
    )
    if not filtered:
        return

    # تُحفظ حالة اختيار الصف بواسطة Streamlit؛ وجود اختيار سابق يفعّل عرض التفاصيل.
    table_key = f"rev_pick_{len(filtered)}"
    selection_state = st.session_state.get(table_key, {})
    selected_indexes = []
    try:
        selected_indexes = list(selection_state["selection"]["rows"])
    except (KeyError, TypeError, AttributeError):
        try:
            selected_indexes = list(selection_state.selection.rows)
        except (AttributeError, TypeError):
            selected_indexes = []
    selected = filtered[selected_indexes[0]] if selected_indexes and selected_indexes[0] < len(filtered) else None

    def render_request_table():
        df = pd.DataFrame(filtered)
        df = _show_blank(df[[c for c in rename if c in df.columns]].rename(columns=rename))
        st.dataframe(style_priority_df(df), hide_index=True, width="stretch", height=RECORD_BROWSER_TABLE_HEIGHT,
                     on_select="rerun", selection_mode="single-row", key=table_key)

    if selected is None:
        # العرض الأولي: الجدول بكامل عرض الصفحة.
        with st.container(border=True, height=RECORD_BROWSER_PANEL_HEIGHT):
            st.markdown("### Work Request List")
            st.caption(f"Requests in current view: {len(filtered)} — Select a row to view details and actions.")
            render_request_table()
        return

    # بعد اختيار طلب: تصغير الجدول وإظهار التفاصيل بجانبه.
    left, right = st.columns([1, 1], gap="medium")
    with left:
        with st.container(border=True, height=RECORD_BROWSER_PANEL_HEIGHT):
            st.markdown("### Work Request List")
            st.caption(f"Requests: {len(filtered)} — Select another row to change the details.")
            render_request_table()
    with right:
        with st.container(border=True, height=RECORD_BROWSER_PANEL_HEIGHT):
            head, close = st.columns([5, 2])
            head.markdown("### Request Details")
            if close.button("↩ Hide Details", key="rev_hide_details", use_container_width=True):
                st.session_state["_rev_force_list"] = True
                rerun_current_page()

            w = selected
            requester = (
                w.get("requesting_entity")
                or db.dept_label(w.get("requesting_dept"))
                or "—"
            )
            request_status = db.WR_STATUS.get(w.get("status"), w.get("status") or "—")
            info = db.my_items(w["requesting_dept"], only=w["doc_no"])
            stage_no, stage_label = (
                (info[0]["step"], info[0]["stage"])
                if info else db.wr_stage(w)
            )

            jobs, srs = db.wr_children(w["doc_no"])
            tirs = db.tir_children(w["doc_no"])
            pinfo = db.plan_wr_info(w["doc_no"]) if w.get("plan_ref") else None
            history = (
                [item for item in db.equipment_history(w["tag_no"])
                 if item["doc_no"] != w["doc_no"]][:5]
                if w.get("tag_no") else []
            )
            group_rows = (
                db.query(
                    "SELECT group_no, title FROM work_groups WHERE group_no=?",
                    (w.get("group_no"),)
                )
                if w.get("group_no") else []
            )

            # Document Header
            st.markdown("**Document Header**")
            header_cols = st.columns(3)
            header_values = (
                ("Document Number", w.get("doc_no") or "—"),
                ("Issue Date", w.get("doc_date") or "—"),
                ("Document Type", "Work Request"),
            )
            for col, (label, value) in zip(header_cols, header_values):
                with col:
                    st.caption(label)
                    st.markdown(f"**{value}**")

            # Basic Information
            st.markdown("**Basic Information**")
            basic_left, basic_right = st.columns(2)
            with basic_left:
                st.caption("Requesting Department / Entity")
                st.write(requester)
                st.caption("Requested Executing Department")
                st.write(ex_label(w.get("exec_dept")) or "—")
                st.caption("Requested Item")
                st.write(NEED_LABELS.get(w.get("need"), w.get("need") or "—"))
            with basic_right:
                st.caption("Equipment")
                st.write(w.get("equip") or "—")
                st.caption("Priority")
                st.markdown(priority_badge(w.get("priority")), unsafe_allow_html=True)
                st.caption("Cost Center")
                st.write(w.get("cost_center") or "—")
            st.caption("Work Description")
            st.write(w.get("description") or "No description recorded.")

            with st.expander("Full Details", expanded=False):
                _render_my_request_record("Work Request Details", w)

                if pinfo:
                    st.markdown("**Annual Plan Link Details**")
                    plan_details = [
                        ("Plan Item Code", pinfo.get("code")),
                        ("Equipment Type", pinfo.get("eq_type")),
                        ("Plan Type", db.PLAN_TYPES.get(pinfo.get("plan_type"), pinfo.get("plan_type"))),
                        ("Planned Month", (
                            f"{db.MONTHS_EN[pinfo['month'] - 1]} {pinfo['year']}"
                            if pinfo.get("month") and pinfo.get("year") else None
                        )),
                        ("Equipment Tags", ", ".join(pinfo.get("tags") or [])),
                        ("Requested Executing Departments", " + ".join(
                            db.plan_dept_en(x) for x in pinfo.get("depts", [])
                        )),
                        ("Plan Notes", pinfo.get("notes")),
                    ]
                    for start_index in range(0, len(plan_details), 2):
                        cols = st.columns(2)
                        for col, (label, value) in zip(cols, plan_details[start_index:start_index + 2]):
                            with col:
                                st.caption(label)
                                st.write(value if value not in (None, "") else "—")

                if w.get("parent_job"):
                    st.caption("Parent Work Order")
                    st.write(w["parent_job"])
                if w.get("src_tir"):
                    st.caption("Source Inspection Report")
                    st.write(w["src_tir"])
                if w.get("src_jc"):
                    st.caption("Source Job Card")
                    st.write(w["src_jc"])

                if history:
                    st.markdown(f"**Previous Work on Same Equipment ({len(history)})**")
                    show_df(
                        [{"Document No.": item["doc_no"],
                          "Document Type": item.get("kind") or "—",
                          "Date": item.get("doc_date") or "—",
                          "Status": item.get("status_ar") or "—"}
                         for item in history],
                        height=_h(len(history), 180),
                    )

            status_tab, documents_tab, timeline_tab = st.tabs(
                ["Status", "Related Documents", "Activity Timeline"]
            )

            with status_tab:
                st.markdown("**Current Status**")
                status_col, stage_col = st.columns(2)
                with status_col:
                    st.caption("Work Request Status")
                    st.markdown(f"**{request_status}**")
                with stage_col:
                    st.caption("Workflow Stage")
                    st.markdown(f"**{stage_label or '—'}**")
                stepper(stage_no)

                if w.get("status") == "REJECTED":
                    st.error(
                        "Work Request rejected: "
                        + (w.get("reject_reason") or "No rejection reason recorded.")
                    )
                elif db.is_wr_closed(w["doc_no"]):
                    st.success(
                        "Work Request is fully completed, accepted, and closed. "
                        "No further changes or documents can be issued."
                    )

                # Planning Actions — retain the existing role, status and closure rules.
                st.markdown("**Planning Actions**")
                w_closed = db.is_wr_closed(w["doc_no"])
                if w.get("status") == "REJECTED":
                    st.caption("This rejected Work Request is closed and cannot be modified.")
                elif w_closed:
                    st.caption("This Work Request is closed and cannot receive additional documents.")
                else:
                    done_st = w.get("status") in ("CONVERTED", "SERVICE")
                    buttons = st.columns(3)
                    need = w.get("need") or ""
                    if buttons[0].button(
                        "📋 Additional Work Order" if done_st else "📋 Issue Work Order",
                        type="primary" if need in ("", "WO", "BOTH") else "secondary",
                        key=f"mkwo_{w['doc_no']}", use_container_width=True,
                    ):
                        dlg_wo(w)
                    if buttons[1].button(
                        "🚧 Additional Service" if done_st else "🚧 Issue Service Request",
                        type="primary" if need in ("SR", "BOTH") else "secondary",
                        key=f"mksr_{w['doc_no']}", use_container_width=True,
                    ):
                        dlg_sr(wr=w)
                    if buttons[2].button(
                        "🔬 Additional Inspection" if tirs else "🔬 Inspection Request",
                        type="secondary", key=f"mktir_{w['doc_no']}", use_container_width=True,
                    ):
                        dlg_tir(w)

                    if w.get("status") in ("NEW", "STUDY"):
                        review_cols = st.columns(2)
                        if w.get("status") == "NEW" and review_cols[0].button(
                            "🔎 Start Review", key=f"study_{w['doc_no']}",
                            use_container_width=True,
                        ):
                            try:
                                db.wr_review(w["doc_no"], "STUDY", ROLE)
                                rerun_current_page()
                            except ValueError as e:
                                st.error(str(e))
                        if review_cols[1].button(
                            "⛔ Reject Request", key=f"rej_{w['doc_no']}",
                            use_container_width=True,
                        ):
                            dlg_reject(w["doc_no"])

            with documents_tab:
                st.markdown("**Related Documents**")
                displayed = False

                if w.get("group_no"):
                    st.markdown("**Work Groups**")
                    st.write(
                        f"{w['group_no']}"
                        + (f" — {group_rows[0]['title']}" if group_rows else "")
                    )
                    displayed = True

                if w.get("src_jc"):
                    st.markdown("**Source Job Card**")
                    st.write(w["src_jc"])
                    displayed = True
                if w.get("parent_job"):
                    st.markdown("**Parent Work Order**")
                    st.write(w["parent_job"])
                    displayed = True
                if w.get("src_tir"):
                    st.markdown("**Source Inspection Report**")
                    st.write(w["src_tir"])
                    displayed = True

                work_order_rows = [
                    job for job in jobs if job.get("doc_type") == "WO"
                ]
                if work_order_rows:
                    st.markdown("**Work Orders**")
                    show_df(
                        [{"No.": job["doc_no"],
                          "Executing Department": db.dept_en(job.get("exec_dept")),
                          "Status": fmt_status(job.get("status")),
                          "Progress %": job.get("progress") or 0}
                         for job in work_order_rows],
                        height=_h(len(work_order_rows), 220),
                    )
                    displayed = True

                if srs:
                    st.markdown("**Service Requests**")
                    show_df(
                        [{"No.": sr["doc_no"],
                          "Service Type": db.SERVICE_TYPES.get(
                              sr.get("service_type"), sr.get("service_type") or "—"
                          ),
                          "Executing Party": sr.get("executor") or "—",
                          "Status": fmt_status(sr.get("status")),
                          "Progress %": 100 if sr.get("status") == "C"
                          else (sr.get("progress") or 0)}
                         for sr in srs],
                        height=_h(len(srs), 220),
                    )
                    displayed = True

                if tirs:
                    st.markdown("**Inspection Requests**")
                    show_df(
                        [{"No.": tir["doc_no"],
                          "Inspection Types": tir.get("types_ar") or "—",
                          "Status": tir.get("status_ar") or "—",
                          "Workflow Stage": tir.get("stage_ar") or "—",
                          "Required By": tir.get("due_date") or "—"}
                         for tir in tirs],
                        height=_h(len(tirs), 220),
                    )
                    displayed = True

                if not displayed:
                    st.caption("No related documents have been issued for this Work Request.")

            with timeline_tab:
                show_timeline(w["doc_no"])

# الصيانة (M / E / I): Work Orders + Today's Hours
# ----------------------------------------------------------------------------
def page_maint_home():
    g = db.maint_overview(ROLE)
    all_open = sum(len(g[k]) for k in ("new", "ready", "waiting_sr", "in_progress", "awaiting"))
    today_capacity = db.get_daily_labor_capacity(date.today(), ROLE)
    if not today_capacity["has_manpower"]:
        st.warning("Daily manpower has not been entered. Save technician attendance before recording regular TECH hours.")
    else:
        render_kpi_cards(st, [
            ("Available Technician Hours", f'{today_capacity["capacity"]:g} h', "Daily capacity: technicians present × standard hours", "", "hours"),
            ("Consumed Technician Hours", f'{today_capacity["used"]:g} h', "Regular technician hours already recorded", "", "hours"),
            ("Remaining Technician Hours", f'{today_capacity["remaining"]:g} h', "Available capacity not yet used", "", "hours"),
            ("Hours Utilization", f'{(today_capacity["used"] / today_capacity["capacity"] * 100):.1f}%' if today_capacity["capacity"] else "0.0%", "Consumed hours as a share of available capacity", "", "hours"),
        ])
    render_kpi_cards(st, [
        ("Supervisor Hours Limit", f'{today_capacity["supervisor_limit"]:g} h',
         f'{today_capacity["supervisors"]} supervisors × {today_capacity["supervisor_hours_per_day"]:g} h/day', "", "people"),
        ("Consumed Supervisor Hours", f'{today_capacity["supervisor_used"]:g} h',
         "Regular supervisor hours recorded today", "", "hours"),
        ("Remaining Supervisor Hours", f'{today_capacity["supervisor_remaining"]:g} h',
         "Supervisor allowance not yet used", "", "hours"),
    ])
    render_kpi_cards(st, [
        ("Open Work Orders", all_open, "Work orders currently in the maintenance workflow", "", "work"),
        ("Awaiting Inspection / Stock Check", len(g["new"]), "New orders awaiting inspection or material check", "", "clock"),
        ("Ready / In Progress", len(g["ready"]) + len(g["in_progress"]), "Orders ready for or undergoing execution", "blue", "work"),
        ("Awaiting Requester Acceptance", len(g["awaiting"]), "Completed work awaiting requester acceptance", "", "check"),
    ])
    with st.container():
        names = {
            "new": "New (Awaiting Inspection)",
            "ready": "Ready for Execution",
            "waiting_sr": "Awaiting Service",
            "in_progress": "In Progress",
            "awaiting": "Awaiting Requester Acceptance",
        }
        allj = [j for k in names for j in g[k]]
        if not allj:
            st.success("No open Work Orders.")
            return

        rows = []
        for status_key, status_jobs in g.items():
            if status_key not in names:
                continue
            for job in status_jobs:
                row = dict(job)
                row["_home_status"] = status_key
                rows.append(row)
        rows = job_rows(rows)
        for row in rows:
            if row.get("doc_type") == "JC":
                row["progress"] = None

        status_counts = {key: len(g[key]) for key in names}
        maintenance_columns = {
            "doc_no": "No.", "doc_type": "Type", "equip": "Equipment",
            "description": "Description", "stage": "Stage",
        }
        if any(j.get("doc_type") == "WO" for j in rows):
            maintenance_columns["progress"] = "Progress %"
        maintenance_columns["age"] = "Age"
        maintenance_columns["notes"] = "Notes"
        maintenance_columns["priority"] = "Priority"

        filtered_rows = apply_table_controls(
            st, rows, maintenance_columns, key="maintenance_home_work_orders",
            filters=[
                {
                    "key": "status", "label": "Status", "field": "_home_status",
                    "inline": True, "width": 1.8,
                    "options": list(names),
                    "default": "new" if status_counts["new"] else "All",
                    "format_func": lambda value: (
                        f"{names[value]} ({status_counts[value]})" if value in names
                        else f"All ({len(rows)})" if value == "All" else value
                    ),
                },
                {
                    "key": "priority", "label": "Priority", "field": "priority",
                },
                {
                    "key": "doc_type", "label": "Document Type", "field": "doc_type",
                    "options": ["WO", "JC"],
                    "format_func": lambda value: "Work Order" if value == "WO"
                    else "Job Card" if value == "JC" else value,
                },
            ],
            sort_options=["date_desc", "date_asc", "priority", "age_desc",
                          "progress_asc", "doc_asc"],
            default_sort="date_desc",
            date_key="doc_date" if "doc_date" in rows[0] else None,
            search_placeholder="Search number, equipment, description...",
            show_sort=True,
        )
        sel, detail = record_browser(
            filtered_rows, maintenance_columns, "maintenance_home_work_orders",
            title="Work Order List", height=_h(len(filtered_rows), 430),
            progress="Progress %" if "progress" in maintenance_columns else None,
            filter_rows=False, details_expanded=True,
            panel_height=900, table_height=800,
        )
        if sel:
            with detail:
                job = db.get_job(sel["doc_no"])
                if not job:
                    st.warning("The selected record could not be loaded.")
                elif job.get("doc_type") == "WO":
                    _job_readonly(job)
                else:
                    _job_readonly(job)
     
    
# ----------------------------------------------------------------------------
MP_LABELS = {"approved": "Approved", "supervisors": "Available Supervisors",
             "technicians": "Available Technicians", "leave_n": "Leave", "absent": "Absent",
             "sick": "Sick", "in_train": "Internal Training", "ex_train": "External Training",
             "shift_rest": "Shift Rest", "other": "Other", "contract": "Contracts"}


def _num(x):
    return 0.0 if x is None or pd.isna(x) else float(x)


def page_hours(embedded=False):
    if not embedded:
        st.header("Daily Work Hours Entry")
    dept = ROLE if ROLE in MAINT else seg("Department", MAINT, "hrs_dept", db.dept_en)
    # Daily entry is always recorded against the server date; users cannot select another date.
    d = date.today()
    st.caption(f"Work Date: {d.isoformat()} (set automatically)")

    approved_technicians = db.get_department_approved(dept)
    with st.expander("Manpower (Headcount)", expanded=False):
        mp = db.get_manpower(d, dept)
        st.caption(f"Approved Technicians (administrator-controlled): {approved_technicians}")
        with st.form(f"mp_{dept}_{d}"):
            cols = st.columns(6)
            daily_fields = [k for k in db.MANPOWER_FIELDS if k != "approved"]
            vals = {k: cols[i % 6].number_input(MP_LABELS[k], min_value=0, step=1,
                                                value=int(mp.get(k, 0) or 0))
                    for i, k in enumerate(daily_fields)}
            if st.form_submit_button("Save Manpower"):
                try:
                    db.save_manpower(d, dept, actor_dept=ROLE, **vals)
                    st.success("Saved")
                    rerun_current_page()
                except ValueError as e:
                    st.error(str(e))

    capacity = db.get_daily_labor_capacity(d, dept)
    if capacity["has_manpower"]:
        render_kpi_cards(st, [
            ("Technicians Present", capacity["technicians"], "Technicians recorded present for this date", "", "people"),
            ("Regular Hours Capacity", f'{capacity["capacity"]:g} h', "Present technicians × standard daily hours", "", "hours"),
            ("Regular TECH Hours Used", f'{capacity["used"]:g} h', "Regular technician hours recorded", "", "hours"),
            ("Remaining Capacity", f'{capacity["remaining"]:g} h', "Available regular hours remaining", "", "hours"),
        ])
        if capacity["technicians"] < approved_technicians:
            shortage = approved_technicians - capacity["technicians"]
            st.warning(
                f"Available technicians ({capacity['technicians']}) are below the "
                f"approved strength ({approved_technicians}) by {shortage} technician(s)."
            )
    rows = db.daily_report(dept, d)
    st.subheader(f"Jobs — {db.dept_en(dept)} on {d.isoformat()}")
    if not rows:
        st.info("No pending or in-progress jobs for this department on this date. "
                "Issue a Job Card or Work Order first.")
        return
    st.caption("Record daily hours below. Work Order status and progress are editable separately; Job Cards have no status or progress fields.")

    code_of = {v: k for k, v in db.STATUS.items()}
    hcols = ("Workers", "SPV", "TECH", "OV.T", "CONT")
    base = pd.DataFrame([{
        "No.": r["doc_no"], "Type": r["doc_type"], "Equipment": r["equip"],
        "Description": r["description"], "Status": fmt_status(r["status"]),
        "Progress %": int(r["progress"] or 0),
        "Workers": int(r["workers"] or 0), "SPV": float(r["spv"] or 0),
        "TECH": float(r["tech"] or 0), "OV.T": float(r["ot"] or 0),
        "CONT": float(r["cont"] or 0), "Notes": r["remarks"] or ""} for r in rows])
    wo_base = base[base["Type"] == "WO"].drop(columns=["Type"]).reset_index(drop=True)
    jc_base = base[base["Type"] == "JC"][
        ["No.", "Equipment", "Description", *hcols]
    ].reset_index(drop=True)
    hrs = st.column_config.NumberColumn(min_value=0.0, step=0.5, format="%.1f")

    st.subheader("Work Orders")
    if not wo_base.empty:
        wo_edited = st.data_editor(
            wo_base, hide_index=True, width="stretch",
            key=f"hrs_wo_{dept}_{d}_{st.session_state.get('hrs_v', 0)}",
            disabled=["No.", "Equipment", "Description"],
            column_config={
                "Status": st.column_config.SelectboxColumn(options=list(db.STATUS.values()), required=True),
                "Progress %": st.column_config.NumberColumn(min_value=0, max_value=100, step=5),
                "Workers": st.column_config.NumberColumn(min_value=0, step=1),
                "SPV": hrs, "TECH": hrs, "OV.T": hrs, "CONT": hrs,
                "Notes": st.column_config.TextColumn()})
    else:
        wo_edited = wo_base

    st.subheader("Job Cards — Hours Only")
    if not jc_base.empty:
        jc_edited = st.data_editor(
            jc_base, hide_index=True, width="stretch",
            key=f"hrs_jc_{dept}_{d}_{st.session_state.get('hrs_v', 0)}",
            disabled=["No.", "Equipment", "Description"],
            column_config={
                "Workers": st.column_config.NumberColumn(min_value=0, step=1),
                "SPV": hrs, "TECH": hrs, "OV.T": hrs, "CONT": hrs})
    else:
        jc_edited = jc_base

    # Daily labor summary includes both document types.
    edited_hours = pd.concat(
        [wo_edited[list(hcols)], jc_edited[list(hcols)]], ignore_index=True)
    spv_total = _num(edited_hours["SPV"].sum())
    tech_total = _num(edited_hours["TECH"].sum())
    ot_total = _num(edited_hours["OV.T"].sum())
    cont_total = _num(edited_hours["CONT"].sum())
    total = spv_total + tech_total + ot_total + cont_total
    render_kpi_cards(st, [
        ("Supervisor Hours", f"{spv_total:g} h", "Supervisor hours recorded for this date", "", "people"),
        ("Technician Hours", f"{tech_total:g} h", "Technician execution hours recorded", "", "hours"),
        ("Overtime Hours", f"{ot_total:g} h", "Overtime hours recorded", "", "hours"),
        ("Contractor Hours", f"{cont_total:g} h", "Contractor hours recorded", "", "people"),
        ("Total Hours", f"{total:g} h", "Combined hours across all workforce categories", "", "hours"),
    ])
    st.caption(f"Work Orders: {len(wo_edited)} · Job Cards: {len(jc_edited)}")

    if st.button("Save Daily Hours", type="primary", key=f"save_{dept}_{d}"):
        saved, errors, warns = 0, [], []
        for edited, original, is_wo in (
            (wo_edited, wo_base, True), (jc_edited, jc_base, False)
        ):
            for i in range(len(edited)):
                new, old = edited.iloc[i], original.iloc[i]
                job = new["No."]
                try:
                    hours = [_num(new[c]) for c in hcols]
                    if hours != [_num(old[c]) for c in hcols]:
                        db.set_daily_labor(job, d, int(hours[0]), *hours[1:],
                                            actor=_dept_user["display_name"], actor_dept=ROLE)
                        saved += 1
                    if is_wo:
                        if sum(hours[1:]) > 0 and new["Status"] == db.STATUS["P"]:
                            warns.append(f"{job}: Hours were recorded for a job that is still Pending")
                        if (new["Status"] != old["Status"]
                                or int(_num(new["Progress %"])) != int(old["Progress %"])
                                or (new["Notes"] or "") != (old["Notes"] or "")):
                            db.set_job_status(job, code_of[new["Status"]],
                                              int(_num(new["Progress %"])),
                                              new["Notes"] or None, d, actor=ROLE)
                            saved += 1
                except ValueError as e:
                    errors.append(f"{job}: {e}")
        for e in errors:
            st.error(e)
        for w in warns:
            st.warning(w)
        if saved:
            st.session_state["hrs_v"] = st.session_state.get("hrs_v", 0) + 1
        if saved and not errors and not warns:
            st.success("Saved")
            rerun_current_page()
        elif saved and not errors:
            st.success("Saved")
        elif not saved and not errors:
            st.info("No changes to save.")

# ----------------------------------------------------------------------------
# طلب الخدمة SR
# ----------------------------------------------------------------------------
def page_sr():
    st.subheader("Service Requests (SR)")
    st.caption("Service Requests are issued from Work Request Review after the Work Request has been reviewed. "
               "Track their status and record daily work hours and consumed materials here.")
    flt_col, sort_col = st.columns([2, 3], gap="medium")
    flt = flt_col.selectbox("View", ["Open", "All"], index=0, key="sr_flt")
    sr_sort = sort_col.selectbox(
        "Sort by", ["Date (newest first)", "Date (oldest first)", "Request No. (A–Z)"],
        key="sr_sort_order")
    rows = with_equip(db.query(
        "SELECT * FROM service_requests" +
        (" WHERE status!='C' OR accepted_date IS NULL" if flt == "Open" else "")
        + (" ORDER BY doc_date ASC, doc_no ASC" if sr_sort == "Date (oldest first)"
           else " ORDER BY doc_no ASC" if sr_sort == "Request No. (A–Z)"
           else " ORDER BY doc_date DESC, doc_no DESC")))
    for r in rows:
        r["service_ar"] = db.SERVICE_TYPES.get(r["service_type"], r["service_type"])
        r["priority"] = fmt_prio(r.get("priority"))
        r["status_ar"] = ("Awaiting Requester Acceptance"
                          if r["status"] == "C" and not r.get("accepted_date")
                          else fmt_status(r["status"]))
    sel, detail = record_browser(rows, {"doc_no": "No.", "wr_no": "Work Request",
                                        "doc_date": "Date", "service_ar": "Service",
                                        "equip": "Equipment", "description": "Description",
                                        "status_ar": "Status", "progress": "Progress %",
                                        "executor": "Executing Party", "notes": "Notes"},
                                 f"sr_{flt}", title="Service Request List", height=_h(len(rows), 480),
                                 progress="Progress %",
                                 panel_height=1000, table_height=900)
    if sel:
        with detail:
            no = sel["doc_no"]
            closed = sel["status"] == "C"
            accepted = bool(sel.get("accepted_date"))

            # Document Header
            st.markdown("**Document Header**")
            header_cols = st.columns(3)
            header_values = (
                ("Document Number", no),
                ("Issue Date", sel.get("doc_date") or "—"),
                ("Document Type", "Service Request"),
            )
            for col, (label, value) in zip(header_cols, header_values):
                with col:
                    st.caption(label)
                    st.markdown(f"**{value}**")

            # Basic Information
            st.markdown("**Basic Information**")
            basic_left, basic_right = st.columns(2)
            with basic_left:
                st.caption("Service Type")
                st.write(sel.get("service_ar") or "—")
                st.caption("Equipment")
                st.write(sel.get("equip") or "—")
                st.caption("Requesting Department")
                st.write(db.dept_en(sel.get("requesting_dept")) or "—")
            with basic_right:
                st.caption("Executing Party")
                st.write(sel.get("executor") or "—")
                st.caption("Priority")
                st.markdown(priority_badge(sel.get("priority")), unsafe_allow_html=True)
                st.caption("Planned Period")
                st.write(f"{ltr(sel.get('from_date') or '—')} to {ltr(sel.get('to_date') or '—')}")
                st.caption("Estimated Hours")
                st.write(sel.get("est_hours") if sel.get("est_hours") is not None else "—")
            st.caption("Description")
            st.write(sel.get("description") or "—")

            with st.expander("Full Details", expanded=False):
                full_details = [
                    ("Service Request Number", no),
                    ("Issue Date", sel.get("doc_date")),
                    ("Work Request", sel.get("wr_no")),
                    ("Work Order", sel.get("job_no")),
                    ("Annual Plan Item", sel.get("plan_code")),
                    ("Service Type", sel.get("service_ar")),
                    ("Category", db.CATEGORY.get(sel.get("category"), sel.get("category"))
                     if sel.get("category") else None),
                    ("Requesting Department", db.dept_en(sel.get("requesting_dept"))
                     if sel.get("requesting_dept") else None),
                    ("Executing Party", sel.get("executor")),
                    ("Equipment Tag", sel.get("tag_no")),
                    ("Equipment Name", sel.get("equipment_name")),
                    ("Location", sel.get("location")),
                    ("Priority", sel.get("priority")),
                    ("Description", sel.get("description")),
                    ("From Date", sel.get("from_date")),
                    ("To Date", sel.get("to_date")),
                    ("Estimated Hours", sel.get("est_hours")),
                    ("Contact", sel.get("contact")),
                    ("Planning Note", sel.get("planning_note")),
                    ("Status Remarks", sel.get("remarks")),
                    ("Notes", sel.get("notes")),
                    ("Legacy Reference", sel.get("legacy_no")),
                    ("Created At", sel.get("created_at")),
                ]
                for start_index in range(0, len(full_details), 2):
                    cols = st.columns(2)
                    for col, (label, value) in zip(cols, full_details[start_index:start_index + 2]):
                        with col:
                            st.caption(label)
                            st.write(value if value not in (None, "") else "—")

            status_tab, hours_tab, materials_tab, documents_tab, timeline_tab = st.tabs(
                ["Status", "Work Hours", "Inventory & Materials",
                 "Related Documents", "Activity Timeline"]
            )

            with status_tab:
                st.markdown("**Current Status**")
                status_label = (
                    "Awaiting Requester Acceptance"
                    if closed and not accepted else fmt_status(sel.get("status"))
                )
                status_col, progress_col = st.columns(2)
                with status_col:
                    st.caption("Service Request Status")
                    st.markdown(f"**{status_label}**")
                progress_value = max(0, min(100, int(sel.get("progress") or 0)))
                with progress_col:
                    st.caption("Completion")
                    st.markdown(f"**{progress_value}%**")
                st.progress(progress_value / 100)

                if closed and not accepted:
                    st.warning("Service completed — awaiting acceptance by the requesting department.")
                elif closed and accepted:
                    st.success(
                        f"Service accepted by {db.dept_en(sel.get('accepted_by')) or sel.get('accepted_by')} "
                        f"on {sel.get('accepted_date')}."
                    )
                elif not closed:
                    ns = seg("Status", list(db.STATUS), f"srs_{no}",
                             fmt_status, default=sel["status"])
                    progress = st.slider(
                        "Completion Percentage", 0, 99,
                        min(99, int(sel.get("progress") or 0)),
                        key=f"sr_progress_{no}"
                    )
                    reason = st.text_input(
                        "Notes / Reason (required for Pending or completion without hours)",
                        value=sel.get("remarks") or "", key=f"sr_reason_{no}"
                    )
                    if st.button("Update Status and Progress", type="primary", key=f"srb_{no}"):
                        try:
                            db.set_sr_status(no, ns, remarks=reason or None,
                                             actor=ROLE, progress=progress)
                            rerun_current_page()
                        except ValueError as e:
                            st.error(str(e))
                if sel.get("remarks"):
                    st.caption("Recorded Remarks")
                    st.write(sel.get("remarks"))

            with hours_tab:
                if not closed:
                    st.caption("Recording hours for the same date replaces the previous entry.")
                    with st.form(f"srh_{no}", border=False):
                        a_, b_, c_ = st.columns(3)
                        wd = a_.date_input("Work Date", date.today())
                        wk = b_.number_input("Number of Workers", min_value=0, step=1)
                        hr_ = c_.number_input("Total Hours", min_value=0.0, step=0.5)
                        note = st.text_input("Note")
                        if st.form_submit_button("Save Daily Hours", type="primary"):
                            try:
                                db.set_sr_daily_hours(no, wd, wk, hr_, note or None,
                                                       actor=_dept_user["display_name"], actor_dept=ROLE)
                                st.session_state["_flash"] = "Service hours recorded"
                                rerun_current_page()
                            except ValueError as e:
                                st.error(str(e))
                hrs_rows = db.query(
                    "SELECT work_date, workers, hours, note FROM sr_labor_log "
                    "WHERE sr_no=? ORDER BY work_date DESC", (no,)
                )
                if hrs_rows:
                    st.metric("Total Hours", f"{sum(r_['hours'] or 0 for r_ in hrs_rows):g}")
                show_df(hrs_rows, {"work_date": "Date", "workers": "Workers",
                                   "hours": "Hours", "note": "Note"}, 170)

            with materials_tab:
                if not closed:
                    with st.form(f"srm_{no}", border=False):
                        a_, b_, c_ = st.columns([1, 3, 1])
                        stock = a_.text_input("Stock No.")
                        desc = b_.text_input("Description *")
                        unit = c_.text_input("Unit")
                        d_, e_ = st.columns(2)
                        q = d_.number_input("Quantity", min_value=0.0, step=1.0)
                        rt = e_.number_input("Returned", min_value=0.0, step=1.0)
                        if st.form_submit_button("Add Material", type="primary"):
                            try:
                                db.add_sr_material(no, stock, desc, unit, q, rt,
                                                   actor=ROLE)
                                st.session_state["_flash"] = "Material added"
                                rerun_current_page()
                            except ValueError as e:
                                st.error(str(e))
                show_df(
                    db.query("SELECT * FROM sr_materials WHERE sr_no=?", (no,)),
                    {"stock_no": "Stock No.", "description": "Description", "unit": "Unit",
                     "qty": "Quantity", "returned": "Returned"}, 170
                )

            with documents_tab:
                related_documents = [
                    ("Work Requests", sel.get("wr_no")),
                    ("Work Orders", sel.get("job_no")),
                    ("Annual Plan Items", sel.get("plan_code")),
                ]
                displayed = False
                for label, value in related_documents:
                    if value:
                        st.markdown(f"**{label}**")
                        st.write(value)
                        displayed = True
                if not displayed:
                    st.caption("No related documents have been recorded for this Service Request.")

            with timeline_tab:
                show_timeline(no)


def page_daily():
    st.header("Daily Report")
    c1, c2 = st.columns(2)
    dept = ROLE if ROLE in MAINT else seg("Department", MAINT, "dly_dept", db.dept_en)
    d = c2.date_input("Report Date", date.today())

    mp = db.get_manpower(d, dept)
    st.subheader("Manpower (Headcount)")
    st.dataframe(pd.DataFrame([{MP_LABELS[k]: mp.get(k, 0) for k in db.MANPOWER_FIELDS}]),
                 hide_index=True, width="stretch")
    st.caption("Manpower and work hours are entered on the Daily Work Hours page.")

    capacity = db.get_daily_labor_capacity(d, dept)
    st.subheader("Available Daily Work Hours")
    render_kpi_cards(st, [
        ("Technicians Available", f"{capacity['capacity']:g} h", f"{capacity['technicians']} technicians × {capacity['shift_hours']:g} h", "", "people"),
        ("Contractors Available", f"{capacity['contractor_capacity']:g} h", f"{capacity['contractors']} contractors × {capacity['shift_hours']:g} h", "", "people"),
        ("Supervisor Operational Capacity", f"{capacity['supervisor_capacity']:g} h", f"{capacity['supervisors']} supervisors × {capacity['shift_hours']:g} h/shift", "", "people"),
    ])
    st.caption("Supervisor hours are administrative capacity and are not included in technician execution capacity.")

    rows = db.daily_report(dept, d)
    st.subheader(f"Jobs — {db.dept_en(dept)} on {d.isoformat()}")
    view = [dict(r, cat_pm="*" if r["category"] == "PM" else "",
                 cat_cm="*" if r["category"] == "CM" else "",
                 cat_pd="*" if r["category"] == "PD" else "") for r in rows]
    show_df(view, {"doc_no": "W.O & J.C", "equip": "Equipment / Tag", "description": "Description",
                   "status": "Status", "start_date": "Started", "end_date": "End Date",
                   "progress": "Progress %", "spv": "SPV", "tech": "TECH", "ot": "OV.T",
                   "cont": "CONT", "cat_pm": "PM", "cat_cm": "CM", "cat_pd": "PD",
                   "remarks": "Notes"})
    spv_total = sum((r["spv"] or 0) for r in rows)
    tech_total = sum((r["tech"] or 0) for r in rows)
    ot_total = sum((r["ot"] or 0) for r in rows)
    cont_total = sum((r["cont"] or 0) for r in rows)
    total = spv_total + tech_total + ot_total + cont_total
    st.subheader("Consumed Man-Hours Breakdown")
    render_kpi_cards(st, [
        ("Supervisor Limit", f"{capacity['supervisor_limit']:g} h", f"{capacity['supervisors']} supervisors × {capacity['supervisor_hours_per_day']:g} h/day", "", "people"),
        ("Supervisor Used", f"{spv_total:g} h", "Supervisor hours in this daily report", "", "hours"),
        ("Supervisor Remaining", f"{capacity['supervisor_remaining']:g} h", "Supervisor allowance remaining for the selected date", "", "hours"),
        ("Technician Hours", f"{tech_total:g} h", "Technician execution hours in this daily report", "", "hours"),
        ("Overtime Hours", f"{ot_total:g} h", "Overtime hours in this daily report", "", "hours"),
        ("Contractor Hours", f"{cont_total:g} h", "Contractor hours in this daily report", "", "people"),
        ("Total Hours", f"{total:g} h", "Combined man-hours for the selected date", "", "hours"),
    ])
    xlsx = report.build_daily_xlsx(dept, d, rows, mp)
    st.download_button("Download Report (Excel)", xlsx,
                       file_name=f"Daily_Report_{db.dept_en(dept)}_{d.isoformat()}.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                       type="primary")


def page_planning_settings():
    st.subheader("Planning Settings")
    st.caption("Includes the continuous Work Order suspension alert threshold, reporting targets, manpower settings, and Job Card automatic closure.")
    with st.form("planning_settings_form", border=False):
        cur = {x["key"]: x for x in db.settings_all()}
        vals = {k: st.text_input(x["label"], value=str(x["value"]), key=f"planning_set_{k}")
                for k, x in cur.items()}
        if st.form_submit_button("Save Settings", type="primary"):
            errs, n = [], 0
            for k, v in vals.items():
                if v.strip() != str(cur[k]["value"]):
                    try:
                        db.set_setting(k, v, ROLE)
                        n += 1
                    except ValueError as e:
                        errs.append(f"{cur[k]['label']}: {e}")
            for e in errs:
                st.error(e)
            if n and not errs:
                done(f"{n} setting(s) saved")

# ----------------------------------------------------------------------------
# Master Data
# ----------------------------------------------------------------------------
def page_admin_control():
    st.header("Admin Control Panel")

    # Defense in depth: a department account can never open administrator functions,
    # even if an old menu selection or stale session state points to this page.
    if _dept_user or st.session_state.get("department_token"):
        st.error("Access denied. Sign out of the department account before administrator access.")
        return

    token = _admin_session()
    if not token:
        st.caption("Administrator authentication is required.")
        with st.form("admin_login_form"):
            username = st.text_input("Administrator username")
            password = st.text_input("Password", type="password")
            submitted = st.form_submit_button("Sign in", type="primary")
        if submitted:
            token = db.admin_login(username, password)
            if token:
                st.session_state["admin_token"] = token
                rerun_current_page()
            else:
                st.error("Invalid administrator username or password.")
        return

    head = st.columns([7, 2])
    head[0].success("Administrator session is active.")
    if head[1].button("Sign out", key="admin_signout"):
        db.admin_logout(token)
        st.session_state.pop("admin_token", None)
        rerun_current_page()

    _render_department_user_admin(token)
    _render_master_data_admin(token)
    _render_admin_operations(token)


def page_master():
    h = st.columns([8, 2])
    h[0].subheader("Master Data")
    if h[1].button("➕ Add Equipment", type="primary"):
        dlg_equipment()
    t1, t2, t3, t4 = st.tabs(["Equipment", "Approved Departments", "Executing Parties (Service Requests)",
                              "Report Settings"])
    with t1:
        eqs = db.list_equipment()
        for e in eqs:
            e["cls_ar"] = db.EQ_CLASSES.get(e["eq_class"], e["eq_class"]) if e["eq_class"] else ""
            e["dept_ar"] = db.dept_en(e["maint_dept"]) if e["maint_dept"] else ""
        sel, detail = record_browser(eqs, {"tag_no": "Tag No.", "name": "Name", "location": "Location",
                                           "cost_center": "Cost Center", "cls_ar": "Equipment Type",
                                           "dept_ar": "Maintenance Department"},
                                     "eq_tbl", title="Equipment List", height=340,
                                     panel_height=900, table_height=800)
        if sel:
            with detail:
                tag_no = sel.get("tag_no")
                equipment_name = sel.get("name") or "—"
                location = sel.get("location") or "—"
                history = db.equipment_history(tag_no) if tag_no else []

                # Equipment Identification
                st.markdown("**Equipment Identification**")
                identity_cols = st.columns(3)
                for col, label, value in (
                    (identity_cols[0], "Tag Number", tag_no or "—"),
                    (identity_cols[1], "Equipment Name", equipment_name),
                    (identity_cols[2], "Location", location),
                ):
                    col.caption(label)
                    col.markdown(f"**{value}**")

                # Basic Information
                st.markdown("**Basic Information**")
                basic_left, basic_right = st.columns(2)
                with basic_left:
                    st.caption("Equipment Type")
                    st.write(sel.get("cls_ar") or "—")
                    st.caption("Maintenance Department")
                    st.write(sel.get("dept_ar") or "—")
                    st.caption("Operating Department")
                    st.write(db.dept_en(sel.get("op_dept")) if sel.get("op_dept") else "—")
                with basic_right:
                    st.caption("Cost Center")
                    st.write(sel.get("cost_center") or "—")
                    st.caption("Description")
                    st.write(sel.get("description") or "—")

                with st.expander("Full Details", expanded=False):
                    full_details = [
                        ("Equipment ID", sel.get("id")),
                        ("Tag Number", tag_no),
                        ("Equipment Name", sel.get("name")),
                        ("Location", sel.get("location")),
                        ("Cost Center", sel.get("cost_center")),
                        ("Description", sel.get("description")),
                        ("Equipment Type", sel.get("eq_class")),
                        ("Maintenance Department", sel.get("maint_dept")),
                        ("Operating Department", sel.get("op_dept")),
                        ("Operating Hours", sel.get("run_hours")),
                        ("Overhaul Interval", sel.get("overhaul_interval")),
                        ("Last Overhaul Hours", sel.get("last_overhaul_hours")),
                        ("Last Overhaul Date", sel.get("last_overhaul_date")),
                        ("Vibration (mm/s)", sel.get("vibration")),
                        ("Condition", db.CONDITION.get(sel.get("condition"), sel.get("condition"))),
                        ("Readings Date", sel.get("readings_date")),
                    ]
                    for start_index in range(0, len(full_details), 2):
                        cols = st.columns(2)
                        for col, (label, value) in zip(cols, full_details[start_index:start_index + 2]):
                            with col:
                                st.caption(label)
                                st.write(value if value not in (None, "") else "—")

                readings_tab, history_tab = st.tabs(["Technical Readings", "Work History"])

                with readings_tab:
                    st.markdown("**Latest Technical Readings**")
                    reading_cols = st.columns(3)
                    readings = (
                        ("Operating Hours", sel.get("run_hours")),
                        ("Overhaul Interval", sel.get("overhaul_interval")),
                        ("Last Overhaul Hours", sel.get("last_overhaul_hours")),
                        ("Last Overhaul Date", sel.get("last_overhaul_date")),
                        ("Vibration (mm/s)", sel.get("vibration")),
                        ("Equipment Condition", db.CONDITION.get(
                            sel.get("condition"), sel.get("condition")
                        )),
                        ("Readings Date", sel.get("readings_date")),
                    )
                    for index, (label, value) in enumerate(readings):
                        col = reading_cols[index % 3]
                        with col:
                            st.caption(label)
                            st.write(value if value not in (None, "") else "—")

                with history_tab:
                    st.markdown(
                        f"**Work History — {tag_no or equipment_name}**"
                        " — Includes plan items that grouped this equipment with others."
                    )
                    if history:
                        show_df(
                            [dict(item, via="From Plan Item" if item["via_plan"] else "")
                             for item in history],
                            {"kind": "Type", "doc_no": "No.", "doc_date": "Date",
                             "status_ar": "Status", "plan_code": "Plan Code", "via": "Note"},
                            _h(len(history), 300),
                        )
                    elif not tag_no:
                        st.caption(
                            "Work history lookup requires a Tag Number. "
                            "No Tag Number is registered for this equipment."
                        )
                    else:
                        st.caption("No documents recorded for this equipment yet.")
    with t2:
        show_df([{"Code": c, "Name": en, "Name": ar, "Type": k}
                 for c, en, ar, k in db.DEPARTMENTS])
    with t3:
        st.caption("List of parties assigned Service Requests. New parties are automatically added to the end of the "
                   "list when the first Service Request is assigned to them.")
        use = db.executor_usage()
        show_df(use, {"id": "No.", "name": "Executing Party", "total": "Service Requests",
                      "open": "Open"}, _h(len(use), 360))
    with t4:
        st.caption("Targets and limits used by the monthly reports and the Job Card automatic closure time.")
        with st.form("settings_form", border=False):
            cur = {x["key"]: x for x in db.settings_all()}
            vals = {k: st.text_input(x["label"], value=str(x["value"]), key=f"set_{k}") for k, x in cur.items()}
            if st.form_submit_button("Save Settings", type="primary"):
                errs, n = [], 0
                for k, v in vals.items():
                    if v.strip() != str(cur[k]["value"]):
                        try:
                            db.set_setting(k, v, ROLE)
                            n += 1
                        except ValueError as e:
                            errs.append(f"{cur[k]['label']}: {e}")
                for e in errs:
                    st.error(e)
                if n and not errs:
                    done(f"{n} setting(s) saved")


# ----------------------------------------------------------------------------
# Work Groups: Link الطلبات والأوامر وحساب Overall Progress
# ----------------------------------------------------------------------------
KIND_LABELS = {"WG": "Work Group", "WR": "Work Request", "WO": "Work Order", "SR": "Service Request",
           "TIR": "Inspection Request"}


def _wr_label(w):
    """Work Request status: before conversion it reflects the request itself; after conversion it reflects all issued documents."""
    if w["wr_status"] in ("NEW", "STUDY", "REJECTED"):
        return db.WR_STATUS.get(w["wr_status"], w["wr_status"])
    return fmt_status(w["status"])


def hier_rows(works, hours=True):
    """Hierarchical table rows: Work Group ← Work Request(s) ← (Work Order / Service Request / Inspection Request)."""
    flat = []

    def row(pad, kind, key, desc, notes, equip, party, status, prog, mh, st_, en_):
        r = {"No.": pad + key, "Description": desc, "Equipment": equip or "",
             "Department": party, "Status": status, "Progress %": prog,
             "Started": st_ or "—", "End Date": en_ or "—"}
        if hours:
            r["Today's Hours"] = mh
        r["Notes"] = notes or ""
        flat.append(r)

    def wr_rows(w, wpad, cpad):
        party = db.dept_en(w["requesting_dept"]) + (
            f" → {db.dept_en(w['exec_dept'])}" if w["exec_dept"] else "")
        row(wpad, "WR", w["key"], w["title"], w.get("notes"), w["equip"], party, _wr_label(w),
            w["progress"], w["mh_today"], w["start_date"], w["end_date"])
        for c in w["children"]:
            row(cpad, c["kind"], c["doc_no"], c["description"], c.get("notes"), "", c["party"],
                fmt_status(c["status"]), c["progress"], c["mh_today"],
                c["start_date"], c["end_date"])

    for w in works:
        if w["kind"] == "WG":
            row("", "WG", w["key"], w["title"], w.get("notes") or w.get("remarks"), w["equip"],
                db.dept_en(w["requesting_dept"]) if w["requesting_dept"] else "",
                fmt_status(w["status"]), w["progress"], w["mh_today"],
                w["start_date"], w["end_date"])
            for x in w["wrs"]:
                wr_rows(x, "   └ ", "        └ ")
        else:
            wr_rows(w, "", "   └ ")
    return flat


def page_groups():
    h = st.columns([8, 2])
    h[0].subheader("Work Groups (Link Work Requests)")
    if h[1].button("➕ Work Group", type="primary"):
        dlg_group()
    st.caption("A Work Group combines Work Requests related to the same job. Its Work Orders and "
               "Service Requests and Inspections appear under it. Its status and progress are tracked independently: completing one order does not mean "
               "the overall job is complete while other documents remain open.")
    show_closed = st.toggle("Show Closed", key="wg_closed")
    groups = cdb("list_groups", show_closed)
    if not groups:
        st.info("No Work Groups found.")
        return

    rows = [dict(g, depts_s=" + ".join(map(db.dept_en, g["depts"])) or "—",
                 st_ar=fmt_status(g["status"]), n_wr=len(g["wrs"]), n_docs=len(g["docs"]))
            for g in groups]
    sel, detail = record_browser(
        rows,
        {"group_no": "No.", "title": "Work Group", "depts_s": "Departments",
         "st_ar": "Status", "progress": "Overall Progress %", "notes": "Notes"},
        f"wg_{show_closed}", title="Work Group List", height=_h(len(rows), 440),
        progress="Overall Progress %", panel_height=1000, table_height=900,
    )
    if not sel:
        return

    with detail:
        no = sel["group_no"]
        closed = sel.get("status") == "C"
        requester = db.dept_en(sel.get("requesting_dept")) if sel.get("requesting_dept") else "—"
        equipment = db.equipment_label(
            sel.get("tag_no"), sel.get("equipment_name"), sel.get("location")
        ) or "—"
        departments = sel.get("depts_s") or "—"
        wrs = sel.get("wrs") or []
        docs = sel.get("docs") or []

        # Document Header
        st.markdown("**Document Header**")
        header_cols = st.columns(3)
        header_values = (
            ("Document Number", no),
            ("Issue Date", sel.get("doc_date") or "—"),
            ("Document Type", "Work Group"),
        )
        for col, (label, value) in zip(header_cols, header_values):
            with col:
                st.caption(label)
                st.markdown(f"**{value}**")

        # Basic Information
        st.markdown("**Basic Information**")
        basic_left, basic_right = st.columns(2)
        with basic_left:
            st.caption("Work Group Title")
            st.write(sel.get("title") or "—")
            st.caption("Requesting Department")
            st.write(requester)
            st.caption("Equipment")
            st.write(equipment)
        with basic_right:
            st.caption("Executing Departments")
            st.write(departments)
            st.caption("Linked Work Requests")
            st.write(len(wrs))
            st.caption("Issued Documents")
            st.write(len(docs))

        with st.expander("Full Details", expanded=False):
            full_details = [
                ("Work Group Number", no),
                ("Title", sel.get("title")),
                ("Issue Date", sel.get("doc_date")),
                ("Requesting Department", requester),
                ("Equipment Tag", sel.get("tag_no")),
                ("Equipment Name", sel.get("equipment_name")),
                ("Location", sel.get("location")),
                ("Executing Departments", departments),
                ("Work Requests", len(wrs)),
                ("Issued Documents", len(docs)),
                ("Start Date", sel.get("start_date")),
                ("End Date", sel.get("end_date")),
                ("Remarks", sel.get("remarks")),
                ("Notes", sel.get("notes")),
            ]
            for start_index in range(0, len(full_details), 2):
                cols = st.columns(2)
                for col, (label, value) in zip(cols, full_details[start_index:start_index + 2]):
                    with col:
                        st.caption(label)
                        st.write(value if value not in (None, "") else "—")

        status_tab, documents_tab, timeline_tab = st.tabs(
            ["Status", "Related Documents", "Activity Timeline"]
        )

        with status_tab:
            st.markdown("**Current Status**")
            status_col, progress_col = st.columns(2)
            with status_col:
                st.caption("Work Group Status")
                st.markdown(f"**{fmt_status(sel.get('status'))}**")
            with progress_col:
                st.caption("Overall Progress")
                st.markdown(f"**{int(sel.get('progress') or 0)}%**")
            st.progress(
                max(0, min(100, int(sel.get("progress") or 0))) / 100
            )
            st.caption(
                "Status and progress are calculated automatically from all linked Work Requests "
                "and their issued documents. The Work Group is complete only when all required "
                "documents are complete and no Work Request remains under review."
            )
            summary_cols = st.columns(3)
            summary_cols[0].metric("Work Requests", len(wrs))
            summary_cols[1].metric(
                "Work Orders", sum(1 for doc in docs if doc.get("kind") == "WO")
            )
            summary_cols[2].metric(
                "Service Requests", sum(1 for doc in docs if doc.get("kind") == "SR")
            )
            st.caption(
                f"Inspection Requests: {sum(1 for doc in docs if doc.get('kind') == 'TIR')}"
            )
            date_cols = st.columns(2)
            with date_cols[0]:
                st.caption("Start Date")
                st.write(sel.get("start_date") or "—")
            with date_cols[1]:
                st.caption("End Date")
                st.write(sel.get("end_date") or "—")

            if not closed:
                if st.button(
                    "🔗 Link / Unlink Work Requests",
                    type="primary", key=f"lnk_{no}",
                ):
                    dlg_link(no)
            else:
                st.success("Work Group complete — all linked documents are complete.")

        with documents_tab:
            st.markdown("**Work Requests and Their Documents**")
            if wrs:
                group_row = dict(
                    sel, kind="WG", key=no,
                    equip=equipment,
                    mh_today=0,
                )
                hierarchy = hier_rows([group_row], hours=False)
                show_df(
                    hierarchy, None,
                    _h(len(docs) + len(wrs) + 1, 520),
                )
            else:
                st.info("No Work Requests are linked to this Work Group yet.")

            if not closed:
                st.caption(
                    "Use Link / Unlink Work Requests in the Status tab to add or remove "
                    "Work Requests. Their Work Orders, Service Requests and Inspection Requests "
                    "are included automatically."
                )

        with timeline_tab:
            show_timeline(no, 400)


def page_planning_daily():
    h = st.columns([3, 3, 3])
    d = h[0].date_input("Report Date", date.today())
    works = cdb("planning_daily_report", d)
    xlsx = report.build_planning_daily_xlsx(d, works)
    h[2].write("")
    h[2].download_button("⬇️ Download Report (Excel)", xlsx,
                         file_name=f"Planning_Daily_{d.isoformat()}.xlsx",
                         mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                         type="primary")
    st.caption("Work Group (if any) ← Work Request ← Work Orders, Service Requests, and Inspections. "
               "The Work Group has its own status and progress; progress is weighted by estimated duration.")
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
    flat = hier_rows(works)
    st.dataframe(pd.DataFrame(flat), hide_index=True, width="stretch",
                 height=_h(len(flat), 520),
                 column_config={"Progress %": st.column_config.ProgressColumn(
                     min_value=0, max_value=100, format="%d%%")})


# ----------------------------------------------------------------------------
# صفحة التفتيش الفني TIR
# التخطيط: يُصدر طلبات التفتيش / التفتيش: يرفع النتائج وRecommendations
# ----------------------------------------------------------------------------
def _tir_detail(tir, read_only=False):
    """Render the selected Technical Inspection Request using the shared details layout."""
    if not tir:
        st.warning("The selected Inspection Request could not be loaded.")
        return

    no = tir["doc_no"]
    equip_lbl = tir.get("equip") or "—"
    status = tir.get("status")
    data = tir_form.load(tir)

    wr_rows = db.query(
        "SELECT requesting_dept, requesting_entity FROM work_requests WHERE doc_no=?",
        (tir.get("wr_no"),)
    ) if tir.get("wr_no") else []
    requester = "—"
    if wr_rows:
        requester = (
            wr_rows[0].get("requesting_entity")
            or db.dept_en(wr_rows[0].get("requesting_dept"))
            or "—"
        )

    # Document Header
    st.markdown("**Document Header**")
    header_cols = st.columns(3)
    header_values = (
        ("Document Number", no),
        ("Issue Date", tir.get("doc_date") or "—"),
        ("Document Type", "Technical Inspection Request"),
    )
    for col, (label, value) in zip(header_cols, header_values):
        with col:
            st.caption(label)
            st.markdown(f"**{value}**")

    # Basic Information
    st.markdown("**Basic Information**")
    basic_left, basic_right = st.columns(2)
    with basic_left:
        st.caption("Equipment")
        st.write(equip_lbl)
        st.caption("Inspection Types")
        st.write(tir.get("types_ar") or "—")
        st.caption("Requesting Department / Entity")
        st.write(requester)
    with basic_right:
        st.caption("Work Request")
        st.write(tir.get("wr_no") or "—")
        st.caption("Reason for Inspection")
        st.write(db.TIR_REASONS.get(tir.get("reason"), tir.get("reason") or "—"))
        st.caption("Priority")
        st.markdown(
            priority_badge(tir.get("priority")) if tir.get("priority") else "—",
            unsafe_allow_html=True,
        )
        st.caption("Required By")
        st.write(tir.get("due_date") or "—")
    if tir.get("requesting_note"):
        st.caption("Inspection Scope / Planning Note")
        st.write(tir["requesting_note"])

    with st.expander("Full Details", expanded=False):
        full_details = [
            ("Document Number", no),
            ("Issue Date", tir.get("doc_date")),
            ("Work Request", tir.get("wr_no")),
            ("Equipment Tag", tir.get("tag_no")),
            ("Equipment Name", tir.get("equipment_name")),
            ("Location", tir.get("location")),
            ("Inspection Types", tir.get("types_ar")),
            ("Inspection Scope", tir.get("scope_ar")),
            ("Reason", db.TIR_REASONS.get(tir.get("reason"), tir.get("reason"))),
            ("Priority", fmt_prio(tir.get("priority")) if tir.get("priority") else None),
            ("Required By", tir.get("due_date")),
            ("Equipment Status", db.EQUIP_STATES.get(
                tir.get("equip_state"), tir.get("equip_state")
            )),
            ("Planning Note", tir.get("requesting_note")),
            ("Notes", tir.get("notes")),
            ("Study Completed At", tir.get("studied_at")),
            ("Report Submitted At", tir.get("submitted_at")),
            ("Sent to Requester At", tir.get("sent_at")),
            ("Sent By", tir.get("sent_by")),
        ]
        for start_index in range(0, len(full_details), 2):
            cols = st.columns(2)
            for col, (label, value) in zip(cols, full_details[start_index:start_index + 2]):
                with col:
                    st.caption(label)
                    st.write(value if value not in (None, "") else "—")

    status_tab, preparations_tab, report_tab, documents_tab, timeline_tab = st.tabs(
        ["Status", "Preparations", "Inspection Report", "Related Documents", "Activity Timeline"]
    )

    with status_tab:
        st.markdown("**Current Status**")
        status_label = db.TIR_STATUS.get(status, status or "—")
        status_col, stage_col = st.columns(2)
        with status_col:
            st.caption("Inspection Request Status")
            st.markdown(f"**{status_label}**")
        with stage_col:
            st.caption("Workflow Stage")
            st.markdown(f"**{tir.get('stage_ar') or '—'}**")

        if tir.get("sent_at"):
            st.success("Inspection report has been sent to the requesting department.")
        elif status == "C":
            st.info("Inspection report submitted to Planning and awaiting Planning review and dispatch.")
        elif status == "O":
            st.info("Inspection is in progress.")
        else:
            st.info("Inspection Request is awaiting Inspection action.")

        if not read_only and ROLE == "INSP" and status == "P":
            if st.button("▶️ Start Inspection", key=f"tir_start_{no}", type="primary"):
                try:
                    db.set_tir_status(no, "O", actor=ROLE)
                    rerun_current_page()
                except ValueError as e:
                    st.error(str(e))

    with preparations_tab:
        st.markdown("**Preparations Required Before Inspection**")
        if tir.get("studied_at"):
            if tir.get("reqs"):
                show_df(
                    [{"Ref": r["id"], "Requirement": r["kind_ar"],
                      "Details": r["detail"], "Planning Document": r["state_ar"]}
                     for r in tir["reqs"]],
                    height=_h(len(tir["reqs"]), 220),
                )
            else:
                st.caption("None — Inspection confirmed that no preparation is required.")
        elif status == "P":
            st.caption("Inspection has not studied the request yet.")
        else:
            st.caption("No preparation requirements have been recorded.")

        if not read_only and ROLE == "INSP" and status != "C":
            if st.button(
                "🔎 Study Request / Requirements",
                key=f"tir_study_{no}", type="primary",
            ):
                dlg_tir_study(tir)
            if tir.get("stage") in ("STUDY", "ISSUE", "PREP"):
                st.warning(
                    "Preparations are not complete yet — you can still start, "
                    "but check the requirements above."
                )

        if not read_only and ROLE == "PLN":
            open_reqs = [r for r in tir.get("reqs", []) if not r.get("doc_no")]
            if open_reqs and status != "C":
                st.warning(
                    f"{len(open_reqs)} requirement(s) need a Planning document. "
                    "Issue them on the main Work Request and select the requirement in the dialog."
                )
                w = db.query(
                    "SELECT * FROM work_requests WHERE doc_no=?",
                    (tir.get("wr_no"),)
                ) if tir.get("wr_no") else []
                if w:
                    c = st.columns(2)
                    if c[0].button(
                        "📋 Issue Work Order", key=f"tirwo_{no}", use_container_width=True
                    ):
                        dlg_wo(w[0])
                    if c[1].button(
                        "🚧 Issue Service Request", key=f"tirsr_{no}", use_container_width=True
                    ):
                        dlg_sr(wr=w[0])

    with report_tab:
        st.markdown("**Inspection Report**")
        if data:
            tir_form.view_ui(data)
        else:
            st.caption("No inspection report has been saved yet.")

        if tir.get("submitted_at"):
            st.caption(f"Report submitted to Planning: {tir['submitted_at']}")
        if tir.get("sent_at"):
            st.caption(f"Sent to the requesting department: {tir['sent_at']}")

        if not read_only and ROLE == "INSP" and status != "C":
            if st.button(
                "📋 Fill / Submit Report", type="primary", key=f"tir_sub_{no}",
            ):
                dlg_tir_submit(tir)

        if not read_only and ROLE == "PLN" and status == "C" and not tir.get("sent_at"):
            has_rec = tir_form.has_recommendations(data)
            st.info(
                "Review the report above, then send it to the requesting department."
                + (" It contains recommendations: the requester will be able to raise a Work Request."
                   if has_rec else "")
            )
            note = st.text_input("Note to the requester (optional)", key=f"tirsend_note_{no}")
            if st.button(
                "📤 Send to Requesting Department",
                type="primary", key=f"tirsend_{no}",
            ):
                try:
                    db.tir_send(no, ROLE, note, has_rec)
                    done(f"Report {no} sent to the requesting department")
                except ValueError as e:
                    st.error(str(e))

    with documents_tab:
        st.markdown("**Related Documents**")
        if tir.get("wr_no"):
            st.markdown("**Work Requests**")
            st.write(tir["wr_no"])

        linked_nos = list(dict.fromkeys(
            r.get("doc_no") for r in tir.get("reqs", []) if r.get("doc_no")
        ))
        work_orders, service_requests = [], []
        if linked_nos:
            marks = ",".join("?" for _ in linked_nos)
            job_rows = db.query(
                f"SELECT doc_no, doc_type FROM jobs WHERE doc_no IN ({marks})",
                linked_nos,
            )
            sr_rows = db.query(
                f"SELECT doc_no FROM service_requests WHERE doc_no IN ({marks})",
                linked_nos,
            )
            work_orders = [
                r["doc_no"] for r in job_rows if r.get("doc_type") == "WO"
            ]
            service_requests = [r["doc_no"] for r in sr_rows]

        if work_orders:
            st.markdown("**Work Orders**")
            st.write(" · ".join(sorted(work_orders)))
        if service_requests:
            st.markdown("**Service Requests**")
            st.write(" · ".join(sorted(service_requests)))
        if not tir.get("wr_no") and not work_orders and not service_requests:
            st.caption("No related documents have been recorded for this Inspection Request.")
        elif tir.get("wr_no") and not work_orders and not service_requests:
            st.caption("No Work Orders or Service Requests have been issued against its preparation requirements.")

    with timeline_tab:
        show_timeline(no)


def page_tir(read_only=False):
    st.subheader("Technical Inspection")
    if ROLE == "PLN":
        st.caption("Inspection Requests are issued from Work Request Review. Inspection studies each request and sends "
                   "its requirements; Planning issues the documents, then reviews the report and sends it to the requester.")
    role_ = ROLE if ROLE in ("PLN", "INSP") else "PLN"
    rows = db.list_tirs()
    for r in rows:
        r["view"] = db.tir_view(r["stage"], role_)
    cnt = {k: sum(1 for r in rows if r["view"] == k) for k in db.TIR_VIEWS}
    default = "ACT" if cnt["ACT"] else "WAIT"
    flt = st.segmented_control("View", list(db.TIR_VIEWS), default=default, key=f"tir_flt_{ROLE}",
                               format_func=lambda k: f"{db.TIR_VIEWS[k]} ({cnt[k]})",
                               label_visibility="collapsed") or default
    shown = [r for r in rows if r["view"] == flt]
    sel, detail = record_browser(
        shown,
        {"doc_no": "No.", "doc_date": "Date", "wr_no": "Work Request",
         "equip": "Equipment", "types_ar": "Inspection Types", "stage_ar": "Stage",
         "notes": "Notes", "priority": "Priority"},
        f"tir_{flt}", title="Technical Inspection Request List", height=_h(len(shown), 500),
        panel_height=1100, table_height=1000)
    if sel:
        with detail:
            selected_tir = db.get_tir(sel["doc_no"])
            if selected_tir:
                _tir_detail(selected_tir, read_only=read_only)
            else:
                st.warning("The selected Inspection Request could not be loaded.")

    # ----------------------------------------------------------------------------
    # Annual Overhaul & Preventive Maintenance Plan
    # تُعتمد في اجتماع نهاية Year خارج المنظومة , ثم يُنزَّل قالب Excel فارغ لكل قسم إنتاج،
    # يعبّئه التخطيط (معدات × شهور بعلامة X) ويستورده هنا. بعد الاستيراد تُقفل الخطة.
    # ----------------------------------------------------------------------------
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


def _pm_grid_view(year, prod, dept, ptype):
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
    st.caption("🟦 Planned · 📨 Work Request Sent · 📋 Work Order Issued · 🔧 In Progress · ✅ Completed · ⛔ Rejected · "
               "🟥 Overdue, awaiting Planning decision · 🟧 Overdue, retained by Planning decision")
    for i, (tab, et) in enumerate(zip(st.tabs([t or "Other" for t in types]), types)):
        with tab:
            _pm_type_table(year, prod, dept, ptype, et, hdr, i)


def _pm_template_tab():
    st.caption("After plan approval: enter equipment types (up to five per template), "
               "download a template for each Production department, complete it, then upload it through Import Plan. "
               "If there are more than five types, download additional templates.")
    c = st.columns([2, 4, 2])
    year = int(c[0].number_input("Plan Year", min_value=2024, max_value=2100,
                                 value=date.today().year + 1, step=1, key="plt_year"))
    with c[1]:
        prod = seg("Production Department (Operating)", PROD, "plt_prod", db.dept_label)
    part = int(c[2].number_input("Template Number", min_value=1, max_value=9, value=1, step=1,
                                 key="plt_part"))
    known = db.plan_known_types()
    picked = st.multiselect("Previously Used Types (Quick Select)", known, key="plt_known") \
        if known else []
    st.markdown(f"**Equipment Types for this Template** (up to {report.MAX_TYPES}) — "
                "e.g. Pumps, Safety Valves, Control Valves, Electric Motors")
    cols = st.columns(report.MAX_TYPES)
    typed = [cols[i].text_input(f"Type {i + 1}", key=f"plt_t{i}") for i in range(report.MAX_TYPES)]
    names, err = [], None
    for raw in list(picked) + [t for t in typed if t.strip()]:
        try:
            n = report.clean_sheet_name(raw)
        except ValueError as e:
            err = str(e)
            break
        if n.lower() not in (x.lower() for x in names):
            names.append(n)
    if err:
        st.error(err)
    elif not names:
        st.info("Enter at least one equipment type to download the template.")
    elif len(names) > report.MAX_TYPES:
        st.error(f"Each template supports up to {report.MAX_TYPES} types — you selected {len(names)}. "
                 "Put the remaining types in another template.")
    else:
        st.download_button(
            f"⬇️ Download Template ({len(names)} sheets)", report.build_plan_template_xlsx(
                year, prod, names, part),
            file_name=f"Maintenance_Plan_Template_{prod}_{year}_part{part}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            type="primary")
        st.caption("Sheets: " + " | ".join(names))
    st.caption("Each sheet has one row per equipment and plan type: Tag No., Location, Plan Type (Overhaul or PM), "
               "mark X under each executing department (M / E / I), or Other for equipment maintained by external companies "
               "(enter the company name in Notes), mark X in the planned months, then add notes. "
               "The year and Production department are embedded in the template.")


def _pm_import_tab():
    up = st.file_uploader("Plan File (completed template)", type=["xlsx"], key="pli_file")
    if not up:
        st.caption("Upload the completed template to preview it before saving. Upload each template separately; "
                   "uploading one template does not affect other templates in the same plan.")
        return
    try:
        parsed = report.parse_plan_xlsx(up.getvalue())
    except ValueError as e:
        st.error(str(e))
        return
    year, prod = parsed["year"], parsed["prod_dept"]
    if prod not in PROD:
        st.error("The Production department recorded in the template is invalid.")
        return
    types_txt = ", ".join(parsed["sheets"]) or "—"
    st.markdown(f"**Year:** {year}  ·  **Production Department:** {db.dept_label(prod)}  ·  "
                f"**Template No.:** {parsed['part'] or '—'}  ·  **Types:** {types_txt}")
    prev = db.plan_preview(year, prod, parsed["sheets"])
    if parsed["issues"]:
        with st.expander(f"⚠️ {len(parsed['issues'])} file issue(s) (these rows will not be imported)",
                         expanded=True):
            for i in parsed["issues"]:
                st.write("• " + i)
    if not prev:
        st.error("No valid items to import from this file.")
        return
    n = {k: sum(1 for p in prev if p["status"] == k) for k in ("MATCH", "SIMILAR", "NEW")}
    render_kpi_cards(st, [
        ("Rows", len(prev), "Rows validated from the uploaded plan", "", "request"),
        ("Registered Equipment", n["MATCH"], "Rows matched to registered equipment", "", "check"),
        ("Tag Similar to Registered", n["SIMILAR"], "Rows requiring review against similar tags", "gold", "alert"),
        ("New Equipment", n["NEW"], "Rows identified as new equipment", "", "equipment"),
    ])
    links = {}
    sim = [p for p in prev if p["status"] == "SIMILAR"]
    if sim:
        st.markdown("**Tag similar to registered equipment — choose:**")
        for p in sim:
            links[p["key"]] = st.radio(
                f'{p["eq_type"]} — Row {p["row"]}: "{p["tag"]}"',
                ["LINK", "NEW"], horizontal=True, key=f"pli_{p['key']}",
                format_func=lambda x, p=p: (f"Link to registered equipment {p['match_tag']}" if x == "LINK"
                                            else f"Add {p['tag']} as new equipment"))
    for p in prev:
        if p["warn"]:
            st.warning(f"{p['tag']}: {p['warn']}")
    ar = {"MATCH": "Registered", "SIMILAR": "Similar", "NEW": "New"}
    show_df([dict(p, plan_ar=db.PLAN_TYPES[p["ptype"]].split(" (")[0],
                  dep="+".join(p["depts"]), st_ar=ar[p["status"]],
                  mon=", ".join(db.MONTHS_EN[x - 1] for x in p["months"])) for p in prev],
            {"eq_type": "Equipment Type", "row": "Row", "tag": "Tag No", "n_tags": "Item Equipment",
             "location": "Location", "plan_ar": "Plan", "dep": "Executing Party", "mon": "Months",
             "st_ar": "Equipment in System", "notes": "Notes"}, _h(len(prev), 420))
    old = db.plan_header(year, prod)
    if old:
        st.warning(f"A plan for {year} already exists for this department (last imported {old['imported_at']}). This import will replace "
                   "only the items for equipment types in this file that have not yet generated a Work Request. "
                   "Other template types and items with issued requests will remain unchanged.")
    c = st.columns(2)
    when = c[0].date_input("Approval Meeting Date", value=None, key="pli_date")
    minutes = c[1].text_input("Minutes No. (optional)", key="pli_minutes")
    if st.button("✅ Import & Approve Plan", type="primary", key="pli_ok"):
        try:
            res = db.plan_import(year, prod, prev, links, when, minutes or None, actor=ROLE)
            done(f"Plan approved {year} for {db.dept_en(prod)}: {res['items']} item(s) "
                 f"({', '.join(res['types'])})"
                 + (f" and {res['new_equipment']} new equipment" if res["new_equipment"] else ""))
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
        if it["state"] == "SENT":
            state = f"Submitted {it['wr_no']} {db.PM_SYMBOL[it['status']]}"
        elif it["state"] == "OVERDUE":
            state = f"Overdue by {it['late']} month(s)"
        else:
            state = "Due"
        if it.get("rejected_wr"):
            state += f" (rejected {it['rejected_wr']} — resubmit)"
        if it.get("unexec"):
            state += " · 🟧 Retained by Planning decision" if it.get("decision") == "KEPT" \
                else " · 🟥 Overdue — awaiting decision"
        out.append(dict(it, month_ar=f"{db.MONTHS_EN[it['month'] - 1]} {it['year']}",
                        plan_ar=db.PLAN_TYPES[it["plan_type"]].split(" (")[0],
                        tags_s=", ".join(it["tags"]), depts_s=" + ".join(
                            db.plan_dept_en(x) for x in it["depts"]), state_ar=state,
                        loc_s=", ".join(it["locations"])))
    return out


DUE_COLS = {"code": "Item Code", "month_ar": "Month", "eq_type": "Equipment Type", "tags_s": "Equipment",
            "loc_s": "Location", "plan_ar": "Plan", "depts_s": "Executing Party",
            "state_ar": "Status", "reason": "Retention Reason", "notes": "Notes"}


def _pm_due_tab(prod):
    """Production Department: plan items become due on the first day of each month; submit one Work Request per item."""
    st.caption("Annual Plan items due this month (from the first day). Select the items, then submit Work Request(s) "
               "for each item. Planning will then issue the required Work Orders and Service Requests.")
    items = cdb("plan_due_items", prod)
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


def _pm_follow_tab():
    """Planning: monitor items and record decisions for overdue items (retain in the plan with a reason). No documents are issued before a Production request."""
    st.caption("Planning does not issue a Work Order, Service Request, or Inspection until Work Request(s) are received from the Production department "
               "(through Work Request Review). An overdue incomplete item remains in the plan, "
               "and Planning records the reason for retaining it.")
    for p in PROD:
        its = cdb("plan_due_items", p)
        render_kpi_cards(st, [
            (f"{db.dept_en(p)} — Work Request not submitted", sum(1 for i in its if i["state"] in ("DUE", "OVERDUE")), "Due plan items without a submitted work request", "", "request"),
            ("Overdue (month elapsed)", sum(1 for i in its if i["state"] == "OVERDUE"), "Items past their planned month and still incomplete", "", "alert"),
            ("Overdue — Unexecuted", sum(1 for i in its if i["unexec"]), "Items still unexecuted after their planned month", "gold", "alert"),
            ("Request Submitted", sum(1 for i in its if i["state"] == "SENT"), "Plan items with a work request submitted", "", "check"),
        ])
    un = [dict(r, prod_s=db.dept_en(r["prod_dept"])) for r in _due_rows(
        [i for p in PROD for i in cdb("plan_due_items", p) if i["unexec"]])]
    if not un:
        st.success("No overdue items.")
        return
    waiting = sum(1 for r in un if r.get("decision") != "KEPT")
    st.markdown(f"**Overdue Incomplete Items ({len(un)}) — Awaiting Planning Decision:  {waiting}**")
    sel = pick_multi(un, {"prod_s": "Production", **DUE_COLS}, "pmf", _h(len(un), 360))
    with st.form("pmf_form", clear_on_submit=True, border=False):
        reason = st.text_input("Retention Reason (required), e.g. shutdown unavailable, awaiting spare parts...")
        if st.form_submit_button(f"📝 Retain Selected Items with Reason ({len(sel)})", type="primary"):
            if not sel:
                st.error("Select at least one item from the table.")
            elif not reason.strip():
                st.error("Retention reason is required.")
            else:
                errs, ok = [], 0
                for r in sel:
                    try:
                        db.plan_keep(r["code"], reason, ROLE)
                        ok += 1
                    except ValueError as e:
                        errs.append(f"{r['tags_s']}: {e}")
                for e in errs:
                    st.error(e)
                if ok:
                    done(f"Retention reason recorded for {ok} plan item(s)")


def _pm_items_tab(year, prod, dept, ptype):
    """Plan items by code: search by equipment or code to find the item and all its documents."""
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
                 state=((("🟧 " if it["decision"] == "KEPT" else "🟥 ") + "Overdue — ")
                        if it["unexec"] else f"{db.PM_SYMBOL[it['status']]} ")
                       + db.PM_STATUS_AR[it["status"]])
            for it in items]
    sel, detail = record_browser(rows, {"code": "Item Code", "month_ar": "Month", "eq_type": "Equipment Type",
                                        "tags_s": "Equipment", "loc_s": "Location", "plan_ar": "Plan",
                                        "depts_s": "Executing Party", "wr": "Work Request", "state": "Status",
                                        "reason": "Retention Reason", "notes": "Notes"},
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
                    ("Decision", sel.get("decision")),
                    ("Retention Reason", sel.get("reason")),
                    ("Notes", sel.get("notes")),
                ]
                for start in range(0, len(full_details), 2):
                    cols = st.columns(2)
                    for col, (label, value) in zip(cols, full_details[start:start + 2]):
                        with col:
                            st.caption(label)
                            st.write(value if value not in (None, "") else "—")

            status_tab, documents_tab, history_tab = st.tabs(
                ["Status", "Related Documents", "Plan History"]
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
                    st.caption("Planning Decision")
                    st.write(sel.get("decision") or "No retention decision")
                    st.caption("Work Request")
                    st.write(sel.get("wr") if sel.get("wr") != "—" else "Not submitted")
                if sel.get("unexec"):
                    if sel.get("decision") == "KEPT":
                        st.info("This overdue item was retained in the approved plan.")
                    else:
                        st.warning("This item is overdue and is awaiting a Planning retention decision.")
                    if sel.get("reason"):
                        st.markdown("**Retention Reason**")
                        st.write(sel["reason"])
                elif sel.get("status") == "C":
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
                        "Decision": "Retained in Annual Plan",
                        "Reason": event.get("note") or "—",
                    } for event in history]
                    show_df(history_rows, None, _h(len(history_rows), 300))
                else:
                    st.caption("No plan decisions have been recorded for this item.")
    
def page_pm_plan():
    is_pln = ROLE == "PLN"
    st.subheader("Annual Overhaul & Preventive Maintenance Plan")
    c = st.columns([2, 3, 3, 4])
    year = int(c[0].number_input("Year", min_value=2024, max_value=2100,
                                 value=date.today().year, step=1, key="pm_year"))
    if ROLE in PROD:
        prod = ROLE
        c[1].markdown(f"**Production Department:** {db.dept_label(ROLE)}")
    else:
        prod = c[1].segmented_control("Production Department", PROD, default="REF", format_func=db.dept_en,
                                      key="pm_prod") or "REF"
    if ROLE in MAINT:
        dept = ROLE
        c[2].markdown(f"**Maintenance Department:** {db.dept_label(ROLE)}")
    else:
        dept = c[2].segmented_control("Executing Party", MAINT + ["OTH"], default="M",
                                      format_func=db.plan_dept_en, key="pm_dept") or "M"
    ptype = c[3].segmented_control("Plan Type", list(db.PLAN_TYPES), default="OVERHAUL",
                                   format_func=lambda x: db.PLAN_TYPES[x],
                                   key="pm_type") or "OVERHAUL"
    if is_pln:
        t1, t5, t4, t2, t3 = st.tabs(["📅 Annual Schedule", "📋 Items", "📌 Due Items Tracking",
                                      "⬇️ Template", "⬆️ Import Plan"])
        with t1:
            _pm_grid_view(year, prod, dept, ptype)
        with t5:
            _pm_items_tab(year, prod, dept, ptype)
        with t4:
            _pm_follow_tab()
        with t2:
            _pm_template_tab()
        with t3:
            _pm_import_tab()
    elif ROLE in PROD:
        t0, t1, t5 = st.tabs(["📌 Due This Month", "📅 Annual Schedule", "📋 Items"])
        with t0:
            _pm_due_tab(ROLE)
        with t1:
            _pm_grid_view(year, prod, dept, ptype)
        with t5:
            _pm_items_tab(year, prod, dept, ptype)
    else:
        t1, t5 = st.tabs(["📅 Annual Schedule", "📋 Items"])
        with t1:
            _pm_grid_view(year, prod, dept, ptype)
        with t5:
            _pm_items_tab(year, prod, dept, ptype)


# ----------------------------------------------------------------------------
# القوائم حسب الدور (تنقل علوي مباشر)
# ----------------------------------------------------------------------------
@st.cache_data(show_spinner=False, max_entries=48)
def _mrep(dept, y, m, ver, day):
    return monthly.report(dept, y, m)


@st.cache_data(show_spinner=False, max_entries=48)
def _mseries(dept, y, m, ver, day):
    return monthly.index_series(dept, y, m, 6)


def page_monthly():
    st.subheader("Monthly Report")
    today = date.today()
    c = st.columns([2, 2, 6])
    year = int(c[0].number_input("Year", min_value=2024, max_value=2100, value=today.year, step=1, key="mr_year"))
    month = int(c[1].number_input("Month", min_value=1, max_value=12, value=today.month, step=1, key="mr_month"))
    if ROLE == "PLN":
        dept = c[2].segmented_control("Report for", ["PLN"] + MAINT + PROD + ["INSP"], default="PLN",
                                      format_func=db.dept_en, key="mr_dept") or "PLN"
    else:
        dept = ROLE
    ver, day = db.data_version(), today.isoformat()
    rep = _mrep(dept, year, month, ver, day)
    series = _mseries(dept, year, month, ver, day)
    idx = rep["index"]
    st.markdown(f"### {db.dept_en(dept)} — {rep['label']}")
    for n_ in rep["notes"]:
        st.warning(n_)
    # Internal improvement index (never a ranking between departments).
    kpi_col, chart_col = st.columns([2, 5], gap="medium")
    render_kpi_cards(st, [
        ("Improvement Index", "—" if idx["value"] is None else f"{idx['value']:g}",
         "Internal comparison against this department's previous months" +
         (f" · {idx['band']}" if idx["band"] else ""), "", "check"),
    ], columns=1)
    pts = [(lab, v) for lab, v in series if v is not None]
    if len(pts) > 1:
        chart_col.line_chart(pd.DataFrame({"Improvement index": [v for _, v in pts]}, index=[lab for lab, _ in pts]),
                             height=150)
    if idx["components"]:
        df = pd.DataFrame([{"Component": c_["label"], "Result": str(c_["raw"]),
                            "Score": c_["score"], "Weight %": c_["weight"]} for c_ in idx["components"]])
        st.dataframe(_show_blank(df), hide_index=True, width="stretch",
                     column_config={"Score": st.column_config.ProgressColumn(min_value=0, max_value=100,
                                                                            format="%d")})
        if idx["weak"]:
            st.info("Where to improve this month: " + " · ".join(idx["weak"]))
        if idx["missing"]:
            st.caption("Not calculated (no data): " + ", ".join(idx["missing"]))
    for sec in rep["sections"]:
        st.markdown(f"**{sec['title']}**")
        if sec["metrics"]:
            show_df([{"Item": a, "Value": "" if b is None else str(b)} for a, b in sec["metrics"]],
                    height=_h(len(sec["metrics"]), 260))
        if sec["table"]:
            show_df([{c_: ("" if x is None else str(x)) for c_, x in zip(sec["table"]["cols"], r)}
                     for r in sec["table"]["rows"]], height=_h(len(sec["table"]["rows"]), 260))
        if sec.get("note"):
            st.caption(sec["note"])
    st.caption("Improvement index = weighted average of the components above (each scored 0–100); components "
               "without data are left out. It is an internal indicator for improving against the department's own "
               "history — not a ranking. Targets are set by Planning in Master Data › Report Settings.")
    st.download_button("⬇️ Download Report (Excel)", report.build_monthly_xlsx(rep, series),
                       file_name=f"Monthly_{dept}_{year}-{month:02d}.xlsx", key=f"mrx_{dept}_{year}_{month}",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@st.cache_data(show_spinner=False, max_entries=32)
def _badges(role, data_version, day):
    """Cache navigation counts until a database change or a new day."""
    if role in PROD:
        return {"my": db.awaiting_count(role)}
    if role == "PLN":
        return {"review": db.query("SELECT COUNT(*) n FROM work_requests WHERE status='NEW'")[0]["n"],
                "sr": db.query("SELECT COUNT(*) n FROM service_requests WHERE status!='C'")[0]["n"],
                "tir": db.tir_badge("PLN")}
    if role == "INSP":
        return {"tir": db.tir_badge("INSP")}
    return {"home": db.new_wo_count(role), "my": db.awaiting_count(role)}


if ROLE in PROD:
    MENU = [("home", "🏠 Home", page_production_home),
            ("my", "📊 My Requests", page_my_requests),
            ("dash", "📈 Department Dashboard", page_production_dashboard),
            ("pm", "🗓️ Maintenance Plan", page_pm_plan),
            ("monthly", "📅 Monthly Report", page_monthly)]
elif ROLE == "PLN":
    MENU = [("home", "🏠 Home", page_planning_home),
            ("other", "Other", page_other_wr),
            ("review", "🔎 Work Request Review", page_wr_review),
            ("sr", "🚧 Service Requests", page_sr),
            ("track", "🧰 Work Order", page_tracking),
            ("groups", "🧩 Work Groups", page_groups),
            ("pm", "🗓️ Maintenance Plans", page_pm_plan),
            ("tir", "🔬 Technical Inspection", page_tir),
            ("daily", "📄 Daily Report", page_planning_daily),
            ("monthly", "📅 Monthly Report", page_monthly),
            ("settings", "⚙️ Planning Settings", page_planning_settings),
            ("dash", "📈 Overview Dashboard", page_dashboard)]
elif ROLE == "INSP":
    MENU = [("home", "🏠 Home", page_inspection_home),
            ("tir", "🔬 Technical Inspection Reports", page_tir),
            ("dash", "📈 Inspection Dashboard", page_inspection_dashboard),
            ("daily", "📄 Daily Report", page_inspection_daily),
            ("monthly", "📅 Monthly Report", page_monthly)]
else:
    MENU = [("home", "🏠 Work Orders & Today's Hours", page_maint_home),
            ("dash", "📈 Department Dashboard", page_department_dashboard),
            ("track", "🧰 Work Order", page_tracking),
            ("my", "📨 My Requests", page_my_requests),
            ("pm", "🗓️ Maintenance Plan", page_pm_plan),
            ("daily", "📄 Daily Report", page_daily),
            ("monthly", "📅 Monthly Report", page_monthly)]

# Administrator functions are available only from the dedicated administrator sign-in screen.
# Never expose the administrator page in a department user's navigation menu.

_badge_version = db.data_version()
_APP_DAY = date.today().isoformat()
_badge = _badges(ROLE, _badge_version, _APP_DAY)
# Deadline-based badge helpers may write to the database; read the final version
# after calculating them so page caches use the latest committed state.
_APP_DATA_VERSION = db.data_version()
_choice = render_navigation(st, ROLE, MENU, _badge)

_msg = st.session_state.pop("_flash", None)
if _msg:
    st.toast(_msg, icon="✅")

{k: f for k, _, f in MENU}[_choice]()

# Shared footer rendered after the active page on every department screen.
st.markdown(
    '<div class="lerco-dashboard-footer"><div class="lerco-footer-meta">'
    '<span>LIBYAN EMIRATI REFINING COMPANY</span>'
    '<span class="lerco-footer-credit">Designed &amp; Developed by ABDALATE ELZWEY</span>'
    '</div></div>',
    unsafe_allow_html=True,
)
