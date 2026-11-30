"""Every role opens its pages through a department-bound authenticated session."""
import os

import pytest
from streamlit.testing.v1 import AppTest

import database as db

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app.py")

PAGES = {"PLN": ["home", "review", "sr", "track", "groups", "pm", "tir", "daily", "monthly", "dash", "master"],
         "REF": ["my", "pm", "monthly"], "OM": ["my", "pm", "monthly"],
         "M": ["home", "track", "my", "pm", "daily", "monthly"], "E": ["home", "monthly"],
         "I": ["home", "monthly"], "INSP": ["tir", "monthly"]}


def _department_token(role):
    try:
        db.create_admin_account("smoke_admin", "SmokeAdminPassword2026")
    except ValueError:
        pass
    admin = db.admin_login("smoke_admin", "SmokeAdminPassword2026")
    assert admin, "Smoke-test administrator must authenticate"
    username = f"smoke_{role.lower()}"
    existing = {u["username"] for u in db.list_department_users(admin)}
    if username not in existing:
        db.create_department_user(admin, username, "SmokeUserPassword2026", role, f"Smoke {role}")
    token = db.department_user_login(username, "SmokeUserPassword2026")
    db.admin_logout(admin)
    assert token, f"Smoke-test account for {role} must authenticate"
    return token


@pytest.mark.parametrize("role,page", [(r, p) for r, ps in PAGES.items() for p in ps])
def test_page_opens(role, page):
    at = AppTest.from_file(APP, default_timeout=90)
    at.session_state["department_token"] = _department_token(role)
    at.session_state[f"menu_{role}"] = page
    at.run()
    assert not at.exception, [e.value for e in at.exception]
