"""Citizen workflow checks against the portal database adapter (no containers)."""

import asyncio
from datetime import datetime
from types import SimpleNamespace

import pytest
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError as SDKToolError

from sevasetu import portal
from sevasetu.mcp import citizen


MOBILE = "9800000001"
OTHER_MOBILE = "9800000002"
# Captured at import, before fixtures replace it with a no-op.
REAL_SEND_SMS = portal.send_sms


@pytest.fixture(autouse=True)
def citizen_identity(monkeypatch):
    principal = SimpleNamespace(subject="citizen:" + MOBILE, role="citizen", identity=MOBILE)

    def signed_in(role):
        assert role == "citizen"
        return principal

    monkeypatch.setattr(citizen, "current_principal", signed_in)
    monkeypatch.setattr(portal, "now_ist", lambda: datetime(2026, 10, 13, 12))


@pytest.fixture
def data():
    return {
        "applicant_name": "মায়া দাস",
        "dob": "13/10/1966",
        "gender": "Female",
        "marital_status": "Widowed",
        "husband_name": "",
        "village": "Char village",
        "block": "Sonari",
        "bank_account": "1234-5678 9012",
        "ifsc": "sbin 0003077",
    }


def db_rows(portal_db, sql, params=()):
    connection = portal_db()
    cursor = connection.cursor()
    try:
        cursor.execute(sql, params)
        rows = cursor.fetchall()
        connection.commit()
        return rows
    finally:
        cursor.close()
        connection.close()


def submit(data, proof_for):
    result = citizen.citizen_submit_application(data, proof_for(MOBILE), declaration_confirmed=True)
    assert result["ok"], result
    return result


def test_citizen_tools_have_separate_safe_input_contract():
    server = FastMCP("Citizen tool contract")
    citizen.register_tools(server)
    tools = asyncio.run(server.list_tools())
    expected = {
        "citizen_scheme_info", "citizen_check_eligibility", "citizen_prepare_document_upload",
        "citizen_preview_application", "citizen_submit_application", "citizen_list_applications",
        "citizen_application_status", "citizen_withdraw_application",
    }
    assert {tool.name for tool in tools} == expected
    forbidden = {"mobile", "otp", "password", "bearer", "token", "doc_path", "upload_url"}
    for tool in tools:
        assert not (set(tool.inputSchema.get("properties", {})) & forbidden)
    schemas = {tool.name: tool.inputSchema for tool in tools}
    assert schemas["citizen_submit_application"]["properties"]["declaration_confirmed"]["default"] is False
    assert schemas["citizen_withdraw_application"]["properties"]["confirmed"]["default"] is False


def test_sdk_rejects_coerced_confirmation_and_ids(data, proof_for, portal_db):
    server = FastMCP("Citizen strict inputs")
    citizen.register_tools(server)
    document_id = proof_for(MOBILE)
    for confirmation in ("yes", 1):
        with pytest.raises(SDKToolError, match="valid boolean"):
            asyncio.run(server.call_tool("citizen_submit_application", {
                "data": data, "document_id": document_id,
                "declaration_confirmed": confirmation,
            }))
    first = citizen.citizen_submit_application(data, document_id, declaration_confirmed=True)
    with pytest.raises(SDKToolError, match="valid boolean"):
        asyncio.run(server.call_tool("citizen_withdraw_application", {
            "application_id": first["application_id"], "confirmed": "yes",
        }))
    with pytest.raises(SDKToolError, match="valid integer"):
        asyncio.run(server.call_tool("citizen_withdraw_application", {
            "application_id": True, "confirmed": True,
        }))
    assert db_rows(portal_db, "SELECT status FROM applications WHERE id = %s", (first["application_id"],)) == [("PENDING",)]


def test_initial_age_check_uses_exact_birthday(portal_db):
    at_sixty = citizen.citizen_check_eligibility("13/10/1966", "Sonari")
    tomorrow = citizen.citizen_check_eligibility("14/10/1966", "Sonari")
    assert at_sixty["eligible"] and at_sixty["age"] == 60
    assert not tomorrow["eligible"] and tomorrow["age"] == 59
    assert db_rows(portal_db, "SELECT count(*) FROM applications")[0][0] == 0


