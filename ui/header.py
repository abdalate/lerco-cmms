"""Shared LERCO corporate header component."""
import base64
import io
from pathlib import Path

from PIL import Image


def render_lerco_brand(st, department=None, user_name=None, detail=None):
    """Render company identity and, for signed-in users, department context.

    Returns True only when the signed-in user clicks the sign-out control.
    The caller remains responsible for session validation and logout actions.
    """
    assets_dir = Path(__file__).resolve().parents[1] / "assets"
    logo_path = assets_dir / "lerco_logo.jpg.b64"
    logo_data = logo_path.read_text(encoding="ascii")
    logo_image = Image.open(io.BytesIO(base64.b64decode(logo_data))).convert("RGBA")

    pixels = logo_image.load()
    for y in range(logo_image.height):
        for x in range(logo_image.width):
            red, green, blue, _alpha = pixels[x, y]
            alpha = max(0, min(255, int((255 - min(red, green, blue)) * 12.75)))
            pixels[x, y] = (red, green, blue, alpha)

    logo_buffer = io.BytesIO()
    logo_image.save(logo_buffer, format="PNG")
    logo_buffer.seek(0)

    sign_out = False
    with st.container(key="lerco_header"):
        if department:
            brand_col, dept_col, action_col = st.columns(
                [1, 1, 1], vertical_alignment="center"
            )
        else:
            # Login: center the full logo-and-company lockup.
            _left_space, brand_col, _right_space = st.columns(
                [1.15, 4.7, 1.15], vertical_alignment="center"
            )

        with brand_col:
            if department:
                logo_col, company_col = st.columns(
                    [0.85, 3.65], vertical_alignment="center"
                )
            else:
                _brand_gap_left, logo_col, company_col, _brand_gap_right = st.columns(
                    [1.0, 0.85, 3.65, 1.0], vertical_alignment="center"
                )
            with logo_col:
                st.image(logo_buffer, width=76)
            with company_col:
                st.markdown(
                    '<div class="lerco-header-company">الشركة الليبية الإماراتية لتكرير النفط</div>'
                    '<div class="lerco-header-en">LIBYAN EMIRATI REFINING COMPANY</div>'
                    '<div class="lerco-header-sub">LERCO · Maintenance Management System</div>',
                    unsafe_allow_html=True,
                )

        if department:
            with dept_col:
                st.markdown(
                    f'<div class="lerco-header-dept">{department}</div>'
                    f'<div class="lerco-header-user">{user_name or ""}'
                    f'{" · " + detail if detail else ""}</div>',
                    unsafe_allow_html=True,
                )
            with action_col:
                _action_gap, _action_button_col = st.columns(
                    [3.0, 0.55], vertical_alignment="center"
                )
                with _action_button_col:
                    sign_out = st.button(
                        "", key="department_signout", type="secondary",
                        icon=":material/logout:", help="Sign Out",
                    )
    return sign_out
