"""LERCO CMMS shared visual theme for the Planning workspace."""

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