def test_preview_is_read_only_and_submission_creates_portal_record(data, proof_for, portal_db):
    document_id = proof_for(MOBILE)
    preview = citizen.citizen_preview_application(data, document_id)
    assert preview["ok"] and preview["can_submit"]
    assert preview["application"]["bank_account"] == "123456789012"
    assert preview["application"]["ifsc"] == "SBIN0003077"
    assert "doc_path" not in preview["application"]
    assert "I hereby declare" in preview["declaration"]
    assert db_rows(portal_db, "SELECT count(*) FROM applications")[0][0] == 0

    result = citizen.citizen_submit_application(data, document_id, declaration_confirmed=True)
    assert result["ok"] and result["status"] == "PENDING"
    application_id = result["application_id"]
    assert db_rows(
        portal_db,
        "SELECT mobile, applicant_name, bank_account, ifsc, status FROM applications WHERE id = %s",
        (application_id,),
    ) == [(MOBILE, data["applicant_name"], "123456789012", "SBIN0003077", "PENDING")]
    assert db_rows(portal_db, "SELECT count(*) FROM portal_users WHERE mobile = %s", (MOBILE,))[0][0] == 1
    assert db_rows(portal_db, "SELECT action, actor FROM audit_log WHERE application_id = %s", (application_id,)) == [("SUBMIT", "applicant:" + MOBILE)]
    status = citizen.citizen_application_status(application_id)
    assert status["application"]["application_no"] == result["application_no"]
    assert status["history"][0]["action"] == "SUBMIT"


@pytest.mark.parametrize("confirmation", [False, None, "yes", 1])
def test_submission_requires_literal_explicit_declaration(data, proof_for, portal_db, confirmation):
    result = citizen.citizen_submit_application(data, proof_for(MOBILE), declaration_confirmed=confirmation)
    assert result["error"]["code"] == "confirmation_required"
    assert db_rows(portal_db, "SELECT count(*) FROM applications")[0][0] == 0


def test_optional_ifsc_gender_and_husband_name_follow_portal_rules(data, proof_for, portal_db):
    for field in ("ifsc", "gender", "husband_name", "marital_status"):
        data.pop(field)
    result = submit(data, proof_for)
    assert db_rows(
        portal_db,
        "SELECT ifsc, gender, husband_name, marital_status FROM applications WHERE id = %s",
        (result["application_id"],),
    ) == [("", "", "", "")]


@pytest.mark.parametrize("field,value", [
    ("dob", "14/10/1966"),
    ("dob", "31/02/1960"),
    ("bank_account", "12345"),
    ("ifsc", "INVALIDIFSC"),
    ("village", ""),
])
def test_portal_validation_failures_create_no_application(data, proof_for, portal_db, field, value):
    data[field] = value
    result = citizen.citizen_submit_application(data, proof_for(MOBILE), declaration_confirmed=True)
    assert result["error"]["code"] == "validation_failed"
    assert db_rows(portal_db, "SELECT count(*) FROM applications")[0][0] == 0


def test_closed_window_blocks_preview_and_submission(data, proof_for, portal_db, monkeypatch):
    monkeypatch.setattr(portal, "now_ist", lambda: datetime(2026, 11, 1))
    document_id = proof_for(MOBILE)
    preview = citizen.citizen_preview_application(data, document_id)
    assert not preview["can_submit"]
    assert "the application window has closed" in preview["errors"]
    result = citizen.citizen_submit_application(data, document_id, declaration_confirmed=True)
    assert result["error"]["code"] == "validation_failed"
    assert db_rows(portal_db, "SELECT count(*) FROM applications")[0][0] == 0


@pytest.mark.parametrize("status", ["PENDING", "APPROVED", "DEEMED_APPROVED"])
def test_active_application_blocks_repeat_submission(data, proof_for, portal_db, status):
    first = submit(data, proof_for)
    db_rows(portal_db, "UPDATE applications SET status = %s WHERE id = %s RETURNING id", (status, first["application_id"]))
    second = citizen.citizen_submit_application(data, proof_for(MOBILE), declaration_confirmed=True)
    assert second["error"]["code"] == "active_application_exists"
    assert db_rows(portal_db, "SELECT count(*) FROM applications")[0][0] == 1
    assert not citizen.citizen_check_eligibility(data["dob"], data["block"])["eligible"]


def test_citizen_cannot_supply_identity_or_server_owned_fields(data, proof_for, portal_db):
    for field, value in (("mobile", OTHER_MOBILE), ("doc_path", "C:/private.pdf"), ("status", "APPROVED")):
        malicious = {**data, field: value}
        result = citizen.citizen_submit_application(malicious, proof_for(MOBILE), declaration_confirmed=True)
        assert result["error"]["code"] == "invalid_input"
    assert db_rows(portal_db, "SELECT count(*) FROM applications")[0][0] == 0


@pytest.mark.parametrize("field,value", [
    ("village", "x" * 101),
    ("gender", "x" * 11),
    ("applicant_name", "x" * 101),
    ("husband_name", "x" * 101),
    ("block", ["Sonari"]),
    ("dob", 19661013),
    ("village", "bad\x00value"),
])
def test_malformed_or_oversized_fields_are_safe_errors(data, proof_for, portal_db, field, value):
    data[field] = value
    result = citizen.citizen_submit_application(data, proof_for(MOBILE), declaration_confirmed=True)
    assert result["error"]["code"] == "invalid_input"
    assert db_rows(portal_db, "SELECT count(*) FROM applications")[0][0] == 0


