"""Shared LERCO CMMS visual system and page-specific styles."""

GLOBAL_CSS = """<style>
html, body, [data-testid="stAppViewContainer"], .stMarkdown, label,
.stTextInput, .stTextArea, .stSelectbox, [data-testid="stDialog"] {
    direction: ltr; text-align: left;
    font-family: "Segoe UI", Tahoma, Arial, sans-serif;
    font-size: 16px;
    color: #263b31;
}
/* No sidebar: tables use the full screen width. */
[data-testid="stSidebar"], [data-testid="collapsedControl"],
[data-testid="stSidebarCollapsedControl"], header[data-testid="stHeader"] { display: none !important; }
.block-container { padding: .5rem 1.2rem .3rem 1.2rem !important; max-width: 100% !important; }
div[data-testid="stVerticalBlock"] { gap: .5rem; }
h1, h2, h3, h4 { padding: .1rem 0 !important; margin: 0 !important; }
[data-testid="stMetricValue"] { font-size: 1.35rem; }
[data-testid="stDataFrame"], [data-testid="stMetric"] { direction: ltr; }
.stButton button, .stDownloadButton button { font-weight: 600; }
code { direction: ltr; unicode-bidi: isolate; }
.stepper { display:flex; gap:6px; margin:4px 0 8px 0; }
.stp { flex:1; text-align:center; padding:4px 2px; border-radius:8px; font-size:.75rem; background:rgba(128,128,128,.15); }
.stp b { display:block; font-size:.95rem; }
.stp.done { background:rgba(40,167,69,.30); }
.stp.cur { background:#0d6efd; color:#fff; }
/* Segmented controls: consistent button radius across wrapped rows. */
div[data-testid="stButtonGroup"] { gap: 4px !important; }
div[data-testid="stButtonGroup"] button,
button[data-testid^="stBaseButton-segmented_control"] {
    border-radius: .5rem !important; margin: 0 !important; }

/* Application header and navigation */
.lerco-header-company { font-size:1.15rem; font-weight:850; color:#455338; line-height:1.48; text-align:left; }
.lerco-header-en { font-size:.88rem; font-weight:750; letter-spacing:.02em; color:#6B5734; margin-top:5px; text-align:left; }
.lerco-header-sub { color:#455338; font-size:.88rem; font-weight:600; margin-top:6px; text-align:left; }
.lerco-header-dept { text-align:center; color:#455338; font-size:1.42rem; font-weight:850; line-height:1.3; }
.lerco-header-user { text-align:center; color:#455338; font-size:1rem; font-weight:800; margin-top:8px; }
.lerco-header-brand { display:flex; align-items:center; gap:14px; min-width:0; }
.lerco-header-logo { flex:0 0 auto; }
.lerco-header-company-wrap { flex:1 1 auto; min-width:0; padding:4px 8px; }
.st-key-lerco_header {
    position:relative !important; overflow:hidden !important;
    background:
        radial-gradient(ellipse 42% 175% at 96% 138%, rgba(143,190,50,.72) 0 34%, transparent 34.7%),
        radial-gradient(ellipse 37% 150% at 82% 142%, rgba(166,204,58,.48) 0 35%, transparent 35.7%),
        radial-gradient(ellipse 29% 130% at 70% 145%, rgba(198,219,145,.52) 0 36%, transparent 36.7%),
        linear-gradient(105deg,#C6DB91 0%,#D5E5A8 52%,#BED687 100%) !important;
    border:1px solid #a9c879 !important;
    border-radius:16px !important;
    box-shadow:0 7px 20px rgba(88,125,42,.12) !important;
    padding:14px 18px !important;
}
.st-key-lerco_header [data-testid="stHorizontalBlock"] { align-items:center !important; }
.st-key-department_signout button {
    width:50px !important; height:50px !important; min-height:50px !important;
    padding:0 !important; border-radius:50% !important; overflow:hidden !important;
    background:#8AB851 !important; color:#455338 !important;
    border:1px solid #789f43 !important; gap:0 !important;
    display:flex !important; align-items:center !important; justify-content:center !important;
}
.st-key-department_signout button [data-testid="stMarkdownContainer"] { display:none !important; }
.st-key-department_signout button [data-testid="stIconMaterial"],
.st-key-department_signout button .material-symbols-rounded {
    color:#455338 !important; -webkit-text-fill-color:#455338 !important;
    font-size:1.55rem !important; margin:0 !important;
}
.st-key-department_signout button:hover { background:#9CC945 !important; border-color:#789f43 !important; }
/* Login form uses the same LERCO green as the authenticated workspace. */
.st-key-unified_login_type button[aria-pressed="true"] {
    background:#8AB851 !important; color:#455338 !important;
    border:1.5px solid #789f43 !important; box-shadow:inset 0 0 0 1px rgba(69,83,56,.08) !important;
}
[data-testid="stFormSubmitButton"] button[kind="primary"],
[data-testid="stForm"] button[kind="primary"] {
    background:#8AB851 !important; color:#455338 !important; border-color:#789f43 !important; font-weight:800 !important;
}
[data-testid="stFormSubmitButton"] button[kind="primary"]:hover,
[data-testid="stForm"] button[kind="primary"]:hover {
    background:#9CC945 !important; border-color:#789f43 !important; color:#455338 !important;
}
.lerco-nav-caption { color:#597366; font-size:.76rem; font-weight:850; letter-spacing:.09em;
    text-transform:uppercase; margin:8px 0 5px 2px; }
.st-key-lerco_navigation { padding:12px 12px !important; border:1px solid #c3d4b5 !important;
    border-radius:17px !important; background:#F4F7E8 !important;
    box-shadow:0 5px 16px rgba(23,65,43,.06) !important; }
.st-key-lerco_navigation [data-testid="stHorizontalBlock"] { align-items:stretch !important; gap:7px !important; }
.st-key-lerco_navigation .stButton button,
.st-key-lerco_navigation [data-testid="stPopover"] > button {
    min-height:66px !important; height:66px !important; padding:8px 7px !important;
    border-radius:13px !important; border:1px solid #cbd8c2 !important;
    background:#fff !important; color:#455338 !important;
    font-size:.88rem !important; font-weight:750 !important;
    white-space:normal !important; line-height:1.18 !important;
    box-shadow:0 3px 9px rgba(24,68,46,.055) !important;
}
.st-key-lerco_navigation .stButton button[kind="primary"] {
    background:#8AB851 !important; color:#455338 !important;
    border:1.5px solid #789f43 !important;
    box-shadow:0 5px 12px rgba(96,125,57,.16) !important;
}
.st-key-lerco_navigation .stButton button [data-testid="stIconMaterial"],
.st-key-lerco_navigation .stButton button .material-symbols-rounded,
.st-key-lerco_navigation [data-testid="stPopover"] > button [data-testid="stIconMaterial"],
.st-key-lerco_navigation [data-testid="stPopover"] > button .material-symbols-rounded {
    font-size:1.2rem !important; vertical-align:middle !important;
}
.st-key-lerco_navigation .stButton button:hover,
.st-key-lerco_navigation [data-testid="stPopover"] > button:hover {
    background:#e8f0dd !important; border-color:#9CC945 !important; color:#455338 !important;
}
.st-key-lerco_navigation [data-testid="stPopoverBody"] { border:1px solid #cbdcd1 !important; border-radius:10px !important; }

/* LERCO corporate identity */
:root {
    --lerco-green: #8FBE32;
    --lerco-green-dark: #24452B;
    --lerco-lime: #A6CC3A;
    --lerco-yellow: #DEE244;
    --lerco-brown: #6B5734;
}
[data-testid="stAppViewContainer"] { background:#DDE8B8 !important; }
.block-container { max-width:1120px; padding-top:1.2rem; }
.login-top-space { height:clamp(24px, 7vh, 76px); }
div[data-testid="stVerticalBlockBorderWrapper"] { border-radius:14px !important; border:1px solid #b5c5bc !important; background:#fff !important; box-shadow:0 14px 36px rgba(18,65,43,.08) !important; }
[data-testid="stForm"] { box-shadow:0 12px 32px rgba(8,75,47,.10); }
.lerco-brand-ar { font-size:1.28rem; font-weight:800; color:var(--lerco-green-dark); line-height:1.45; }
.lerco-brand-en { font-size:.91rem; font-weight:750; letter-spacing:.075em; color:var(--lerco-brown); }
.lerco-brand-sub { font-size:.78rem; color:#46564d; margin-top:2px; }
.lerco-section {
    border-bottom:2px solid rgba(22,131,74,.18); padding-bottom:8px; margin:8px 0 14px 0;
}
div[data-testid="stForm"] {
    border:1px solid #8aa99a; border-radius:12px; padding:18px;
    background:rgba(255,255,255,.94);
}
[data-testid="stTextInput"] input, [data-testid="stTextArea"] textarea,
[data-testid="stSelectbox"] div[data-baseweb="select"] > div {
    background:#fff !important; border:1.5px solid #82998d !important;
    color:#17251d !important; border-radius:7px !important;
}
[data-testid="stTextInput"] input:focus, [data-testid="stTextArea"] textarea:focus {
    border-color:#8AB851 !important; box-shadow:0 0 0 2px rgba(138,184,81,.22) !important;
}
[data-testid="stTextInput"] label, [data-testid="stForm"] label {
    color:#26382e !important; font-weight:600 !important;
}
.stButton button[kind="primary"], .stFormSubmitButton button[kind="primary"] {
    background:var(--lerco-green) !important; color:var(--lerco-green-dark) !important;
    border-color:#789f43 !important; font-weight:800 !important;
}
.stButton button[kind="primary"]:hover, .stFormSubmitButton button[kind="primary"]:hover {
    background:var(--lerco-lime) !important; color:var(--lerco-green-dark) !important;
    border-color:#789f43 !important;
}
</style>"""


