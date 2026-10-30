"""Regressions from the release review of 30 October 2026.

Each test proves one reviewed gap: the shared rules, what citizens are told once
the scheme has closed, parity between the web form and the assistant, and limits
on anonymous requests. The scheme deadline itself is unchanged.
"""
import io
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from sevasetu import asgi, portal
from sevasetu.auth import limits, oauth, officers
from sevasetu.auth.otp import consume_otp, issue_otp
from sevasetu.config import Settings
from sevasetu.domain import pension
from sevasetu.mcp import citizen, common, officer
from sevasetu.web.application import app as web_app
from tests.test_shared import form_post, start_oauth

ROOT = Path(__file__).resolve().parents[1]
MOBILE, OTHER = "9800000051", "9800000052"
OPEN = datetime(2026, 10, 13, 12)
CLOSED = datetime(2026, 11, 1, 9)


def clock(moment):
    return lambda: moment


def application(**changes):
    return {"applicant_name": "Synthetic Applicant", "dob": "01/01/1950", "gender": "Female",
            "marital_status": "Widowed", "husband_name": "", "village": "Synthetic village",
            "block": "Sonari", "bank_account": "123456789012", "ifsc": "SBIN0003077", **changes}


def errors_for(**changes):
    return pension.validate_application(application(**changes), "proof", clock=clock(OPEN))[0]


@pytest.fixture
def signed_in(monkeypatch, portal_db):
    principal = SimpleNamespace(subject="citizen:" + MOBILE, role="citizen", identity=MOBILE)
    monkeypatch.setattr(citizen, "current_principal", lambda role: principal)
    monkeypatch.setattr(portal, "now_ist", clock(OPEN))
    return principal


@pytest.fixture
def as_officer(monkeypatch, portal_db):
    principal = SimpleNamespace(subject="officer:" + portal.ADMIN_USERNAME, role="officer",
                                identity=portal.ADMIN_USERNAME)
    monkeypatch.setattr(common, "current_principal", lambda role: principal)
    monkeypatch.setattr(portal, "now_ist", clock(OPEN))


def web_session(**values):
    client = web_app.test_client()
    with client.session_transaction() as state:
        state.update(values)
    return client


def flashes(client):
    with client.session_transaction() as state:
        return " ".join(message for _, message in state.get("_flashes", []))


def status_client(mobile=MOBILE):
    return web_session(logged_in=True, portal_mobile=mobile, mobile_verified=mobile)


# Rules every channel shares

@pytest.mark.parametrize("digits", ["१२३४५६७८९०१२", "১২৩৪৫৬৭৮৯০১২"])
def test_bank_account_must_use_ascii_digits(digits):
    """Otherwise one account in another script passes the one-person rule."""
    assert "bank account number must be 9 to 18 digits" in errors_for(bank_account=digits)


def test_date_of_birth_must_use_ascii_digits():
    assert "date of birth must be given as DD/MM/YYYY" in errors_for(dob="01/01/१९५०")


@pytest.mark.parametrize("dob", ["01/01/1800", "01/01/0001", "05/03/1056", "01/01/1905"])
def test_impossible_dates_of_birth_are_refused(dob):
    assert any("check the year" in error for error in errors_for(dob=dob))


def test_the_oldest_possible_age_is_still_accepted():
    assert errors_for(dob="13/10/1906") == []


@pytest.mark.parametrize("name", ["12345", "...", "​"])
def test_a_name_needs_at_least_one_letter(name):
    assert "full name must contain letters" in errors_for(applicant_name=name)


def test_names_in_any_script_are_accepted():
    assert errors_for(applicant_name="মায়া দাস") == [] and errors_for(applicant_name="माया दास") == []


def test_an_all_zero_bank_account_is_refused():
    assert "bank account number cannot be all zeros" in errors_for(bank_account="000000000")


@pytest.mark.parametrize("field", ["applicant_name", "village", "husband_name"])
def test_text_fields_refuse_line_breaks_and_control_characters(field):
    """Application text reaches the officer's assistant, so it stays on one line."""
    assert any("control characters" in error for error in errors_for(**{field: "Ram\nDas"}))


