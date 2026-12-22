"""Stable browser-tab identity backed by per-tab sessionStorage."""

from pathlib import Path

import streamlit.components.v1 as components


_COMPONENT_DIR = Path(__file__).resolve().parent / "components" / "tab_identity"
_component = components.declare_component(
    "lerco_cmms_tab_identity",
    path=str(_COMPONENT_DIR),
)


def get_browser_tab_id(st):
    """Return an opaque identifier unique to this browser tab and stable across reloads."""
    value = _component(default=None, key="lerco_browser_tab_identity")
    if not isinstance(value, str):
        return None
    value = value.strip()
    if len(value) != 32 or any(ch not in "0123456789abcdef" for ch in value.lower()):
        return None
    return value.lower()