def test_foreign_document_cannot_be_used_for_preview_or_submission(data, proof_for, portal_db):
    foreign_document_id = proof_for(OTHER_MOBILE)
    assert not citizen.citizen_preview_application(data, foreign_document_id)["ok"]
    assert not citizen.citizen_submit_application(data, foreign_document_id, declaration_confirmed=True)["ok"]
    assert db_rows(portal_db, "SELECT count(*) FROM applications")[0][0] == 0


def test_nonpilot_block_is_blocked_without_writing(data, proof_for, portal_db):
    data["block"] = "Borgaon"
    assert citizen.citizen_check_eligibility(data["dob"], data["block"])["error"]["code"] == "unsupported_block"
    assert citizen.citizen_preview_application(data, proof_for(MOBILE))["error"]["code"] == "unsupported_block"
    assert citizen.citizen_submit_application(data, proof_for(MOBILE), declaration_confirmed=True)["error"]["code"] == "unsupported_block"
    assert db_rows(portal_db, "SELECT count(*) FROM applications")[0][0] == 0


def test_ownership_blocks_listing_status_and_withdrawal(data, proof_for, portal_db, monkeypatch):
    first = submit(data, proof_for)
    monkeypatch.setattr(citizen, "current_principal", lambda role: SimpleNamespace(identity=OTHER_MOBILE))
    assert citizen.citizen_list_applications()["applications"] == []
    assert citizen.citizen_application_status(first["application_id"])["error"]["code"] == "not_found"
    assert citizen.citizen_withdraw_application(first["application_id"], confirmed=True)["error"]["code"] == "not_withdrawable"
    assert db_rows(portal_db, "SELECT status FROM applications WHERE id = %s", (first["application_id"],)) == [("PENDING",)]
    assert db_rows(portal_db, "SELECT count(*) FROM audit_log WHERE application_id = %s", (first["application_id"],))[0][0] == 1


def test_own_status_is_readable_outside_pilot_but_actions_are_not(data, proof_for, portal_db):
    first = submit(data, proof_for)
    db_rows(portal_db, "UPDATE applications SET block = %s WHERE id = %s RETURNING id", ("Borgaon", first["application_id"]))
    assert [a["block"] for a in citizen.citizen_list_applications()["applications"]] == ["Borgaon"]
    status = citizen.citizen_application_status(first["application_id"])
    assert status["ok"] and status["assistant_can_withdraw"] is False
    assert citizen.citizen_withdraw_application(first["application_id"], confirmed=True)["error"]["code"] == "not_withdrawable"
    assert citizen.citizen_submit_application(data, proof_for(MOBILE), declaration_confirmed=True)["error"]["code"] == "active_application_exists"


def test_confirmed_withdrawal_enables_fresh_application(data, proof_for, portal_db):
    first = submit(data, proof_for)
    unconfirmed = citizen.citizen_withdraw_application(first["application_id"])
    assert unconfirmed["error"]["code"] == "confirmation_required"
    assert db_rows(portal_db, "SELECT status FROM applications WHERE id = %s", (first["application_id"],)) == [("PENDING",)]
    withdrawn = citizen.citizen_withdraw_application(first["application_id"], confirmed=True)
    assert withdrawn["ok"] and withdrawn["status"] == "WITHDRAWN"
    assert db_rows(portal_db, "SELECT action FROM audit_log WHERE application_id = %s ORDER BY id", (first["application_id"],)) == [("SUBMIT",), ("WITHDRAW",)]
    assert citizen.citizen_withdraw_application(first["application_id"], confirmed=True)["error"]["code"] == "not_withdrawable"
    second = submit(data, proof_for)
    assert second["application_id"] != first["application_id"]


@pytest.mark.parametrize("status", ["APPROVED", "DEEMED_APPROVED", "REJECTED"])
def test_decided_application_cannot_be_withdrawn(data, proof_for, portal_db, status):
    first = submit(data, proof_for)
    db_rows(portal_db, "UPDATE applications SET status = %s WHERE id = %s RETURNING id", (status, first["application_id"]))
    result = citizen.citizen_withdraw_application(first["application_id"], confirmed=True)
    assert result["error"]["code"] == "not_withdrawable"
    assert db_rows(portal_db, "SELECT status FROM applications WHERE id = %s", (first["application_id"],)) == [(status,)]


