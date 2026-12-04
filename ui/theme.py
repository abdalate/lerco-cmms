"""Shared LERCO CMMS visual system and page-specific styles."""

CHART_PALETTE = ["#24452B", "#8AB851", "#4E7A3E", "#D97706", "#A6CC3A", "#65745B"]

GLOBAL_CSS = """<style>
:root {
  --lerco-leaf:#8AB851; --lerco-lime:#A6CC3A; --lerco-yellow:#DEE244;
  --lerco-olive:#455338; --lerco-deep:#24452B; --lerco-canvas:#D9DDAF;
  --lerco-frame:#C6DB91;
}
html, body, [data-testid="stAppViewContainer"], .stMarkdown, label,
.stTextInput, .stTextArea, .stSelectbox, [data-testid="stDialog"] {
  direction:ltr; text-align:left; font-family:"Segoe UI",Tahoma,Arial,sans-serif;
  color:#263b31; font-size:16px;
}
[data-testid="stAppViewContainer"], [data-testid="stMain"], [data-testid="stMainBlockContainer"] { background:var(--lerco-canvas)!important; }
[data-testid="stSidebar"], [data-testid="collapsedControl"],
[data-testid="stSidebarCollapsedControl"], header[data-testid="stHeader"] {
  display:none!important;
}
.block-container {
  max-width:100%!important; padding:1rem 1.5rem .7rem!important;
}
div[data-testid="stVerticalBlock"] { gap:.65rem; }
/* Consistent breathing room after every page and section heading. */
div[data-testid="stElementContainer"]:has(h1,h2,h3,h4,[data-testid="stSubheader"],.planning-page-title,.planning-section-label) {
  margin-bottom:14px!important;
}
[data-testid="stMarkdownContainer"] h1,
[data-testid="stMarkdownContainer"] h2,
[data-testid="stMarkdownContainer"] h3,
[data-testid="stMarkdownContainer"] h4,
[data-testid="stSubheader"],
.planning-page-title,
.planning-section-label {
  display:block!important;
  box-sizing:border-box!important;
  padding-top:3px!important;
  padding-bottom:9px!important;
  line-height:1.3!important;
}
h1,h2,h3,h4 { padding:.1rem 0!important; margin:0!important; color:var(--lerco-deep); line-height:1.22!important; }
h1 { font-size:1.55rem!important; font-weight:850!important; }
h2 { font-size:1.38rem!important; font-weight:820!important; }
h3 { font-size:1.18rem!important; font-weight:800!important; }
h4 { font-size:1.04rem!important; font-weight:780!important; }
@media (max-width: 1200px) {
  h1 { font-size:1.48rem!important; }
  h2 { font-size:1.32rem!important; }
  h3 { font-size:1.14rem!important; }
  h4 { font-size:1.02rem!important; }
}
[data-testid="stMetricValue"] { font-size:1.35rem; }
[data-testid="stDataFrame"] { direction:ltr; }
/* Shared LERCO table frame — applied to read-only and editable grids */
[data-testid="stDataFrame"], [data-testid="stDataEditor"] {
  direction:ltr!important;
  border:1px solid #C6DB91!important;
  border-radius:12px!important;
  overflow:hidden!important;
  background:#FFFFFF!important;
  box-shadow:0 3px 10px rgba(36,69,43,.07)!important;
}
[data-testid="stDataFrame"] > div,
[data-testid="stDataEditor"] > div {
  border-radius:11px!important;
}
[data-testid="stDataFrame"] [role="grid"],
[data-testid="stDataEditor"] [role="grid"] {
  background:#FFFFFF!important;
}
[data-testid="stDataFrame"] [role="columnheader"],
[data-testid="stDataEditor"] [role="columnheader"] {
  background:#F1F6E7!important;
  color:#24452B!important;
  font-weight:800!important;
}
[data-testid="stDataFrame"] [role="row"]:hover,
[data-testid="stDataEditor"] [role="row"]:hover {
  background:#F7FAF1!important;
}

.stButton button,.stDownloadButton button { font-weight:700; }
code { direction:ltr; unicode-bidi:isolate; }
.stepper { display:flex; gap:6px; margin:4px 0 8px; }
.stp { flex:1; text-align:center; padding:4px 2px; border-radius:8px;
  font-size:.75rem; background:rgba(128,128,128,.15); }
.stp b { display:block; font-size:.95rem; }
.stp.done { background:rgba(40,167,69,.30); }
.stp.cur { background:var(--lerco-leaf); color:var(--lerco-deep); }
div[data-testid="stButtonGroup"] { gap:5px!important; }
div[data-testid="stButtonGroup"] button,
button[data-testid^="stBaseButton-segmented_control"] {
  border-radius:10px!important; margin:0!important;
}
/* LERCO corporate header */
.lerco-header-company { font-size:1.42rem; font-weight:900; color:#24452B;
  line-height:1.35; text-align:left; }
.lerco-header-en { font-size:1.02rem; font-weight:850; letter-spacing:.035em;
  color:#53663C; margin-top:5px; text-align:left; }
.lerco-header-sub { color:#455338; font-size:.88rem; font-weight:800;
  letter-spacing:.055em; margin-top:5px; text-align:left; }
.lerco-header-dept-box {
  display:inline-flex; flex-direction:column; align-items:center; justify-content:center;
  width:100%; box-sizing:border-box; padding:8px 14px; border-radius:12px;
  background:rgba(255,255,255,.58); border:1px solid rgba(138,184,81,.36);
}
.lerco-header-dept { text-align:center; color:#24452B; font-size:1.55rem;
  font-weight:900; line-height:1.25; }
.lerco-header-user { text-align:center; color:#455338; font-size:1.02rem;
  font-weight:850; margin-top:9px; }
.lerco-header-brand { display:flex; align-items:center; gap:14px; min-width:0; }
.lerco-header-logo { flex:0 0 auto; }
.lerco-header-company-wrap { flex:1 1 auto; min-width:0; padding:4px 8px; }
.st-key-lerco_header {
  position:relative!important; overflow:hidden!important;
  background:
    radial-gradient(ellipse 44% 175% at 96% 138%,rgba(143,190,50,.68) 0 34%,transparent 34.7%),
    radial-gradient(ellipse 38% 150% at 82% 142%,rgba(166,204,58,.46) 0 35%,transparent 35.7%),
    radial-gradient(ellipse 30% 130% at 70% 145%,rgba(234,243,201,.58) 0 36%,transparent 36.7%),
    linear-gradient(105deg,#C6DB91 0%,#D5E5A8 53%,#BED687 100%)!important;
  border:1px solid #a9c879!important; border-radius:18px!important;
  box-shadow:0 7px 22px rgba(88,125,42,.13)!important;
  padding:16px 22px!important; margin-bottom:9px!important;
}
.st-key-lerco_header [data-testid="stHorizontalBlock"] { align-items:center!important; }
.st-key-department_signout button {
  width:48px!important; height:48px!important; min-height:48px!important;
  padding:0!important; border-radius:50%!important; overflow:hidden!important;
  background:#8AB851!important; color:#24452B!important;
  border:1px solid #789f43!important; display:flex!important;
  align-items:center!important; justify-content:center!important;
}
.st-key-department_signout button [data-testid="stMarkdownContainer"] { display:none!important; }
.st-key-department_signout button [data-testid="stIconMaterial"],
.st-key-department_signout button .material-symbols-rounded {
  color:#24452B!important; -webkit-text-fill-color:#24452B!important;
  font-size:1.55rem!important; margin:0!important;
}
.st-key-department_signout button:hover { background:#A6CC3A!important; }
/* Login */
.login-top-space { height:clamp(24px,7vh,76px); }
.lerco-brand-ar { font-size:1.28rem; font-weight:850; color:#24452B; line-height:1.45; }
.lerco-brand-en { font-size:.91rem; font-weight:800; letter-spacing:.075em; color:#6B5734; }
.lerco-brand-sub { font-size:.78rem; color:#46564d; margin-top:2px; }
div[data-testid="stVerticalBlockBorderWrapper"] {
  border-radius:15px!important; border:1px solid #b5c5a1!important;
  background:#fff!important; box-shadow:0 10px 28px rgba(36,69,43,.07)!important;
}
div[data-testid="stForm"] {
  border:1px solid #a9c879; border-radius:13px; padding:18px;
  background:rgba(255,255,255,.96);
}
[data-testid="stTextInput"] input,[data-testid="stTextArea"] textarea,
[data-testid="stSelectbox"] div[data-baseweb="select"]>div {
  background:#fff!important; border:1.5px solid #9aaa80!important;
  color:#17251d!important; border-radius:8px!important;
}
[data-testid="stTextInput"] input:focus,[data-testid="stTextArea"] textarea:focus {
  border-color:#8AB851!important; box-shadow:0 0 0 2px rgba(138,184,81,.22)!important;
}
[data-testid="stTextInput"] label,[data-testid="stForm"] label {
  color:#26382e!important; font-weight:650!important;
}
.stButton button[kind="primary"],[data-testid="stFormSubmitButton"] button[kind="primary"] {
  background:#8AB851!important; color:#24452B!important;
  border:1px solid #789f43!important; font-weight:850!important;
}
.stButton button[kind="primary"]:hover,[data-testid="stFormSubmitButton"] button[kind="primary"]:hover {
  background:#A6CC3A!important; color:#24452B!important;
}
/* Navigation: balanced two-row workspace grid */
.lerco-nav-caption { color:#597366; font-size:.74rem; font-weight:850;
  letter-spacing:.10em; text-transform:uppercase; margin:8px 0 6px 2px; }
.st-key-lerco_navigation {
  padding:10px 12px!important; border:1px solid #c3d4b5!important;
  border-radius:15px!important; background:#F7F9EF!important;
  box-shadow:0 4px 13px rgba(23,65,43,.06)!important; margin-bottom:12px!important;
}
.st-key-lerco_navigation [data-testid="stHorizontalBlock"] {
  align-items:stretch!important; gap:9px!important; margin-bottom:7px!important;
}
.st-key-lerco_navigation [data-testid="stHorizontalBlock"]:last-child {
  margin-bottom:0!important;
}
.st-key-lerco_navigation .stButton button {
  min-height:48px!important; height:auto!important; padding:9px 7px!important;
  border-radius:10px!important; border:1px solid #d1dbc8!important;
  background:#fff!important; color:#455338!important; font-size:.84rem!important;
  font-weight:750!important; white-space:normal!important; line-height:1.22!important;
  box-shadow:0 2px 6px rgba(24,68,46,.045)!important;
}
.st-key-lerco_navigation .stButton button [data-testid="stIconMaterial"],
.st-key-lerco_navigation .stButton button .material-symbols-rounded {
  width:29px!important; height:29px!important; min-width:29px!important;
  display:inline-flex!important; align-items:center!important;
  justify-content:center!important; border-radius:50%!important;
  background:#EAF3D8!important; color:#455338!important;
  font-size:18px!important; line-height:1!important;
  padding:5px!important; margin-right:8px!important;
  vertical-align:middle!important;
}
.st-key-lerco_navigation .stButton button[kind="primary"] [data-testid="stIconMaterial"],
.st-key-lerco_navigation .stButton button[kind="primary"] .material-symbols-rounded {
  background:#DDEBBF!important; color:#24452B!important;
}
.st-key-lerco_navigation .stButton button[kind="primary"] {
  background:#8AB851!important; color:#24452B!important;
  border:1px solid #789f43!important; box-shadow:0 3px 8px rgba(96,125,57,.13)!important;
}
.st-key-lerco_navigation .stButton button:hover {
  background:#EAF3D8!important; border-color:#9CC945!important; color:#24452B!important;
}
/* Shared page system: consistent surfaces, controls, tables and feedback */
[data-testid="stVerticalBlockBorderWrapper"] {
  border-radius:14px!important; border:1px solid #C8D8B8!important;
  background:#FFFFFF!important; box-shadow:0 3px 12px rgba(36,69,43,.055)!important;
}
[data-testid="stForm"] {
  border:1px solid #C8D8B8!important; border-radius:13px!important;  padding:16px 18px!important; background:rgba(255,255,255,.97)!important;
}
.stButton button,.stDownloadButton button,[data-testid="stFormSubmitButton"] button {
  min-height:39px; border-radius:9px!important; font-weight:750!important;
  transition:background .15s ease,border-color .15s ease,box-shadow .15s ease;
}
.stButton button[kind="secondary"],.stDownloadButton button {
  border:1px solid #B8C9A8!important; background:#FFFFFF!important;
  color:#354A39!important;
}
.stButton button[kind="secondary"]:hover,.stDownloadButton button:hover {
  border-color:#8AB851!important; background:#F1F7E8!important; color:#24452B!important;
}
.stButton button[kind="primary"],[data-testid="stFormSubmitButton"] button[kind="primary"] {
  background:#8AB851!important; color:#24452B!important;
  border:1px solid #789F43!important; font-weight:850!important;
}
.stButton button[kind="primary"]:hover,[data-testid="stFormSubmitButton"] button[kind="primary"]:hover {
  background:#A6CC3A!important; color:#24452B!important;
}
[data-testid="stTextInput"] input,[data-testid="stTextArea"] textarea,
[data-testid="stNumberInput"] input,[data-testid="stDateInput"] input,
[data-testid="stSelectbox"] div[data-baseweb="select"]>div,
[data-testid="stMultiSelect"] div[data-baseweb="select"]>div {
  border-radius:8px!important; border:1.4px solid #B4C59F!important;
  background:#FFFFFF!important; color:#263B31!important;
}
[data-testid="stTextInput"] input:focus,[data-testid="stTextArea"] textarea:focus,
[data-testid="stNumberInput"] input:focus,[data-testid="stDateInput"] input:focus {
  border-color:#8AB851!important; box-shadow:0 0 0 2px rgba(138,184,81,.18)!important;
}

/* Consistent input states across forms and data-entry pages */
[data-testid="stTextInput"] input:hover,
[data-testid="stTextArea"] textarea:hover,
[data-testid="stNumberInput"] input:hover,
[data-testid="stDateInput"] input:hover,
[data-testid="stSelectbox"] div[data-baseweb="select"]>div:hover,
[data-testid="stMultiSelect"] div[data-baseweb="select"]>div:hover {
  border-color:#91B66B!important;
}
[data-testid="stSelectbox"] div[data-baseweb="select"]>div:focus-within,
[data-testid="stMultiSelect"] div[data-baseweb="select"]>div:focus-within {
  border-color:#8AB851!important;
  box-shadow:0 0 0 2px rgba(138,184,81,.18)!important;
}
[data-testid="stTextInput"] input:disabled,
[data-testid="stTextArea"] textarea:disabled,
[data-testid="stNumberInput"] input:disabled,
[data-testid="stDateInput"] input:disabled {
  background:#F1F4EC!important;
  color:#788474!important;
  border-color:#D5DDCE!important;
  cursor:not-allowed!important;
}
[data-testid="stTextInput"] input::placeholder,
[data-testid="stTextArea"] textarea::placeholder {
  color:#899585!important;
  opacity:1!important;
}
[data-testid="stForm"] label,
[data-testid="stWidgetLabel"] {
  color:#354A39!important;
  font-weight:700!important;
}

[data-testid="stTextInput"] label,[data-testid="stTextArea"] label,
[data-testid="stNumberInput"] label,[data-testid="stSelectbox"] label,
[data-testid="stMultiSelect"] label,[data-testid="stDateInput"] label,
[data-testid="stCheckbox"] label,[data-testid="stRadio"] label {
  color:#354A39!important; font-weight:650!important;
}
[data-testid="stTabs"] [data-baseweb="tab-list"] {
  gap:5px!important; border-bottom:1px solid #C8D8B8!important;
}
[data-testid="stTabs"] button[role="tab"] {
  border-radius:9px 9px 0 0!important; color:#53664B!important;
  font-weight:750!important; padding:9px 14px!important;
}
[data-testid="stTabs"] button[role="tab"][aria-selected="true"] {
  color:#24452B!important; background:#EDF5DF!important;
  border-bottom:3px solid #8AB851!important;
}
[data-testid="stExpander"] {
  border:1px solid #C8D8B8!important; border-radius:11px!important;
  background:#FFFFFF!important; overflow:hidden!important;
}
[data-testid="stExpander"] summary {
  color:#354A39!important; font-weight:750!important;
}
[data-testid="stDataFrame"],[data-testid="stDataEditor"] {
  border:1px solid #C2D4AE!important; border-radius:11px!important;
  overflow:hidden!important; background:#FFFFFF!important;
}
[data-testid="stAlert"] { border-radius:10px!important; }
/* Unified KPI cards: match the Planning home visual identity across all pages. */
[data-testid="stMetric"] {
  position:relative!important; box-sizing:border-box!important;
  min-height:122px!important; height:122px!important; width:100%!important;
  border:1px solid #D0DDC4!important; border-top:3px solid #8AB851!important;
  border-radius:12px!important; background:#FFFFFF!important;
  padding:17px 18px!important; overflow:hidden!important;
  display:flex!important; flex-direction:column!important; justify-content:center!important;
  box-shadow:0 3px 10px rgba(36,69,43,.07)!important;
  transition:transform .16s ease,box-shadow .16s ease!important;
}
[data-testid="stMetric"]:hover {
  transform:translateY(-2px); box-shadow:0 8px 20px rgba(36,69,43,.13)!important;
}
[data-testid="stMetricLabel"] {
  color:#455338!important; font-size:.88rem!important;
  font-weight:850!important; line-height:1.3!important;
  margin-bottom:4px!important;
}
[data-testid="stMetricValue"] {
  color:#24452B!important; font-size:1.9rem!important;
  font-weight:900!important; line-height:1.12!important;
  margin:2px 0 5px!important;
}
[data-testid="stMetricDelta"] {
  color:#65745B!important; font-size:.82rem!important;
  line-height:1.35!important; margin-top:2px!important;
}
/* Consistent priority selector palette in Work Request, Job Card and Work Order forms. */
.st-key-wr_prio [data-testid="stSegmentedControl"] button:nth-child(1),
.st-key-jc_prio [data-testid="stSegmentedControl"] button:nth-child(1),
.st-key-wo_prio [data-testid="stSegmentedControl"] button:nth-child(1) {
  background:#FFFFFF!important; border-color:#C8D8B8!important; color:#354A39!important;
}
.st-key-wr_prio [data-testid="stSegmentedControl"] button:nth-child(2),
.st-key-jc_prio [data-testid="stSegmentedControl"] button:nth-child(2),
.st-key-wo_prio [data-testid="stSegmentedControl"] button:nth-child(2) {
  background:#FFFF4C!important; border-color:#D6D63D!important; color:#594600!important;
}
.st-key-wr_prio [data-testid="stSegmentedControl"] button:nth-child(3),
.st-key-jc_prio [data-testid="stSegmentedControl"] button:nth-child(3),
.st-key-wo_prio [data-testid="stSegmentedControl"] button:nth-child(3) {
  background:#FDBA55!important; border-color:#D28E2E!important; color:#56300B!important;
}
.st-key-wr_prio [data-testid="stSegmentedControl"] button:nth-child(4),
.st-key-jc_prio [data-testid="stSegmentedControl"] button:nth-child(4),
.st-key-wo_prio [data-testid="stSegmentedControl"] button:nth-child(4) {
  background:#FF4C4C!important; border-color:#D93636!important; color:#FFFFFF!important;
}
.st-key-wr_prio [data-testid="stSegmentedControl"] button[aria-pressed="true"],
.st-key-jc_prio [data-testid="stSegmentedControl"] button[aria-pressed="true"],
.st-key-wo_prio [data-testid="stSegmentedControl"] button[aria-pressed="true"] {
  box-shadow:inset 0 0 0 2px rgba(36,69,43,.28)!important;
  font-weight:900!important;
}
/* Shared hierarchy and interaction polish across all workspaces. */
[data-testid="stSubheader"] {
  color:#24452B!important; font-weight:850!important;
  padding:5px 0 7px!important; border-bottom:1px solid #C8D8B8!important;
}
[data-testid="stMarkdownContainer"] h2,
[data-testid="stMarkdownContainer"] h3 {
  color:#24452B!important; font-weight:850!important;
}
[data-testid="stMarkdownContainer"] h3 {
  border-left:4px solid #8AB851!important; padding-left:10px!important;
}
[data-testid="stDataFrame"],[data-testid="stDataEditor"] {
  border:1px solid #C2D4AE!important; border-radius:12px!important;
  box-shadow:0 3px 10px rgba(36,69,43,.045)!important;
}
[data-testid="stDataFrame"] [role="columnheader"],
[data-testid="stDataEditor"] [role="columnheader"] {
  background:#EDF5DF!important; color:#354A39!important;
  font-weight:800!important;
}
[data-testid="stAlert"] {
  border:1px solid #D5E1C8!important; border-radius:11px!important;
  box-shadow:0 2px 7px rgba(36,69,43,.035)!important;
}
[data-testid="stCheckbox"] label,[data-testid="stRadio"] label {
  color:#354A39!important; font-weight:650!important;
}
.stButton button:focus-visible,.stDownloadButton button:focus-visible,
[data-testid="stFormSubmitButton"] button:focus-visible {
  outline:2px solid #789F43!important; outline-offset:2px!important;
}
[data-testid="stNumberInput"] button {
  color:#455338!important; border-color:#B4C59F!important;
}
[data-testid="stSelectbox"] [data-baseweb="select"]>div:focus-within,
[data-testid="stMultiSelect"] [data-baseweb="select"]>div:focus-within {
  border-color:#8AB851!important; box-shadow:0 0 0 2px rgba(138,184,81,.18)!important;
}
@media (max-width: 900px) {
  .block-container { padding:.75rem .8rem .6rem!important; }
  [data-testid="stMetric"] { min-height:112px!important; height:112px!important; padding:13px 14px!important; }
  [data-testid="stMetricValue"] { font-size:1.65rem!important; }
  .planning-kpi { min-height:112px!important; height:112px!important; padding:13px 14px!important; gap:12px!important; }
  [data-testid="stHorizontalBlock"]:has(.planning-kpi) { gap:12px!important; }
  div[data-testid="stElementContainer"]:has(.planning-kpi) { margin-bottom:13px!important; }
  .planning-kpi-icon { width:40px!important; height:40px!important; min-width:40px!important; flex-basis:40px!important; }
  .planning-kpi-icon svg { width:20px!important; height:20px!important; min-width:20px!important; }
  .planning-kpi-value { font-size:1.65rem!important; }
}
/* KPI card component styles must be global because KPI cards are used on every page. */
/* Fixed KPI geometry keeps every card in a row exactly aligned. */
.planning-kpi {
  display:flex!important; align-items:center!important; gap:10px!important;
  min-height:94px!important; height:94px!important; width:100%!important;
  box-sizing:border-box!important; padding:10px 12px!important;
  border-radius:12px!important; background:#FFFFFF!important;
  border:1px solid #D0DDC4!important; border-top:3px solid #8AB851!important;
  box-shadow:0 3px 10px rgba(36,69,43,.07)!important;
  transition:transform .16s ease,box-shadow .16s ease!important;
}
div[data-testid="stElementContainer"]:has(.planning-kpi) {
  margin-bottom:7px!important; min-width:0!important;
}
[data-testid="stHorizontalBlock"]:has(.planning-kpi) {
  align-items:stretch!important; gap:9px!important;
}
[data-testid="stHorizontalBlock"]:has(.planning-kpi) > [data-testid="column"] {
  min-width:0!important; display:flex!important; align-items:stretch!important;
}[data-testid="stHorizontalBlock"]:has(.planning-kpi) > [data-testid="column"] > div {
  width:100%!important; min-width:0!important;
}
.planning-kpi-content { min-width:0!important; flex:1 1 auto!important; display:flex!important; flex-direction:column!important; justify-content:center!important; }
.planning-kpi-label,.planning-kpi-note { overflow-wrap:anywhere!important; }
.planning-kpi:hover { transform:translateY(-1px); box-shadow:0 5px 12px rgba(36,69,43,.09)!important; }
.planning-kpi.gold { border-top-color:#DEE244!important; }
.planning-kpi.blue,.planning-kpi.olive { border-top-color:#A6CC3A!important; }
.planning-kpi-icon {
  width:28px!important; height:28px!important; min-width:28px!important;
  flex:0 0 28px!important; border-radius:8px!important;
  display:flex!important; align-items:center!important; justify-content:center!important;
  background:#EAF3D8!important; color:#455338!important;
}
.planning-kpi.gold .planning-kpi-icon { background:#F7F6D8!important; color:#6B7040!important; }
.planning-kpi-icon svg { width:15px!important; height:15px!important; min-width:15px!important; display:block!important; }
.planning-kpi-label { color:#455338!important; font-size:.76rem!important; font-weight:800!important; line-height:1.2!important; }
.planning-kpi-value { color:#24452B!important; font-size:1.32rem!important; font-weight:900!important; line-height:1.08!important; margin:1px 0 2px!important; }
.planning-kpi-note { color:#65745B!important; font-size:.68rem!important; line-height:1.2!important; }
@media (max-width: 900px) {
  .planning-kpi { min-height:80px!important; padding:10px 11px!important; gap:9px!important; }
  .planning-kpi-icon { width:36px!important; height:36px!important; min-width:36px!important; flex-basis:36px!important; }
  .planning-kpi-icon svg { width:19px!important; height:19px!important; min-width:19px!important; }
  .planning-kpi-value { font-size:1.65rem!important; }
}
[data-testid="stCaptionContainer"] { color:#65745B!important; }
/* Compact, consistent search and filter controls. */
div[data-testid="stPopover"] button,
[data-testid="stSelectbox"] > div,
[data-testid="stTextInput"] > div,
[data-testid="stDateInput"] > div {
  min-height:36px!important;
}
[data-testid="stPopover"] button { padding:5px 10px!important; }
[data-testid="stSelectbox"] label,
[data-testid="stTextInput"] label,
[data-testid="stDateInput"] label {
  font-size:.78rem!important; font-weight:750!important; margin-bottom:2px!important;
}
div[data-testid="stHorizontalBlock"]:has([data-testid="stPopover"]) {
  gap:9px!important; align-items:end!important;
}
/* Reduce unused vertical space around Streamlit chart canvases. */
[data-testid="stVegaLiteChart"],
[data-testid="stArrowVegaLiteChart"],
[data-testid="stPlotlyChart"],
[data-testid="stAltairChart"] {
  margin-top:0!important; margin-bottom:4px!important;
  padding:0!important; border-radius:10px!important;
}
[data-testid="stVegaLiteChart"] canvas,
[data-testid="stArrowVegaLiteChart"] canvas,
[data-testid="stPlotlyChart"] canvas { max-width:100%!important; }

/* Shared footer used by every department page. */
.lerco-dashboard-footer {
  margin-top:18px; min-height:42px; border-top:1px solid #b5ce83;
  background:transparent; border-radius:0;
}
.lerco-footer-meta {
  display:flex; justify-content:space-between; align-items:center;
  flex-wrap:wrap; gap:8px 16px; padding:14px 14px 10px;
  color:#24452B; font-size:.76rem; font-weight:750;
}
.lerco-footer-credit {
  color:#66745A; font-size:.72rem; font-weight:650;
  letter-spacing:.015em; text-align:right;
}
@media (max-width: 900px) {
  .lerco-footer-meta { justify-content:center; text-align:center; }
  .lerco-footer-credit { text-align:center; }
}

/* Round 4 visual refinements — retain approved Round 3 palette. */
:root { --lerco-canvas:#D9DDAF; --lerco-surface:#FFFFFF; --lerco-surface-soft:#F8FAF5; --lerco-frame:#C8D8B8; --lerco-muted:#65745B; }
.st-key-lerco_header {
  position:relative!important; overflow:hidden!important;
  background:radial-gradient(ellipse 42% 165% at 96% 135%,rgba(138,184,81,.28) 0 36%,transparent 37%),linear-gradient(105deg,#E6F0D4 0%,#EEF5E0 55%,#DFECC8 100%)!important;
  border:1px solid #BDD399!important; border-bottom:3px solid #8AB851!important;
  border-radius:16px!important; box-shadow:0 4px 16px rgba(36,69,43,.07)!important;
  padding:14px 22px!important; margin-bottom:10px!important;
}
.st-key-lerco_header [data-testid="stHorizontalBlock"] { align-items:center!important; }
.lerco-header-dept-box {
  display:flex!important; flex-direction:column!important; align-items:center!important; justify-content:center!important;
  width:100%!important; box-sizing:border-box!important; padding:8px 14px!important; border-radius:12px!important;
  background:rgba(255,255,255,.58)!important; border:1px solid rgba(138,184,81,.36)!important;
}
.lerco-header-dept { font-size:1.35rem!important; line-height:1.22!important; letter-spacing:.02em!important; }
.lerco-header-user { margin-top:4px!important; font-size:.94rem!important; }
.st-key-department_signout button {
  width:46px!important; height:46px!important; min-height:46px!important; padding:0!important; border-radius:50%!important;
  background:#8AB851!important; color:#24452B!important; border:1px solid #769E42!important;
  display:flex!important; align-items:center!important; justify-content:center!important;
}
.st-key-department_signout button:hover { background:#A6CC3A!important; }
.st-key-lerco_navigation {
  padding:10px 12px!important; border:1px solid #C3D4B5!important; border-radius:15px!important;
  background:#F7F9EF!important; box-shadow:0 4px 13px rgba(23,65,43,.06)!important; margin-bottom:12px!important;
}
.st-key-lerco_navigation [data-testid="stHorizontalBlock"] { align-items:stretch!important; gap:9px!important; margin-bottom:7px!important; }
.st-key-lerco_navigation .stButton button {
  min-height:48px!important; height:auto!important; padding:9px 7px!important; border-radius:10px!important;
  border:1px solid #D1DBC8!important; background:#FFFFFF!important; color:#455338!important;
  font-size:.84rem!important; font-weight:750!important; white-space:normal!important; line-height:1.22!important;
  box-shadow:0 2px 6px rgba(24,68,46,.045)!important;
}
.st-key-lerco_navigation .stButton button[kind="primary"] {
  background:#8AB851!important; color:#24452B!important; border:1px solid #789F43!important;
  box-shadow:0 3px 8px rgba(96,125,57,.13)!important;
}
.st-key-lerco_navigation .stButton button:hover { background:#EAF3D8!important; border-color:#9CC945!important; color:#24452B!important; }
[data-testid="stVerticalBlockBorderWrapper"] {
  border-radius:14px!important; border:1px solid #C8D8B8!important; background:#FFFFFF!important;
  box-shadow:0 3px 12px rgba(36,69,43,.055)!important;
}
[data-testid="stForm"] { border:1px solid #C8D8B8!important; border-radius:13px!important; padding:16px 18px!important; background:rgba(255,255,255,.97)!important; }
.stButton button,.stDownloadButton button,[data-testid="stFormSubmitButton"] button {
  min-height:39px!important; border-radius:9px!important; font-weight:750!important;
  transition:background .15s ease,border-color .15s ease,box-shadow .15s ease;
}
.stButton button[kind="secondary"],.stDownloadButton button { border:1px solid #B8C9A8!important; background:#FFFFFF!important; color:#354A39!important; }
.stButton button[kind="secondary"]:hover,.stDownloadButton button:hover { border-color:#8AB851!important; background:#F1F7E8!important; color:#24452B!important; }
[data-testid="stTextInput"] input,[data-testid="stTextArea"] textarea,[data-testid="stNumberInput"] input,[data-testid="stDateInput"] input,
[data-testid="stSelectbox"] div[data-baseweb="select"]>div,[data-testid="stMultiSelect"] div[data-baseweb="select"]>div {
  border-radius:8px!important; border:1.4px solid #B4C59F!important; background:#FFFFFF!important; color:#263B31!important;
}
[data-testid="stTextInput"] input:focus,[data-testid="stTextArea"] textarea:focus,[data-testid="stNumberInput"] input:focus,[data-testid="stDateInput"] input:focus {
  border-color:#8AB851!important; box-shadow:0 0 0 2px rgba(138,184,81,.18)!important;
}
[data-testid="stDataFrame"],[data-testid="stDataEditor] {
  border:1px solid #C2D4AE!important; border-radius:12px!important; overflow:hidden!important;
  background:#FFFFFF!important; box-shadow:0 3px 10px rgba(36,69,43,.045)!important;
}
[data-testid="stDataFrame"] [role="columnheader"],[data-testid="stDataEditor"] [role="columnheader"] {
  background:#EDF5DF!important; color:#354A39!important; font-weight:800!important;
}
.planning-kpi {
  display:flex!important; align-items:center!important; gap:15px!important; min-height:122px!important; height:122px!important;
  width:100%!important; box-sizing:border-box!important; padding:17px 18px!important; border-radius:12px!important;
  background:#FFFFFF!important; border:1px solid #D0DDC4!important; border-top:3px solid #8AB851!important;
  box-shadow:0 3px 10px rgba(36,69,43,.07)!important; transition:transform .16s ease,box-shadow .16s ease!important;
}
.planning-kpi:hover { transform:translateY(-2px); box-shadow:0 8px 20px rgba(36,69,43,.13)!important; }
.planning-kpi-icon {
  width:46px!important; height:46px!important; min-width:46px!important; flex:0 0 46px!important;
  border-radius:11px!important; display:flex!important; align-items:center!important; justify-content:center!important;
  background:#EAF3D8!important; color:#455338!important;
}
.planning-kpi-icon svg { width:23px!important; height:23px!important; display:block!important; }
.planning-kpi-content { min-width:0!important; flex:1 1 auto!important; display:flex!important; flex-direction:column!important; justify-content:center!important; }
.planning-kpi-value { color:#24452B!important; font-size:1.9rem!important; font-weight:900!important; line-height:1.12!important; margin:2px 0 4px!important; }
.planning-kpi-label { color:#455338!important; font-size:.88rem!important; font-weight:850!important; line-height:1.3!important; }
.planning-kpi-note { display:block!important; visibility:visible!important; opacity:1!important; color:#65745B!important; font-size:.82rem!important; line-height:1.35!important; }
.lerco-dashboard-footer { margin-top:18px!important; min-height:42px!important; border-top:1px solid #B5CE83!important; background:transparent!important; }
.lerco-footer-meta { display:flex!important; justify-content:space-between!important; align-items:center!important; flex-wrap:wrap!important; gap:8px 16px!important; padding:14px 14px 10px!important; color:#24452B!important; font-size:.76rem!important; font-weight:750!important; }
.lerco-footer-credit { color:#66745A!important; font-size:.72rem!important; font-weight:650!important; text-align:right!important; }
@media (max-width:900px) {
  .block-container { padding:.75rem .8rem .6rem!important; }
  .planning-kpi { min-height:112px!important; height:112px!important; padding:13px 14px!important; gap:12px!important; }
  .planning-kpi-icon { width:40px!important; height:40px!important; min-width:40px!important; flex-basis:40px!important; }
  .planning-kpi-icon svg { width:20px!important; height:20px!important; }
  .planning-kpi-value { font-size:1.65rem!important; }
  .lerco-footer-meta { justify-content:center!important; text-align:center!important; }
  .lerco-footer-credit { text-align:center!important; }
}

/* Final KPI typography adjustment: font sizes only; preserve card geometry. */
[data-testid="stMetricLabel"], .planning-kpi-label { font-size:.80rem!important; }
[data-testid="stMetricValue"], .planning-kpi-value { font-size:1.65rem!important; }
[data-testid="stMetricDelta"], .planning-kpi-note { font-size:.74rem!important; }
@media (max-width:900px) {
  [data-testid="stMetricValue"], .planning-kpi-value { font-size:1.5rem!important; }
}

/* Compact horizontal footprint for KPI cards across every workspace. */
[data-testid="stMetric"], .planning-kpi {
  max-width:250px!important;
  min-width:0!important;
  margin-left:auto!important;
  margin-right:auto!important;
}
[data-testid="stHorizontalBlock"]:has([data-testid="stMetric"]),
[data-testid="stHorizontalBlock"]:has(.planning-kpi) {
  justify-content:center!important;
  column-gap:10px!important;
}
</style>"""