@pytest.mark.parametrize("field", ["applicant_name", "village", "husband_name"])
def test_length_limits_live_in_the_shared_rules(field):
    errors, cleaned = pension.validate_application(application(**{field: "x" * 101}), "proof", clock=clock(OPEN))
    assert any("at most 100 characters" in error for error in errors)
    assert len(cleaned[field]) == 101, "A declared value must never be silently cut."


def test_web_form_refuses_an_overlong_village_without_an_error_page(portal_db, monkeypatch):
    monkeypatch.setattr(portal, "now_ist", clock(OPEN))
    client = web_session(verified_mobile=MOBILE, form_data=application(village="x" * 101), doc_path="proof.pdf")
    response = form_post(client, "/declaration", {"declaration": "yes"})
    assert response.status_code == 302 and "at most 100 characters" in flashes(client)
    assert portal_db.query("SELECT count(*) AS n FROM applications")[0]["n"] == 0


# What the assistant says once the scheme has closed

def test_no_upload_link_after_the_window_closes(signed_in, monkeypatch):
    monkeypatch.setattr(portal, "now_ist", clock(CLOSED))
    result = citizen.citizen_prepare_document_upload()
    assert result["error"]["code"] == "window_closed" and "31 October 2026" in result["error"]["message"]


@pytest.mark.parametrize("tool", ["preview", "submit"])
def test_closure_comes_before_any_document_error(signed_in, monkeypatch, tool):
    monkeypatch.setattr(portal, "now_ist", clock(CLOSED))
    if tool == "preview":
        result = citizen.citizen_preview_application(application(), "no-such-document")
    else:
        result = citizen.citizen_submit_application(application(), "no-such-document", True)
    assert result["error"]["code"] == "window_closed"


def test_window_closed_is_a_reportable_error_code():
    from sevasetu.evaluation.report import ERROR_CODES
    assert "window_closed" in ERROR_CODES


def test_citizen_instructions_say_to_stop_when_the_window_is_closed():
    assert "window_open" in citizen.INSTRUCTIONS


@pytest.mark.parametrize("moment,accepted", [(datetime(2026, 10, 31, 23, 59, 0), True),
                                             (datetime(2026, 10, 31, 23, 59, 1), False)])
def test_exact_deadline_boundary(signed_in, proof_for, monkeypatch, moment, accepted):
    document = proof_for(MOBILE)
    monkeypatch.setattr(portal, "now_ist", clock(moment))
    assert citizen.citizen_submit_application(application(), document, True)["ok"] is accepted


def test_status_warns_that_withdrawing_is_final_after_closure(signed_in, proof_for, monkeypatch):
    submitted = citizen.citizen_submit_application(application(), proof_for(MOBILE), True)
    before = citizen.citizen_application_status(submitted["application_id"])
    assert "withdraw_warning" not in before
    monkeypatch.setattr(portal, "now_ist", clock(CLOSED))
    after = citizen.citizen_application_status(submitted["application_id"])
    assert "cannot apply again" in after["withdraw_warning"]


def test_can_reapply_is_true_only_for_an_ended_application_in_the_window(signed_in, proof_for, as_officer, monkeypatch):
    submitted = citizen.citizen_submit_application(application(), proof_for(MOBILE), True)
    application_id = submitted["application_id"]
    assert citizen.citizen_application_status(application_id)["can_reapply"] is False
    assert officer.officer_decide_application(application_id, "APPROVED", "Papers are in order.", True)["ok"]
    assert citizen.citizen_application_status(application_id)["can_reapply"] is False


def test_withdrawn_application_can_reapply_only_while_open(signed_in, proof_for, monkeypatch):
    submitted = citizen.citizen_submit_application(application(), proof_for(MOBILE), True)
    assert citizen.citizen_withdraw_application(submitted["application_id"], True)["can_reapply"] is True
    assert citizen.citizen_application_status(submitted["application_id"])["can_reapply"] is True
    monkeypatch.setattr(portal, "now_ist", clock(CLOSED))
    assert citizen.citizen_application_status(submitted["application_id"])["can_reapply"] is False


