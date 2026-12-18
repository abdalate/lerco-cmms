"""Integration checks for the isolated UAT database generator."""
from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path


def test_uat_generator_creates_valid_isolated_scenario_database(tmp_path):
    project_root = Path(__file__).resolve().parents[1]
    generator = project_root / "tools" / "uat_data" / "generate_uat_data.py"
    output = tmp_path / "cmms_uat.db"
    env = os.environ.copy()

    result = subprocess.run(
        [sys.executable, str(generator), "--output", str(output)],
        cwd=project_root,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stdout + "\n" + result.stderr
    assert output.is_file()

    summary_path = output.with_suffix(".summary.json")
    assert summary_path.is_file()
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    assert summary["database_type"] == "Independent synthetic UAT database"
    assert summary["validation"]["integrity_check"] == "ok"
    assert summary["validation"]["foreign_key_violations"] == 0

    with sqlite3.connect(output) as con:
        con.row_factory = sqlite3.Row
        assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert con.execute("PRAGMA foreign_key_check").fetchall() == []

        marker = con.execute(
            "SELECT value FROM _lerco_uat_metadata WHERE key='owner'"
        ).fetchone()
        assert marker["value"] == "lerco-cmms-uat-v1"

        scenarios = con.execute(
            "SELECT scenario_key,document_no FROM uat_scenarios"
        ).fetchall()
        assert len(scenarios) >= 20
        assert len({row["scenario_key"] for row in scenarios}) == len(scenarios)

        returned_no = con.execute(
            "SELECT document_no FROM uat_scenarios "
            "WHERE scenario_key='M_WO_RETURNED_BY_REQUESTER'"
        ).fetchone()["document_no"]
        returned = con.execute(
            "SELECT status,accepted_date FROM jobs WHERE doc_no=?",
            (returned_no,),
        ).fetchone()
        assert returned["status"] == "O"
        assert returned["accepted_date"] is None
        assert con.execute(
            "SELECT 1 FROM events WHERE doc_no=? AND event='JOB_RETURNED'",
            (returned_no,),
        ).fetchone()

        stock_no = con.execute(
            "SELECT document_no FROM uat_scenarios "
            "WHERE scenario_key='M_WO_INITIAL_STOCK_CHECK_OVERDUE'"
        ).fetchone()["document_no"]
        stock_job = con.execute(
            "SELECT status,stock_checked FROM jobs WHERE doc_no=?",
            (stock_no,),
        ).fetchone()
        assert stock_job["status"] == "P"
        assert stock_job["stock_checked"] == 0

        ready_no = con.execute(
            "SELECT document_no FROM uat_scenarios "
            "WHERE scenario_key='M_WO_READY_NOT_STARTED'"
        ).fetchone()["document_no"]
        ready_job = con.execute(
            "SELECT status,stock_checked FROM jobs WHERE doc_no=?",
            (ready_no,),
        ).fetchone()
        assert ready_job["status"] == "P"
        assert ready_job["stock_checked"] == 1

        acceptance_no = con.execute(
            "SELECT document_no FROM uat_scenarios "
            "WHERE scenario_key='M_WO_AWAITING_REQUESTER_ACCEPTANCE'"
        ).fetchone()["document_no"]
        acceptance_job = con.execute(
            "SELECT status,accepted_date FROM jobs WHERE doc_no=?",
            (acceptance_no,),
        ).fetchone()
        assert acceptance_job["status"] == "C"
        assert acceptance_job["accepted_date"] is None

        assert con.execute("SELECT COUNT(*) FROM department_users").fetchone()[0] == 7
        assert con.execute(
            "SELECT COUNT(DISTINCT dept) FROM department_work_calendar"
        ).fetchone()[0] == 4

    # An existing file must not be overwritten without the explicit --force flag.
    rerun = subprocess.run(
        [sys.executable, str(generator), "--output", str(output)],
        cwd=project_root,
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert rerun.returncode != 0
    assert "Output already exists" in rerun.stderr