def test_submission_and_withdrawal_roll_back_if_audit_fails(data, proof_for, portal_db, monkeypatch):
    original_audit = portal.write_audit

    def broken_audit(*args, **kwargs):
        raise RuntimeError("private database connection details")

    monkeypatch.setattr(portal, "write_audit", broken_audit)
    failed_submit = citizen.citizen_submit_application(data, proof_for(MOBILE), declaration_confirmed=True)
    assert not failed_submit["ok"]
    assert "private database" not in str(failed_submit)
    assert db_rows(portal_db, "SELECT count(*) FROM applications")[0][0] == 0
    assert db_rows(portal_db, "SELECT count(*) FROM portal_users")[0][0] == 0

    monkeypatch.setattr(portal, "write_audit", original_audit)
    first = submit(data, proof_for)
    monkeypatch.setattr(portal, "write_audit", broken_audit)
    failed_withdrawal = citizen.citizen_withdraw_application(first["application_id"], confirmed=True)
    assert not failed_withdrawal["ok"]
    assert db_rows(portal_db, "SELECT status FROM applications WHERE id = %s", (first["application_id"],)) == [("PENDING",)]


def test_pagination_is_stable_and_rejects_invalid_bounds(data, proof_for, portal_db):
    first = submit(data, proof_for)
    citizen.citizen_withdraw_application(first["application_id"], confirmed=True)
    second = submit(data, proof_for)
    page = citizen.citizen_list_applications(limit=1)
    assert [item["application_id"] for item in page["applications"]] == [second["application_id"]]
    assert page["has_more"] and page["next_offset"] == 1
    last = citizen.citizen_list_applications(limit=1, offset=page["next_offset"])
    assert [item["application_id"] for item in last["applications"]] == [first["application_id"]]
    assert not last["has_more"] and last["next_offset"] is None
    for limit, offset in ((0, 0), (101, 0), (1, -1), (True, 0), (1, 1000001)):
        assert citizen.citizen_list_applications(limit, offset)["error"]["code"] == "invalid_input"


@pytest.fixture
def sent_sms(monkeypatch, portal_db):
    sent = []

    def record(mobile, text):
        # A separate connection sees only committed rows.
        committed = db_rows(portal_db, "SELECT count(*) FROM applications WHERE mobile = %s", (mobile,))[0][0]
        sent.append({"to": mobile, "text": text, "committed_applications": committed})

    monkeypatch.setattr(portal, "send_sms", record)
    return sent


def test_submission_sends_the_web_channels_received_sms_after_commit(data, proof_for, sent_sms):
    result = submit(data, proof_for)
    assert sent_sms == [{
        "to": MOBILE,
        "text": "Sewa Setu: application %s received. Track at the status portal with mobile no. "
                "and password (DOB as DDMMYYYY)." % result["application_no"],
        "committed_applications": 1,
    }]
    assert "An SMS confirms it." in result["next_steps"]


def test_refused_submission_sends_no_sms(data, proof_for, sent_sms, monkeypatch):
    document_id = proof_for(MOBILE)
    assert citizen.citizen_submit_application(data, document_id)["error"]["code"] == "confirmation_required"
    too_young = {**data, "dob": "14/10/1966"}
    assert citizen.citizen_submit_application(too_young, document_id, True)["error"]["code"] == "validation_failed"
    submit(data, proof_for)
    sent_sms.clear()
    repeat = citizen.citizen_submit_application(data, proof_for(MOBILE), True)
    assert repeat["error"]["code"] == "active_application_exists"
    other = SimpleNamespace(subject="citizen:" + OTHER_MOBILE, role="citizen", identity=OTHER_MOBILE)
    monkeypatch.setattr(citizen, "current_principal", lambda role: other)
    same_person = citizen.citizen_submit_application(data, proof_for(OTHER_MOBILE), True)
    assert same_person["error"]["code"] == "duplicate_beneficiary"
    assert sent_sms == []


def test_unexpected_sms_error_after_commit_still_reports_success(data, proof_for, portal_db, monkeypatch, caplog):
    def broken(*args, **kwargs):
        raise RuntimeError("synthetic notifier fault")

    monkeypatch.setattr(portal, "send_sms", broken)
    result = submit(data, proof_for)
    assert result["status"] == "PENDING"
    assert db_rows(portal_db, "SELECT count(*) FROM applications")[0][0] == 1
    assert "sms_delivery_failed" in caplog.text


def test_sms_gateway_failure_does_not_fail_submission(data, proof_for, portal_db, monkeypatch, caplog):
    import requests

    def unreachable(*args, **kwargs):
        raise requests.ConnectionError("synthetic gateway outage")

    monkeypatch.setattr(portal, "send_sms", REAL_SEND_SMS)
    monkeypatch.setattr(portal.requests, "post", unreachable)
    result = submit(data, proof_for)
    assert result["status"] == "PENDING"
    assert db_rows(portal_db, "SELECT status FROM applications WHERE id = %s", (result["application_id"],)) == [("PENDING",)]
    assert "sms_delivery_failed" in caplog.text