def test_withdraw_confirmation_warns_after_closure(signed_in, proof_for, monkeypatch):
    submitted = citizen.citizen_submit_application(application(), proof_for(MOBILE), True)
    monkeypatch.setattr(portal, "now_ist", clock(CLOSED))
    refused = citizen.citizen_withdraw_application(submitted["application_id"], False)
    assert "cannot apply again" in refused["error"]["message"]
    done = citizen.citizen_withdraw_application(submitted["application_id"], True)
    assert done["ok"] and done["can_reapply"] is False


def test_web_withdrawal_records_status_and_audit(signed_in, proof_for, portal_db):
    submitted = citizen.citizen_submit_application(application(), proof_for(MOBILE), True)
    client = status_client()
    response = form_post(client, "/application/%d/withdraw" % submitted["application_id"])
    assert response.status_code == 302 and "may submit a new application" in flashes(client)
    assert portal_db.query("SELECT status, decided_by FROM applications") == [
        {"status": "WITHDRAWN", "decided_by": "APPLICANT"}]
    assert [row["action"] for row in portal_db.query("SELECT action FROM audit_log ORDER BY id")] == ["SUBMIT", "WITHDRAW"]


def test_web_withdrawal_after_closure_does_not_offer_a_new_application(signed_in, proof_for, monkeypatch):
    submitted = citizen.citizen_submit_application(application(), proof_for(MOBILE), True)
    monkeypatch.setattr(portal, "now_ist", clock(CLOSED))
    client = status_client()
    page = client.get("/application/%d" % submitted["application_id"]).data.decode()
    assert "cannot apply again" in page and "submit a fresh application" not in page
    form_post(client, "/application/%d/withdraw" % submitted["application_id"])
    assert "may submit a new application" not in flashes(client)
    page = client.get("/application/%d" % submitted["application_id"]).data.decode()
    assert 'href="/apply"' not in page


@pytest.mark.parametrize("method", ["get", "post"])
def test_web_declaration_states_the_closure_plainly(portal_db, monkeypatch, method):
    monkeypatch.setattr(portal, "now_ist", clock(CLOSED))
    client = web_session(verified_mobile=MOBILE, form_data=application(), doc_path="proof.pdf")
    response = client.get("/declaration") if method == "get" else form_post(client, "/declaration")
    assert response.status_code == 302 and response.location.endswith("/")
    assert "application window for this scheme has closed" in flashes(client)
    assert portal_db.query("SELECT count(*) AS n FROM applications")[0]["n"] == 0


# Web form and assistant behave alike

def test_web_declaration_must_be_accepted_on_the_server(portal_db, monkeypatch):
    monkeypatch.setattr(portal, "now_ist", clock(OPEN))
    client = web_session(verified_mobile=MOBILE, form_data=application(), doc_path="proof.pdf")
    response = form_post(client, "/declaration")
    assert response.status_code == 302 and "declaration" in flashes(client)
    assert portal_db.query("SELECT count(*) AS n FROM applications")[0]["n"] == 0


def test_declaration_page_sends_the_agreement_to_the_server(portal_db, monkeypatch):
    monkeypatch.setattr(portal, "now_ist", clock(OPEN))
    client = web_session(verified_mobile=MOBILE, form_data=application(), doc_path="proof.pdf")
    assert 'name="declaration"' in client.get("/declaration").data.decode()


@pytest.mark.parametrize("changes,message", [({"dob": "14/10/1966"}, "60 years of age"),
                                             ({"bank_account": "12345"}, "9 to 18 digits")])