def apply_global_theme(st):
    """Inject shared LERCO application styles once at startup."""
    st.markdown(f"<style>{GLOBAL_CSS}</style>", unsafe_allow_html=True)


PLANNING_CSS = """    [data-testid="stAppViewContainer"] { background:#DDE8B8 !important; }
    .block-container { background:transparent !important; padding-top:1.1rem; }
    .planning-section-label {
        display:flex; align-items:center; gap:9px;
        color:#455338; font-size:1rem; font-weight:850;
        letter-spacing:.02em; text-transform:uppercase; margin:12px 0 8px;
    }
    .planning-section-label:before {
        content:""; width:5px; height:19px; flex:0 0 5px;
        background:#9CC945; border-radius:4px;
    }
    .planning-kpi {
        display:flex; align-items:center; gap:13px; min-height:104px;
        padding:13px 15px; border-radius:15px; background:#fff;
        border:1px solid #d0ddc4; border-top:5px solid #8AB851;
        box-shadow:0 4px 12px rgba(25,68,47,.07);
    }
    .planning-kpi.gold { border-top-color:#E2E444; }
    .planning-kpi.blue { border-top-color:#9CC945; }
    .planning-kpi.olive { border-top-color:#9CC945; }
    .planning-kpi-icon {
        width:48px; height:48px; flex:0 0 48px; border-radius:50%;
        display:flex; align-items:center; justify-content:center;
        background:#eaf2df; color:#455338;
    }
    .planning-kpi.gold .planning-kpi-icon { background:#f8f6d8; color:#6b7040; }
    .planning-kpi.blue .planning-kpi-icon { background:#e8f0d9; color:#455338; }
    .planning-kpi.olive .planning-kpi-icon { background:#e8f0d9; color:#455338; }
    .planning-kpi-icon svg { width:25px; height:25px; display:block; }
    .planning-kpi-content { min-width:0; }
    .planning-kpi-label { color:#244a38; font-size:.86rem; font-weight:800; line-height:1.2; }
    .planning-kpi-value { color:#455338; font-size:1.85rem; font-weight:900; line-height:1.05; margin:3px 0; }
    .planning-kpi-note { color:#52675b; font-size:.78rem; line-height:1.25; }
    .planning-queue-heading {
        display:flex; align-items:center; gap:10px; margin:14px 0 4px;
        color:#244a38; font-size:1.12rem; font-weight:900;
    }
    .planning-queue-note { color:#596b56; font-size:.84rem; margin:0 0 7px; }
    .st-key-planning_priority_filter [data-testid="stSegmentedControl"] button {
        min-height:40px !important; border-radius:10px !important;
        font-weight:800 !important; border:1px solid #cbd8c2 !important;
    }
    .lerco-dashboard-footer {
        position:relative; overflow:hidden; margin-top:16px;
        min-height:100px; border-top:1px solid #a9c879;
        background:linear-gradient(180deg,#EAF3C9 0%,#DCEBAA 100%);
        border-radius:0 0 12px 12px;
    }
    .lerco-footer-art { display:block; width:100%; height:88px; }
    .lerco-footer-meta {
        display:flex; justify-content:space-between; align-items:center;
        gap:12px; padding:6px 10px 10px; color:#24452B;
        font-size:.82rem; font-weight:750;
    }
    .lerco-footer-meta strong { color:#6B9C2B; font-size:1rem; margin-right:5px; }
    div[data-testid="stDataFrame"] { border:1px solid #b7ce8d; border-radius:10px; }"""


def apply_planning_theme(st):
    """Inject the page-scoped Planning stylesheet."""
    st.markdown(f"<style>{PLANNING_CSS}</style>", unsafe_allow_html=True)
