"""Regressions for findings from the independent functional review."""
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from mcp.server.fastmcp import FastMCP
from mcp.types import CallToolResult

from sevasetu import portal
from sevasetu.auth import limits
from sevasetu.config import Settings
from sevasetu.mcp import citizen, common, officer

MOBILE = "9800000031"


@pytest.fixture
def as_citizen(monkeypatch, portal_db):
    principal = SimpleNamespace(subject="citizen:" + MOBILE, role="citizen", identity=MOBILE)
    monkeypatch.setattr(citizen, "current_principal", lambda role: principal)
    monkeypatch.setattr(portal, "now_ist", lambda: datetime(2026, 10, 13, 12))


async def test_null_optional_arguments_are_accepted_through_the_sdk(as_citizen, proof_for):
    server = FastMCP("nulls")
    citizen.register_tools(server)
    data = {"applicant_name": "Synthetic Applicant", "dob": "01/01/1950", "village": "Synthetic village",
            "block": "Sonari", "bank_account": "123456789012",
            "ifsc": None, "gender": None, "marital_status": None, "husband_name": None}
    preview = await server.call_tool("citizen_preview_application", {"data": data, "document_id": proof_for(MOBILE)})
    assert not isinstance(preview, CallToolResult) and preview[1]["can_submit"] is True
    status = await server.call_tool("citizen_application_status", {"application_id": 1, "application_no": None})
    assert isinstance(status, CallToolResult) and status.structuredContent["error"]["code"] == "not_found"


def _otp_counter(portal_db):
    rows = portal_db.query("SELECT hits FROM request_counters WHERE counter_key = %s", ("otp-client:203.0.113.5",))
    return rows[0]["hits"] if rows else 0


def test_cooldown_refusals_do_not_use_the_kiosk_allowance(portal_db):
    assert limits.issue_limited_otp("6000000301", "203.0.113.5") is not None
    for _ in range(3):
        assert limits.issue_limited_otp("6000000301", "203.0.113.5") is None
    assert _otp_counter(portal_db) == 1


def test_client_allowance_refuses_without_issuing(portal_db, monkeypatch):
    monkeypatch.setattr(limits, "OTP_SENDS_PER_CLIENT_HOUR", 1)
    assert limits.issue_limited_otp("6000000302", "203.0.113.5") is not None
    assert limits.issue_limited_otp("6000000303", "203.0.113.5") is None
    assert portal_db.query("SELECT count(*) AS n FROM otps")[0]["n"] == 1


def test_queue_lists_decidable_cases_before_overdue_ones(portal_db, monkeypatch):
    now = datetime(2026, 10, 20, 12)
    monkeypatch.setattr(portal, "now_ist", lambda: now)
    principal = SimpleNamespace(subject="officer:" + portal.ADMIN_USERNAME, role="officer", identity=portal.ADMIN_USERNAME)
    monkeypatch.setattr(common, "current_principal", lambda role: principal)
    ids = {}
    with common.transaction() as (_, cur):
        for name, age in (("overdue", 20), ("fresh", 3), ("older_fresh", 10)):
            cur.execute("INSERT INTO applications (application_no, block, status, submitted_at) "
                        "VALUES (%s,'Sonari','PENDING',%s) RETURNING id", (name, now - timedelta(days=age)))
            ids[name] = cur.fetchone()[0]
    queue = officer.officer_list_applications()["applications"]
    assert [item["application_id"] for item in queue] == [ids["older_fresh"], ids["fresh"], ids["overdue"]]
    assert queue[-1]["can_decide"] is False


@pytest.mark.parametrize("name", ["", "x" * 41])
def test_department_username_must_fit_audit_columns(monkeypatch, name):
    monkeypatch.setenv("ADMIN_USERNAME", name)
    with pytest.raises(ValueError):
        Settings.from_environment()
