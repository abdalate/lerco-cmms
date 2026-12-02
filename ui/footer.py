"""Minimal LERCO CMMS dashboard footer."""

DASHBOARD_FOOTER = """<div class="lerco-dashboard-footer">
  <div class="lerco-footer-meta">
    <span>الشركة الليبية الإماراتية لتكرير النفط</span>
    <span>LERCO CMMS | Version 1.0</span>
  </div>
</div>
"""


def render_dashboard_footer(st):
    """Render a minimal footer without refinery artwork or marketing slogans."""
    st.markdown(DASHBOARD_FOOTER, unsafe_allow_html=True)
