"""Shared LERCO corporate header component."""
import base64
from functools import lru_cache
import html
import io
from pathlib import Path

from PIL import Image


@lru_cache(maxsize=1)
def _load_logo_png_bytes():
    """Decode and cache the 3D LERCO logo once per process."""
    assets_dir = Path(__file__).resolve().parents[1] / "assets"
    logo_path = assets_dir / "lerco_logo_3d.webp.b64"
    logo_data = logo_path.read_text(encoding="ascii")
    logo_image = Image.open(io.BytesIO(base64.b64decode(logo_data))).convert("RGBA")
    logo_buffer = io.BytesIO()
    logo_image.save(logo_buffer, format="PNG")
    return logo_buffer.getvalue()


def render_lerco_brand(st, department=None, user_name=None, detail=None):
    """Render company identity and department context in the shared brand frame.

    Returns True only when the signed-in user clicks the sign-out control.
    Authentication and logout remain owned by the calling application.
    """
    logo_bytes = _load_logo_png_bytes()

    sign_out = False
    with st.container(key="lerco_header"):
        if department:
            brand_col, dept_col, action_col = st.columns(
                [1.45, 1.15, 0.28], vertical_alignment="center"
            )
        else:
            _left_space, brand_col, _right_space = st.columns(
                [0.7, 5.6, 0.7], vertical_alignment="center"
            )

        with brand_col:
            if department:
                logo_col, company_col = st.columns(
                    [1.05, 4.2], vertical_alignment="center"
                )
            else:
                _brand_gap_left, logo_col, company_col, _brand_gap_right = st.columns(
                    [0.25, 1.05, 4.2, 0.25], vertical_alignment="center"
                )
            with logo_col:
                st.image(logo_bytes, width=122)
            with company_col:
                st.markdown(
                    '<div class="lerco-header-company">الشركة الليبية الإماراتية لتكرير النفط</div>'
                    '<div class="lerco-header-en">LIBYAN EMIRATI REFINING COMPANY</div>'
                    '<div class="lerco-header-sub">Maintenance Management System</div>',
                    unsafe_allow_html=True,
                )

        if department:
            dept_text = html.escape(str(department).upper())
            user_text = html.escape(str(user_name or ""))
            detail_text = f" · {html.escape(str(detail))}" if detail else ""
            with dept_col:
                st.markdown(
                    f'<div class="lerco-header-dept-box">'
                    f'<div class="lerco-header-dept">{dept_text}</div>'
                    f'<div class="lerco-header-user">{user_text}{detail_text}</div>'
                    f'</div>',
                    unsafe_allow_html=True,
                )
            with action_col:
                sign_out = st.button(
                    "", key="department_signout", type="secondary",
                    icon=":material/logout:", help="Sign Out",
                    use_container_width=True,
                )
    return sign_out