def apply_global_theme(st):
    """Inject shared LERCO application styles once at startup."""
    st.markdown(GLOBAL_CSS, unsafe_allow_html=True)


PLANNING_CSS = """
.planning-page-title { color:#24452B; font-size:1.5rem; font-weight:900; line-height:1.18; margin:5px 0 2px; letter-spacing:-.015em; }
.planning-page-subtitle { color:#65745B; font-size:.88rem; font-weight:600; margin:0 0 12px; }
.planning-section-label {
  display:flex; align-items:center; gap:10px; color:#24452B;
  font-size:1.02rem; font-weight:850; letter-spacing:.025em;
  margin:7px 0 8px;
}
.planning-section-label:before {
  content:""; width:5px; height:22px; flex:0 0 5px;
  background:#8AB851; border-radius:5px;
}
.planning-kpi {
  display:flex; align-items:center; gap:15px; min-height:108px; width:100%;
  box-sizing:border-box; padding:15px 17px; margin:3px 0 5px;
  border-radius:12px; background:#fff;
  border:1px solid #d0ddc4; border-top:3px solid #8AB851;
  box-shadow:0 3px 10px rgba(36,69,43,.07);
  transition:transform .16s ease,box-shadow .16s ease;
}
.planning-kpi:hover { transform:translateY(-2px); box-shadow:0 8px 20px rgba(36,69,43,.13); }
.planning-kpi.gold { border-top-color:#DEE244; }
.planning-kpi.blue,.planning-kpi.olive { border-top-color:#A6CC3A; }
.planning-kpi-icon {
  width:46px; height:46px; min-width:46px; flex:0 0 46px; border-radius:11px;
  display:flex; align-items:center; justify-content:center;
  background:#EAF3D8; color:#455338;
}
.planning-kpi.gold .planning-kpi-icon { background:#F7F6D8; color:#6B7040; }
.planning-kpi-icon svg { width:23px; height:23px; display:block; }
.planning-kpi-content { min-width:0; flex:1 1 auto; display:flex; flex-direction:column; justify-content:center; }
.planning-kpi-label { color:#455338; font-size:.88rem; font-weight:850; line-height:1.3; }
.planning-kpi-value { color:#24452B; font-size:1.9rem; font-weight:900; line-height:1.12; margin:4px 0 5px; }
.planning-kpi-note { color:#65745B; font-size:.82rem; line-height:1.35; }
.planning-queue-header-frame {
  margin:12px 0 9px; padding:8px 13px 9px;
  background:#F7F9EF; border:1px solid #BFD29E;
  border-left:4px solid #8AB851; border-radius:10px;  box-shadow:0 2px 7px rgba(36,69,43,.05);
}
.planning-queue-heading {
  display:flex; align-items:center; gap:10px; margin:0 0 3px;
  padding:0; min-height:28px; color:#24452B;
  font-size:1.12rem; font-weight:850;
}
.planning-queue-note { color:#64745B; font-size:.88rem; margin:0; }
.st-key-planning_priority_filter { margin:0!important; min-width:0!important; }
.st-key-planning_priority_filter [data-testid="stSegmentedControl"] {
  gap:5px!important; flex-wrap:nowrap!important; min-width:0!important;
}
.st-key-planning_priority_filter [data-testid="stSegmentedControl"] button {
  min-height:34px!important; min-width:0!important; padding:5px 9px!important;
  border-radius:9px!important; font-size:.84rem!important;
  font-weight:800!important; border:1px solid #cbd8c2!important;
  background:#fff!important; color:#455338!important;
}
.st-key-planning_priority_filter [data-testid="stSegmentedControl"] button:nth-child(2)::before { content:"● "; color:#FF4C4C; }
.st-key-planning_priority_filter [data-testid="stSegmentedControl"] button:nth-child(3)::before { content:"● "; color:#FFFF4C; }
.st-key-planning_priority_filter [data-testid="stSegmentedControl"] button:nth-child(4)::before { content:"● "; color:#FDBA55; }
.st-key-planning_priority_filter [data-testid="stSegmentedControl"] button:nth-child(5)::before { content:"● "; color:#FFFFFF; text-shadow:0 0 1px #64745B; }
.st-key-planning_priority_filter [data-testid="stSegmentedControl"] button:focus,
.st-key-planning_priority_filter [data-testid="stSegmentedControl"] button:focus-visible {
  outline:none!important; box-shadow:none!important;
}
.st-key-planning_priority_filter [data-testid="stSegmentedControl"] button[aria-pressed="true"] {
  background:#8AB851!important; color:#24452B!important;
  border-color:#789f43!important; box-shadow:none!important;
}
.st-key-planning_priority_filter [data-testid="stSegmentedControl"] button[aria-pressed="true"]::before { color:inherit!important; }
.st-key-planning_queue_type,.st-key-planning_queue_status,
.st-key-planning_queue_search,.st-key-planning_queue_sort { padding-top:0!important; }
.st-key-planning_queue_type label,.st-key-planning_queue_status label,
.st-key-planning_queue_search label,.st-key-planning_queue_sort label {
  font-size:.82rem!important; font-weight:750!important; color:#455338!important;
}
.planning-queue-panel {
  padding:12px 13px 10px; border:1px solid #d0ddc4; border-radius:14px;
  background:#fff; box-shadow:0 4px 14px rgba(36,69,43,.06);
}

.st-key-planning_queue_type,.st-key-planning_queue_status,
.st-key-planning_queue_search,.st-key-planning_queue_sort { padding-top:2px; }
[data-testid="stDataFrame"] {
  border:1px solid #b7ce8d!important; border-radius:12px!important;
  overflow:hidden!important; background:#fff!important;
}
[data-testid="stDataFrame"] iframe { border-radius:12px!important; }
.lerco-dashboard-footer {
  margin-top:14px; min-height:42px; border-top:1px solid #b5ce83;
  background:transparent; border-radius:0;
}
.lerco-footer-meta {
  display:flex; justify-content:space-between; align-items:center;
  flex-wrap:wrap; gap:8px 16px; padding:14px 14px 10px;
  color:#24452B; font-size:.76rem; font-weight:750;
}
.lerco-footer-credit {
  color:#66745A; font-size:.72rem; font-weight:650;
  letter-spacing:.015em; text-align:right;
}
@media (max-width: 900px) {
  .lerco-footer-meta { justify-content:center; text-align:center; }
  .lerco-footer-credit { text-align:center; }
}

/* Planning KPI typography adjustment only; card size and spacing remain unchanged. */
.planning-kpi-label { font-size:.80rem!important; }
.planning-kpi-value { font-size:1.65rem!important; }
.planning-kpi-note { font-size:.74rem!important; }
@media (max-width:900px) {
  .planning-kpi-value { font-size:1.5rem!important; }
}

/* Keep Planning KPI cards compact horizontally, matching the shared workspace rule. */
.planning-kpi {
  max-width:250px!important;
  min-width:0!important;
  margin-left:auto!important;
  margin-right:auto!important;
}
"""
 
def apply_planning_theme(st):
    """Inject the page-scoped Planning stylesheet."""
    st.markdown(f"<style>{PLANNING_CSS}</style>", unsafe_allow_html=True)