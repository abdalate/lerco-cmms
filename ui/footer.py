"""Minimal LERCO CMMS dashboard footer."""

DASHBOARD_FOOTER = """<div class="lerco-dashboard-footer">
  <div class="lerco-footer-meta">
    <span>الشركة الليبية الإماراتية لتكرير النفط</span>
    <span>LERCO CMMS | Version 1.0</span>
    <span class="lerco-footer-credit">Designed &amp; Developed by ABDALATE ELZWEY</span>
  </div>
</div>
"""


def render_dashboard_footer(st):
    """Render the company identity, version, and designer credit."""
    st.markdown(DASHBOARD_FOOTER, unsafe_allow_html=True)