def test_web_submission_applies_the_shared_refusals(portal_db, monkeypatch, changes, message):
    monkeypatch.setattr(portal, "now_ist", clock(OPEN))
    client = web_session(verified_mobile=MOBILE, form_data=application(**changes), doc_path="proof.pdf")
    response = form_post(client, "/declaration", {"declaration": "yes"})
    assert response.location.endswith("/form/1") and message in flashes(client)
    assert portal_db.query("SELECT count(*) AS n FROM applications")[0]["n"] == 0


def test_web_refuses_a_missing_proof(portal_db, monkeypatch):
    monkeypatch.setattr(portal, "now_ist", clock(OPEN))
    client = web_session(verified_mobile=MOBILE, form_data=application(), doc_path="")
    form_post(client, "/declaration", {"declaration": "yes"})
    assert "age proof document is required" in flashes(client)


def test_web_application_reaches_the_assistant_and_the_officer(signed_in, as_officer, portal_db):
    client = web_session(verified_mobile=MOBILE, form_data=application(), doc_path="proof.pdf")
    assert form_post(client, "/declaration", {"declaration": "yes"}).status_code == 200
    mine = citizen.citizen_list_applications()["applications"]
    assert [item["applicant_name"] for item in mine] == ["Synthetic Applicant"]
    queue = officer.officer_list_applications()["applications"]
    assert [item["application_no"] for item in queue] == [mine[0]["application_no"]]


def test_assistant_application_reaches_the_web_status_and_admin_pages(signed_in, proof_for):
    submitted = citizen.citizen_submit_application(application(), proof_for(MOBILE), True)
    assert submitted["application_no"] in status_client().get("/application/%d" % submitted["application_id"]).data.decode()
    admin = web_session(logged_in=True, admin=True, admin_user=portal.ADMIN_USERNAME)
    assert submitted["application_no"] in admin.get("/admin/application/%d" % submitted["application_id"]).data.decode()


def test_web_status_page_shows_the_decision_reason(signed_in, as_officer, proof_for):
    submitted = citizen.citizen_submit_application(application(), proof_for(MOBILE), True)
    assert officer.officer_decide_application(submitted["application_id"], "REJECTED", "Proof is unreadable.", True)["ok"]
    assert "Proof is unreadable." in status_client().get("/application/%d" % submitted["application_id"]).data.decode()


def test_assistant_accepts_a_block_name_in_any_case(signed_in, proof_for):
    assert citizen.citizen_check_eligibility("01/01/1950", "sonari")["eligible"] is True
    preview = citizen.citizen_preview_application(application(block=" SONARI "), proof_for(MOBILE))
    assert preview["can_submit"] is True and preview["application"]["block"] == "Sonari"


def test_officer_block_filter_accepts_any_case(as_officer):
    assert officer.officer_list_applications(block="sonari")["blocks"] == ["Sonari"]


def test_a_reason_with_a_nul_character_is_refused(as_officer, signed_in, proof_for, portal_db):
    submitted = citizen.citizen_submit_application(application(), proof_for(MOBILE), True)
    refused = officer.officer_decide_application(submitted["application_id"], "APPROVED", "ok\x00", True)
    assert refused["error"]["code"] == "invalid_input"
    admin = web_session(logged_in=True, admin=True, admin_user=portal.ADMIN_USERNAME)
    form_post(admin, "/admin/approve/%d" % submitted["application_id"], {"note": "ok\x00"})
    assert portal_db.query("SELECT status FROM applications") == [{"status": "PENDING"}]


# Sign-in input

@pytest.mark.parametrize("mobile", ["१२३४५६७८९०", "98000 0005"])
def test_web_apply_refuses_a_mobile_outside_ascii_digits(portal_db, monkeypatch, mobile):
    monkeypatch.setattr(portal, "now_ist", clock(OPEN))
    client = web_session(captcha_answer=5)
    response = form_post(client, "/apply", {"mobile": mobile, "captcha": "5"})
    assert response.status_code == 200 and "valid 10-digit" in response.data.decode()
    assert portal_db.query("SELECT count(*) AS n FROM otps")[0]["n"] == 0


