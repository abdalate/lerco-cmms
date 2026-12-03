"""Minimal LERCO Maintenance Management System footer."""

DASHBOARD_FOOTER = """<div class="lerco-dashboard-footer">
  <div class="lerco-footer-meta">
    <span>الشركة الليبية الإماراتية لتكرير النفط</span>
    <span>Maintenance Management System | Version 1.0</span>
    <span class="lerco-footer-credit">Designed &amp; Developed by ABDALATE ELZWEY</span>
  </div>
</div>
"""


def render_dashboard_footer(st):
    """Render the application identity, version, and designer credit."""
    st.markdown(DASHBOARD_FOOTER, unsafe_allow_html=True)
