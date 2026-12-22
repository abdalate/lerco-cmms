"""Encrypted browser-cookie persistence isolated by browser tab."""

import os
import secrets
from pathlib import Path


def _cookie_password(st):
    """Return a stable, private encryption password for this installation."""
    password = os.environ.get("CMMS_COOKIE_PASSWORD")
    if password:
        return password

    try:
        password = st.secrets.get("cmms_cookie_password")
    except Exception:
        password = None
    if password:
        return str(password)

    # Local installations get a persistent random secret without committing it.
    secret_path = Path(__file__).resolve().parents[1] / ".streamlit" / "cmms_cookie_secret"
    secret_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with secret_path.open("x", encoding="utf-8") as handle:
            handle.write(secrets.token_urlsafe(48))
    except FileExistsError:
        pass
    password = secret_path.read_text(encoding="utf-8").strip()
    if len(password) < 32:
        raise RuntimeError("The CMMS cookie secret file is invalid; replace it with a long random secret.")
    return password


def create_session_cookie_manager(st, tab_id):
    """Create an encrypted cookie manager with a namespace unique to one tab."""
    if not isinstance(tab_id, str) or len(tab_id) != 32:
        raise ValueError("A valid browser tab identity is required.")

    from streamlit_cookies_manager import EncryptedCookieManager

    return EncryptedCookieManager(
        prefix=f"lerco_cmms_{tab_id}_",
        password=_cookie_password(st),
        path="/",
    )
