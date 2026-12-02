"""LERCO CMMS dashboard footer artwork and corporate sign-off."""

DASHBOARD_FOOTER = """    <div class="lerco-dashboard-footer">
      <svg class="lerco-footer-art" viewBox="0 0 1440 112" preserveAspectRatio="none" aria-hidden="true">
        <path d="M0 43 C150 12 260 86 405 55 S690 16 835 52 S1110 86 1260 44 S1380 20 1440 34 L1440 112 L0 112 Z" fill="#B7D77B" opacity=".40"/>
        <path d="M0 64 C170 32 270 98 430 67 S700 32 850 68 S1120 94 1270 61 S1390 42 1440 51 L1440 112 L0 112 Z" fill="#8FBE32" opacity=".34"/>
        <g fill="#789E42" opacity=".58">
          <path d="M80 102V73h8V55h5V73h8v29zm28 0V82h8V64h4v18h9v20zm42 0V61h7V43h5v18h8v41zm38 0V78h9V49h5v29h7v24zm49 0V69h8V39h5v30h8v33zm35 0V83h7V57h5v26h8v19zm43 0V71h8V33h5v38h8v31zm37 0V80h9V54h5v26h8v22zm41 0V65h7V27h5v38h8v37zm36 0V80h8V47h5v33h7v22zm43 0V70h8V37h5v33h8v32zm43 0V83h8V56h5v27h7v19zm44 0V64h8V28h5v36h8v38zm39 0V79h8V45h5v34h8v23zm48 0V70h8V38h5v32h8v32zm43 0V82h8V53h5v29h8v20zm45 0V63h8V26h5v37h8v39zm43 0V78h8V43h5v35h8v24zm46 0V68h8V34h5v34h8v34zm42 0V82h8V52h5v30h8v20zm45 0V62h8V24h5v38h8v40zm42 0V80h8V48h5v32h8v22zm42 0V70h8V37h5v33h8v32zm43 0V84h8V55h5v29h8v19zm47 0V66h8V31h5v35h8v36zm40 0V80h8V50h5v30h8v22zm41 0V69h8V35h5v34h8v33zm40 0V82h8V55h5v27h8v19z"/>
        </g>
        <path d="M0 105 C180 78 270 122 450 99 S760 79 930 101 S1220 120 1440 91" fill="none" stroke="#8FBE32" stroke-width="3" opacity=".75"/>
      </svg>
      <div class="lerco-footer-meta">
        <span><strong>◆</strong> LERCO · Excellence in Refining</span>
        <span>Powered by LERCO CMMS &nbsp;|&nbsp; v1.0</span>
      </div>
    </div>
"""


def render_dashboard_footer(st):
    """Render the refinery-wave footer on the Planning dashboard."""
    st.markdown(DASHBOARD_FOOTER, unsafe_allow_html=True)