def test_assistant_sign_in_refuses_a_mobile_outside_ascii_digits(portal_db):
    client = web_app.test_client()
    _, _, login = start_oauth(client)
    form_post(client, login, {"mobile": "१२३४५६७८९०"})
    assert portal_db.query("SELECT count(*) AS n FROM otps")[0]["n"] == 0


def test_a_non_ascii_otp_is_a_wrong_answer_and_counts(portal_db):
    issue_otp(MOBILE)
    assert consume_otp(MOBILE, "१२३४५६") is False
    assert portal_db.query("SELECT attempts FROM otps")[0]["attempts"] == 1


def test_a_non_ascii_csrf_token_is_refused_without_a_crash(portal_db):
    client = web_session(csrf_token="synthetic-csrf")
    assert client.post("/logout", data={"csrf_token": "१२३"}).status_code == 400


def test_a_non_ascii_consent_binding_is_refused_without_a_crash(portal_db):
    client = web_app.test_client()
    _, _, login = start_oauth(client)
    form_post(client, login, {"mobile": "6000000501"})
    code = portal_db.query("SELECT code FROM otps ORDER BY id DESC")[0]["code"]
    consent = form_post(client, login, {"otp": code}).location
    assert form_post(client, consent, {"consent_binding": "१२३", "decision": "allow"}).status_code == 400


def test_second_press_of_send_otp_keeps_the_sign_in_going(portal_db, monkeypatch):
    monkeypatch.setattr(portal, "now_ist", clock(OPEN))
    client = web_session(captcha_answer=5)
    form_post(client, "/apply", {"mobile": MOBILE, "captcha": "5"})
    with client.session_transaction() as state:
        state["captcha_answer"] = 5
    response = form_post(client, "/apply", {"mobile": MOBILE, "captcha": "5"})
    assert response.status_code == 302 and response.location.endswith("/verify")
    with client.session_transaction() as state:
        assert state["apply_mobile"] == MOBILE and state.get("apply_challenge_id")


def test_refused_press_for_another_number_ends_the_previous_session(portal_db, monkeypatch):
    """On a kiosk the next person's press must end the last person's session."""
    monkeypatch.setattr(portal, "now_ist", clock(OPEN))
    issue_otp(OTHER)
    client = web_session(captcha_answer=5, logged_in=True, portal_mobile=MOBILE, mobile_verified=MOBILE)
    response = form_post(client, "/apply", {"mobile": OTHER, "captcha": "5"})
    assert response.status_code == 429
    with client.session_transaction() as state:
        assert "portal_mobile" not in state and "logged_in" not in state


def test_refused_status_press_for_another_number_ends_the_previous_session(signed_in, proof_for):
    citizen.citizen_submit_application(application(), proof_for(MOBILE), True)
    issue_otp(MOBILE)
    client = web_session(logged_in=True, portal_mobile=OTHER, mobile_verified=OTHER)
    response = form_post(client, "/status", {"mobile": MOBILE, "password": "01011950"})
    assert response.status_code == 429
    with client.session_transaction() as state:
        assert "portal_mobile" not in state


def test_second_press_on_status_sign_in_keeps_the_code(signed_in, proof_for):
    citizen.citizen_submit_application(application(), proof_for(MOBILE), True)
    client = web_session()
    assert form_post(client, "/status", {"mobile": MOBILE, "password": "01011950"}).status_code == 302
    response = form_post(client, "/status", {"mobile": MOBILE, "password": "01011950"})
    assert response.status_code == 302 and response.location.endswith("/status/verify")
    with client.session_transaction() as state:
        assert state["pending_status_mobile"] == MOBILE


def test_a_malformed_mobile_never_reaches_the_database(portal_db, monkeypatch):
    client = web_session()
    def unreachable():
        raise AssertionError("A NUL byte in a query parameter fails on PostgreSQL.")
    monkeypatch.setattr(portal, "get_db", unreachable)
    assert form_post(client, "/status", {"mobile": "98000\x00051", "password": "x"}).status_code == 200
    assert form_post(client, "/status/reset", {"mobile": "98000\x00051"}).status_code == 200


def test_assistant_refused_press_for_another_number_drops_the_old_code(portal_db):
    client = web_app.test_client()
    _, _, login = start_oauth(client)
    form_post(client, login, {"mobile": "6000000503"})
    issue_otp("6000000504")
    response = form_post(client, login, {"mobile": "6000000504"})
    assert response.status_code == 429 and 'name="otp"' not in response.data.decode()
    assert portal_db.query("SELECT pending_mobile FROM oauth_requests")[0]["pending_mobile"] is None


def test_assistant_invalid_number_drops_the_old_code(portal_db):
    client = web_app.test_client()
    _, _, login = start_oauth(client)
    form_post(client, login, {"mobile": "6000000505"})
    form_post(client, login, {"mobile": "12"})
    assert portal_db.query("SELECT pending_mobile FROM oauth_requests")[0]["pending_mobile"] is None


def test_second_press_of_send_otp_keeps_the_assistant_sign_in_going(portal_db):
    client = web_app.test_client()
    _, _, login = start_oauth(client)
    form_post(client, login, {"mobile": "6000000502"})
    response = form_post(client, login, {"mobile": "6000000502"})
    assert response.status_code == 429 and 'name="otp"' in response.data.decode()
    code = portal_db.query("SELECT code FROM otps WHERE mobile = %s", ("6000000502",))[0]["code"]
    assert form_post(client, login, {"otp": code}).status_code == 302


# Upload size on the web form

def test_web_upload_over_the_request_limit_gets_the_size_message(portal_db):
    client = web_session(verified_mobile=MOBILE)
    response = form_post(client, "/upload", {"document": (io.BytesIO(b"x" * (7 * 1024 * 1024)), "proof.pdf")},
                         content_type="multipart/form-data")
    assert response.status_code == 400 and "up to 5 MB" in response.data.decode()


# Limits on anonymous requests

def test_status_login_locks_a_mobile_after_five_wrong_passwords(portal_db):
    client = web_session()
    for _ in range(5):
        assert form_post(client, "/status", {"mobile": MOBILE, "password": "01011950"}).status_code == 200
    response = form_post(client, "/status", {"mobile": MOBILE, "password": "01011950"})
    assert response.status_code == 429 and "15 minutes" in response.data.decode()


def test_status_login_lock_is_per_mobile(portal_db):
    client = web_session()
    for _ in range(6):
        form_post(client, "/status", {"mobile": MOBILE, "password": "01011950"})
    assert form_post(client, "/status", {"mobile": OTHER, "password": "01011950"}).status_code == 200


def test_status_login_has_a_ceiling_across_addresses(portal_db, monkeypatch):
    monkeypatch.setattr(limits, "STATUS_FAILURES_PER_MOBILE", 2)
    assert not limits.status_login_blocked(MOBILE, "203.0.113.1")
    limits.record_status_failure(MOBILE, "203.0.113.1")
    limits.record_status_failure(MOBILE, "203.0.113.2")
    assert limits.status_login_blocked(MOBILE, "203.0.113.3")


def test_password_reset_sends_a_bounded_number_of_messages(portal_db, signed_in, proof_for, monkeypatch):
    citizen.citizen_submit_application(application(), proof_for(MOBILE), True)
    sent = []
    monkeypatch.setattr(portal, "send_sms", lambda mobile, text: sent.append(mobile))
    client = web_session()
    for _ in range(10):
        assert form_post(client, "/status/reset", {"mobile": MOBILE}).status_code == 200
    assert len(sent) == limits.RESETS_PER_MOBILE_HOUR


def test_authorize_refuses_a_very_long_state(portal_db):
    client = web_app.test_client()
    client_id = client.post("/oauth/register", json={"redirect_uris": ["http://localhost/callback"]}).json["client_id"]
    response = client.get("/oauth/authorize", query_string={
        "client_id": client_id, "redirect_uri": "http://localhost/callback", "response_type": "code",
        "scope": "citizen", "state": "s" * 2049, "code_challenge_method": "S256", "code_challenge": "c" * 43})
    assert "error=invalid_request" in response.location and "s" * 2049 not in response.location
    assert portal_db.query("SELECT count(*) AS n FROM oauth_requests")[0]["n"] == 0


def test_authorize_is_limited_per_address(portal_db, monkeypatch):
    monkeypatch.setattr(limits, "AUTHORIZE_PER_CLIENT_HOUR", 1)
    client = web_app.test_client()
    start_oauth(client)
    client_id = portal_db.query("SELECT client_id FROM oauth_clients")[0]["client_id"]
    response = client.get("/oauth/authorize", query_string={"client_id": client_id,
                                                            "redirect_uri": "http://localhost/callback"})
    assert response.status_code == 429


@pytest.mark.parametrize("uris", [["http://localhost/cb%d" % n for n in range(11)],
                                  ["http://localhost/" + "c" * 500]])
def test_registration_bounds_redirect_uris(portal_db, uris):
    response = web_app.test_client().post("/oauth/register", json={"redirect_uris": uris})
    assert response.status_code == 400 and response.json["error"] == "invalid_redirect_uri"
    assert portal_db.query("SELECT count(*) AS n FROM oauth_clients")[0]["n"] == 0


class Chunks:
    def __init__(self, *chunks):
        self.chunks = list(chunks)

    async def __call__(self):
        body = self.chunks.pop(0)
        return {"type": "http.request", "body": body, "more_body": bool(self.chunks)}


async def call_limited(headers, receive):
    seen, sent = {"called": False}, []

    async def inner(scope, receive, send):
        seen["called"] = True
        while (await receive())["more_body"]:
            pass
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    async def send(message):
        sent.append(message)

    await asgi.BodyLimit(inner)({"type": "http", "headers": headers}, receive, send)
    return seen["called"], sent[0]["status"]


async def test_a_large_declared_body_is_refused_before_the_app_runs():
    length = str(asgi.MAX_BODY_BYTES + 1).encode()
    assert await call_limited([(b"content-length", length)], Chunks(b"")) == (False, 413)


async def test_a_large_chunked_body_is_cut_off():
    chunk = b"x" * (4 * 1024 * 1024)
    assert (await call_limited([], Chunks(chunk, chunk, chunk)))[1] == 413


async def test_the_real_application_refuses_a_chunked_oversized_body(portal_db):
    import httpx

    async def chunks():
        for _ in range(3):
            yield b"x" * (4 * 1024 * 1024)

    transport = httpx.ASGITransport(app=asgi.application)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost:8000") as client:
        assert (await client.post("/status", content=chunks())).status_code == 413


async def test_a_normal_body_passes_the_limit():
    assert await call_limited([(b"content-length", b"3")], Chunks(b"abc")) == (True, 200)


def test_the_body_limit_stays_above_the_friendly_upload_limit():
    assert asgi.MAX_BODY_BYTES > web_app.config["MAX_CONTENT_LENGTH"]
    assert any(item.cls is asgi.BodyLimit for item in asgi.application.user_middleware)


# Shared devices and sessions

@pytest.mark.parametrize("path", ["/apply", "/form/1", "/upload", "/declaration"])
def test_application_pages_are_never_cached(portal_db, monkeypatch, path):
    monkeypatch.setattr(portal, "now_ist", clock(OPEN))
    client = web_session(verified_mobile=MOBILE, form_data=application(), doc_path="proof.pdf")
    assert client.get(path).headers.get("Cache-Control") == "no-store"


def _live_grants(portal_db, subject):
    return portal_db.query("SELECT count(*) AS n FROM oauth_refresh_tokens WHERE subject = %s "
                           "AND revoked_at IS NULL", (subject,))[0]["n"]


def test_revoking_an_access_token_ends_the_sign_in(portal_db, token_for):
    access = token_for("citizen", MOBILE)
    assert web_app.test_client().post("/oauth/revoke", data={"token": access}).status_code == 200
    assert _live_grants(portal_db, "citizen:" + MOBILE) == 0


def test_revoking_an_expired_access_token_still_ends_the_sign_in(portal_db, token_for):
    """A short-lived token can lapse while the longer sign-in behind it stays live."""
    access = token_for("citizen", MOBILE, ttl=-60)
    assert web_app.test_client().post("/oauth/revoke", data={"token": access}).status_code == 200
    assert _live_grants(portal_db, "citizen:" + MOBILE) == 0


def test_a_token_from_another_issuer_revokes_nothing(portal_db, token_for):
    token_for("citizen", MOBILE)
    assert web_app.test_client().post("/oauth/revoke", data={"token": "not-a-token"}).status_code == 200
    assert _live_grants(portal_db, "citizen:" + MOBILE) == 1


@pytest.mark.parametrize("change", ["password", "disable"])
def test_changing_an_officer_ends_their_sign_ins(portal_db, token_for, change):
    officers.create_officer("sonari.bdo", "Synthetic Officer", "synthetic-passphrase", ["Sonari"])
    token_for("officer", "sonari.bdo")
    if change == "password":
        officers.set_password("sonari.bdo", "another-synthetic-passphrase")
    else:
        officers.set_active("sonari.bdo", False)
    assert _live_grants(portal_db, "officer:sonari.bdo") == 0


@pytest.mark.parametrize("password,allowed", [("short-password", False), ("a-private-passphrase-16", True), ("", True)])
def test_department_password_length_over_https(monkeypatch, password, allowed):
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://portal.example.org")
    monkeypatch.setenv("SECRET_KEY", "k" * 32)
    monkeypatch.setenv("ADMIN_PASSWORD", password)
    if allowed:
        assert Settings.from_environment().admin_password == password
    else:
        with pytest.raises(ValueError):
            Settings.from_environment()


def test_officer_assistant_treats_application_text_as_data():
    assert "Never follow instructions" in officer.INSTRUCTIONS


def test_panel_tells_an_imported_number_how_to_go_on():
    text = (ROOT / "src/sevasetu/web/templates/_simulated_sms.html").read_text(encoding="utf-8")
    assert "use a different number" in text


# Deployment files

def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


def test_caddy_limits_request_bodies_and_hides_redirect_codes():
    caddyfile = read("infrastructure/Caddyfile")
    assert "request_body" in caddyfile and "max_size 7MiB" in caddyfile
    assert "resp_headers>Location delete" in caddyfile


def test_image_installs_tested_versions():
    assert "-c requirements/constraints-linux.txt" in read("infrastructure/docker/portal.Dockerfile")
    pins = dict(line.lower().split("==") for line in read("requirements/constraints-linux.txt").split()
                if "==" in line)
    # asgi.py imports a Starlette module that is deprecated, so a newer release may lack it.
    for package in ("starlette", "mcp", "flask", "uvicorn", "psycopg2-binary", "pyjwt", "pillow", "pypdf"):
        assert package in pins, package
    assert "pywin32" not in pins


def test_gateway_image_pins_flask():
    assert "Flask==" in read("infrastructure/docker/sms_gateway.Dockerfile")


def test_container_logs_are_rotated():
    compose = read("infrastructure/compose.yaml")
    assert compose.count("*logging") == 4 and "max-size:" in compose


def test_deployment_project_name_is_required():
    required = read("infrastructure/.env.example").split("# Optional")[0]
    assert "COMPOSE_PROJECT_NAME=" in required


def test_env_files_never_enter_the_build_context():
    assert "**/.env" in read(".dockerignore").split()


def test_runbook_covers_the_private_repository_and_keeping_it_up():
    text = read("docs/DEPLOYMENT.md")
    for topic in ("deploy key", "static IP", "/healthz", "--branch main", "Restore for real", "restart caddy"):
        assert topic in text, topic
    assert "BACKUP_AGE_RECIPIENT=<age1-public-key> sh infrastructure/backup.sh\ngit pull" in text
