"""Simulated SMS panel (D1): testers read only their own browser's OTP messages."""
import re
import time
from datetime import datetime
from urllib.parse import parse_qs, urlparse

import pytest
import requests

from sevasetu import portal
from sevasetu.auth import oauth, simulated_sms
from sevasetu.config import Settings
from sevasetu.web.application import app as web_app
from tests.test_shared import form_post, start_oauth

MOBILE = "6000000501"
OTHER_MOBILE = "6000000502"
IMPORTED_MOBILE = "6000000503"
IMPORTED_BEFORE = datetime(2026, 10, 1)


class FakeGateway:
    """Stands in for the internal simulator's send and inbox API."""

    RequestException = requests.RequestException

    def __init__(self):
        self.messages = []
        self.queries = []
        self.down = False

    def send(self, mobile, text, delivered=True, age_seconds=0):
        sent = time.time() - age_seconds
        self.messages.append({"id": len(self.messages) + 1, "to": mobile, "text": text,
                              "sent_at": sent, "delivery_at": sent if delivered else sent + 3})

    def get(self, url, params=None, timeout=None):
        self.queries.append((url, dict(params or {})))
        if self.down:
            raise requests.ConnectionError("gateway down")
        assert url == portal.SMS_GATEWAY_URL + "/api/messages" and timeout
        now = time.time()
        rows = [{"id": m["id"], "to": m["to"], "delivered": now >= m["delivery_at"],
                 "text": m["text"] if now >= m["delivery_at"] else None,
                 "sent_at": m["sent_at"], "delivery_at": m["delivery_at"]}
                for m in self.messages if m["to"] == params["to"]]
        return FakeResponse({"messages": rows})


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


@pytest.fixture
def gateway(portal_db, monkeypatch):
    fake = FakeGateway()
    monkeypatch.setattr(portal, "SMS_SIMULATED", True)
    monkeypatch.setattr(portal, "SMS_SIMULATED_IMPORTED_BEFORE", IMPORTED_BEFORE)
    monkeypatch.setattr(portal, "send_sms", fake.send)
    monkeypatch.setattr(portal, "now_ist", lambda: datetime(2026, 10, 13, 12))
    monkeypatch.setattr(simulated_sms, "requests", fake)
    return fake


def request_apply_otp(client, mobile):
    client.get("/apply")
    with client.session_transaction() as session:
        answer = session["captcha_answer"]
    response = form_post(client, "/apply", {"mobile": mobile, "captcha": str(answer)})
    assert response.status_code == 302 and response.location.endswith("/verify")


def shown_codes(page):
    return re.findall(r"Your Sewa Setu OTP is (\d{6})", page)


def add_imported_application(portal_db, mobile, submitted_at, doc_path=None):
    connection = portal_db()
    cursor = connection.cursor()
    cursor.execute("INSERT INTO applications (application_no, applicant_name, mobile, dob, village, block, "
                   "bank_account, status, submitted_at, doc_path) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                   ("SSP26IMPORT1", "Imported Person", mobile, datetime(1950, 1, 1).date(), "Old village",
                    "Sonari", "999999999", "APPROVED", submitted_at, doc_path))
    connection.commit()
    connection.close()


def test_apply_otp_page_shows_only_this_browsers_mobile(gateway, portal_db):
    gateway.send(OTHER_MOBILE, "Your Sewa Setu OTP is 111111. Valid for 5 minutes.")
    client = web_app.test_client()
    request_apply_otp(client, MOBILE)
    page = client.get("/verify").get_data(as_text=True)
    expected = portal_db.query("SELECT code FROM otps WHERE mobile = %s", (MOBILE,))[0]["code"]
    assert shown_codes(page) == [expected]
    assert "Simulated SMS (test deployment)" in page
    assert "******0501" in page
    assert 'aria-labelledby="sms-panel-heading"' in page
    assert gateway.queries == [(portal.SMS_GATEWAY_URL + "/api/messages", {"to": MOBILE})]
    # The code it shows is the one that verifies this browser.
    assert form_post(client, "/verify", {"otp": expected}).location.endswith("/form/1")


def test_panel_lists_last_ten_minutes_newest_first_and_in_transit(gateway):
    client = web_app.test_client()
    request_apply_otp(client, MOBILE)
    gateway.send(MOBILE, "Your Sewa Setu OTP is 222222. Valid for 5 minutes.", age_seconds=11 * 60)
    gateway.send(MOBILE, "Sewa Setu: older notice.", age_seconds=5)
    page = client.get("/verify").get_data(as_text=True)
    assert "222222" not in page
    assert page.index("Your Sewa Setu OTP is") < page.index("Sewa Setu: older notice.")
    gateway.send(MOBILE, "Your Sewa Setu OTP is 333333. Valid for 5 minutes.", delivered=False)
    page = client.get("/verify").get_data(as_text=True)
    assert "333333" not in page
    assert "Message on its way. Refresh in a few seconds." in page
    assert re.search(r'<a href="/verify">Refresh messages</a>', page)
    assert "http-equiv=\"refresh\"" not in page


def test_no_panel_when_simulation_is_off(gateway, monkeypatch):
    monkeypatch.setattr(portal, "SMS_SIMULATED", False)
    client = web_app.test_client()
    request_apply_otp(client, MOBILE)
    page = client.get("/verify").get_data(as_text=True)
    assert "Simulated SMS" not in page and not shown_codes(page)
    assert gateway.queries == []


@pytest.mark.parametrize("submitted_at", [datetime(2026, 9, 30, 18), None])
def test_imported_number_gets_no_panel(gateway, portal_db, submitted_at):
    add_imported_application(portal_db, IMPORTED_MOBILE, submitted_at)
    client = web_app.test_client()
    request_apply_otp(client, IMPORTED_MOBILE)
    page = client.get("/verify").get_data(as_text=True)
    assert "For this number, the code is sent by SMS only." in page
    assert not shown_codes(page) and "Simulated SMS (test deployment)" not in page
    assert gateway.queries == []


def test_pilot_application_does_not_hide_the_panel(gateway, portal_db):
    add_imported_application(portal_db, MOBILE, datetime(2026, 10, 12, 9), doc_path="/uploads/proof.pdf")
    client = web_app.test_client()
    request_apply_otp(client, MOBILE)
    assert len(shown_codes(client.get("/verify").get_data(as_text=True))) == 1


def test_record_without_proof_counts_as_imported_whatever_the_cutoff(gateway, portal_db, monkeypatch):
    # Every application made in either channel carries proof; imported records never do.
    # A mistyped, too-early cutoff therefore cannot open imported accounts.
    monkeypatch.setattr(portal, "SMS_SIMULATED_IMPORTED_BEFORE", datetime(2025, 1, 1))
    add_imported_application(portal_db, IMPORTED_MOBILE, datetime(2026, 9, 30, 17, 57))
    client = web_app.test_client()
    request_apply_otp(client, IMPORTED_MOBILE)
    page = client.get("/verify").get_data(as_text=True)
    assert "For this number, the code is sent by SMS only." in page and not shown_codes(page)


def test_panel_ignores_gateway_rows_for_other_numbers(gateway, monkeypatch):
    client = web_app.test_client()
    request_apply_otp(client, MOBILE)
    leaky_get = gateway.get

    def ignores_to(url, params=None, timeout=None):
        response = leaky_get(url, params=params, timeout=timeout)
        response.payload["messages"].append({"id": 99, "to": OTHER_MOBILE, "delivered": True,
                                             "text": "Your Sewa Setu OTP is 555555.", "sent_at": time.time(),
                                             "delivery_at": time.time()})
        return response
    monkeypatch.setattr(gateway, "get", ignores_to)
    page = client.get("/verify").get_data(as_text=True)
    assert "555555" not in page and len(shown_codes(page)) == 1


def test_malformed_gateway_reply_shows_unavailable(gateway, monkeypatch):
    client = web_app.test_client()
    request_apply_otp(client, MOBILE)
    monkeypatch.setattr(gateway, "get", lambda *a, **k: FakeResponse({"messages": ["not a row"]}))
    response = client.get("/verify")
    assert response.status_code == 200
    assert "Simulated messages are unavailable right now." in response.get_data(as_text=True)


def test_empty_inbox_says_to_request_a_new_otp(gateway):
    client = web_app.test_client()
    request_apply_otp(client, MOBILE)
    gateway.messages.clear()
    page = client.get("/verify").get_data(as_text=True)
    assert "No messages in the last 10 minutes. Request a new OTP." in page
    assert "Message on its way" not in page


@pytest.mark.parametrize("mobile", ["６０００００００01", "60000005O1", "600000050", ""])
def test_panel_needs_ten_ascii_digits(gateway, mobile):
    assert simulated_sms.panel_for(mobile) is None
    assert gateway.queries == []


def test_verified_browser_stops_receiving_the_numbers_messages(gateway, portal_db):
    client = web_app.test_client()
    request_apply_otp(client, MOBILE)
    code = portal_db.query("SELECT code FROM otps WHERE mobile = %s", (MOBILE,))[0]["code"]
    assert form_post(client, "/verify", {"otp": code}).location.endswith("/form/1")
    with client.session_transaction() as session:
        assert "apply_mobile" not in session and session["verified_mobile"] == MOBILE
    assert client.get("/verify").status_code == 302


def test_other_browser_sessions_cannot_see_the_messages(gateway):
    first = web_app.test_client()
    request_apply_otp(first, MOBILE)
    anonymous = web_app.test_client()
    response = anonymous.get("/verify")
    assert response.status_code == 302 and not shown_codes(response.get_data(as_text=True))
    second = web_app.test_client()
    request_apply_otp(second, OTHER_MOBILE)
    page = second.get("/verify").get_data(as_text=True)
    first_code = shown_codes(first.get("/verify").get_data(as_text=True))[0]
    assert first_code not in shown_codes(page) and len(shown_codes(page)) == 1
    assert "******0502" in page and "******0501" not in page


def test_gateway_unavailable_keeps_the_otp_page_working(gateway, portal_db):
    client = web_app.test_client()
    request_apply_otp(client, MOBILE)
    gateway.down = True
    response = client.get("/verify")
    page = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "Simulated messages are unavailable right now." in page
    assert 'name="otp"' in page
    code = portal_db.query("SELECT code FROM otps WHERE mobile = %s", (MOBILE,))[0]["code"]
    assert form_post(client, "/verify", {"otp": code}).location.endswith("/form/1")


def test_otp_pages_are_not_cached(gateway):
    client = web_app.test_client()
    request_apply_otp(client, MOBILE)
    assert client.get("/verify").headers["Cache-Control"] == "no-store"


def test_simulated_mode_requires_the_import_cutoff(monkeypatch):
    monkeypatch.setenv("SMS_SIMULATED", "true")
    monkeypatch.delenv("SMS_SIMULATED_IMPORTED_BEFORE", raising=False)
    with pytest.raises(ValueError, match="SMS_SIMULATED_IMPORTED_BEFORE"):
        Settings.from_environment()
    monkeypatch.setenv("SMS_SIMULATED_IMPORTED_BEFORE", "not a time")
    with pytest.raises(ValueError, match="SMS_SIMULATED_IMPORTED_BEFORE"):
        Settings.from_environment()
    monkeypatch.setenv("SMS_SIMULATED_IMPORTED_BEFORE", "2026-10-01T00:00+05:30")
    with pytest.raises(ValueError, match="SMS_SIMULATED_IMPORTED_BEFORE"):
        Settings.from_environment()
    monkeypatch.setenv("SMS_SIMULATED_IMPORTED_BEFORE", "2026-10-01 00:00")
    settings = Settings.from_environment()
    assert settings.sms_simulated is True
    assert settings.sms_simulated_imported_before == datetime(2026, 10, 1)


@pytest.mark.parametrize("gateway_url, allowed", [
    ("http://smsgw:8025", True), ("http://localhost:8025", True), ("http://127.0.0.1:8025", True),
    ("https://sms.provider.example", False), ("http://10.0.0.5:8025", False),
])
def test_simulated_mode_only_with_the_internal_simulator(monkeypatch, gateway_url, allowed):
    # A real provider's inbox must never be shown on the OTP pages.
    monkeypatch.setenv("SMS_SIMULATED", "true")
    monkeypatch.setenv("SMS_SIMULATED_IMPORTED_BEFORE", "2026-10-01 00:00")
    monkeypatch.setenv("SMS_GATEWAY_URL", gateway_url)
    if allowed:
        assert Settings.from_environment().sms_simulated is True
    else:
        with pytest.raises(ValueError, match="SMS_SIMULATED"):
            Settings.from_environment()


@pytest.mark.parametrize("value", ["yes please", "TRUE1"])
def test_simulated_flag_must_be_a_clear_boolean(monkeypatch, value):
    monkeypatch.setenv("SMS_SIMULATED", value)
    with pytest.raises(ValueError, match="SMS_SIMULATED"):
        Settings.from_environment()


def test_simulation_is_off_by_default(monkeypatch):
    monkeypatch.delenv("SMS_SIMULATED", raising=False)
    assert Settings.from_environment().sms_simulated is False


def test_tester_completes_assistant_sign_in_using_only_the_panel(gateway):
    client = web_app.test_client()
    client_id, verifier, login_path = start_oauth(client)
    assert form_post(client, login_path, {"mobile": MOBILE}).status_code == 200
    page = client.get(login_path).get_data(as_text=True)
    assert "Simulated SMS (test deployment)" in page
    rid = parse_qs(urlparse(login_path).query)["rid"][0]
    assert '<a href="/oauth/login?rid=%s">Refresh messages</a>' % rid in page
    codes = shown_codes(page)
    assert len(codes) == 1
    consent = form_post(client, login_path, {"otp": codes[0]})
    assert consent.status_code == 302
    callback = parse_qs(urlparse(form_post(client, consent.location, {"decision": "allow"}).location).query)
    token = client.post("/oauth/token", data={
        "grant_type": "authorization_code", "client_id": client_id, "code": callback["code"][0],
        "code_verifier": verifier, "redirect_uri": "http://localhost/callback",
        "resource": oauth.ISSUER + "/mcp/citizen"})
    assert token.status_code == 200
    assert oauth.verify_token(token.json["access_token"], oauth.ISSUER + "/mcp/citizen")["sub"] == "citizen:" + MOBILE


def test_oauth_panel_is_bound_to_this_browsers_request(gateway):
    gateway.send(OTHER_MOBILE, "Your Sewa Setu OTP is 444444. Valid for 5 minutes.")
    client = web_app.test_client()
    _, _, login_path = start_oauth(client)
    form_post(client, login_path, {"mobile": MOBILE})
    # A URL parameter cannot point the panel at another number.
    page = client.get(login_path + "&mobile=" + OTHER_MOBILE + "&to=" + OTHER_MOBILE).get_data(as_text=True)
    assert "444444" not in page and len(shown_codes(page)) == 1
    assert {query[1]["to"] for query in gateway.queries} == {MOBILE}
    # Another browser holding the request ID is refused and sees nothing.
    other = web_app.test_client()
    refused = other.get(login_path)
    assert refused.status_code == 400 and not shown_codes(refused.get_data(as_text=True))
    # Before an OTP is requested there is no panel at all.
    fresh = web_app.test_client()
    _, _, fresh_path = start_oauth(fresh)
    assert "Simulated SMS" not in fresh.get(fresh_path).get_data(as_text=True)


def test_blank_otp_keeps_the_pending_sign_in(gateway):
    client = web_app.test_client()
    _, _, login_path = start_oauth(client)
    form_post(client, login_path, {"mobile": MOBILE})
    blank = form_post(client, login_path, {"otp": ""})
    page = blank.get_data(as_text=True)
    assert "Enter the 6-digit code from the SMS." in page
    assert "valid 10-digit mobile number" not in page
    codes = shown_codes(page)
    assert len(codes) == 1
    assert form_post(client, login_path, {"otp": codes[0]}).status_code == 302


def test_oauth_refusal_shows_no_panel(gateway, monkeypatch):
    from sevasetu.auth import limits
    monkeypatch.setattr(limits, "issue_limited_otp", lambda mobile, address: None)
    client = web_app.test_client()
    _, _, login_path = start_oauth(client)
    refused = form_post(client, login_path, {"mobile": MOBILE})
    assert refused.status_code == 429 and "Simulated SMS" not in refused.get_data(as_text=True)
    assert gateway.queries == []


def test_status_otp_page_withheld_for_imported_number(gateway, portal_db):
    add_imported_application(portal_db, IMPORTED_MOBILE, datetime(2026, 3, 1))
    connection = portal_db()
    cursor = connection.cursor()
    cursor.execute("INSERT INTO portal_users (mobile, password_hash) VALUES (%s, %s)",
                   (IMPORTED_MOBILE, portal.hash_password("01011950")))
    connection.commit()
    connection.close()
    client = web_app.test_client()
    assert form_post(client, "/status", {"mobile": IMPORTED_MOBILE, "password": "01011950"}).status_code == 302
    page = client.get("/status/verify").get_data(as_text=True)
    assert "For this number, the code is sent by SMS only." in page and not shown_codes(page)


def test_otp_inputs_have_labels(gateway):
    client = web_app.test_client()
    request_apply_otp(client, MOBILE)
    assert '<label for="otp">' in client.get("/verify").get_data(as_text=True)
    _, _, login_path = start_oauth(client)
    page = form_post(client, login_path, {"mobile": OTHER_MOBILE}).get_data(as_text=True)
    assert '<label for="otp">' in page and 'id="otp"' in page


def test_officer_sign_in_has_no_panel(gateway):
    client = web_app.test_client()
    _, _, login_path = start_oauth(client, "officer")
    assert "Simulated SMS" not in client.get(login_path).get_data(as_text=True)
    assert gateway.queries == []


def test_oauth_panel_withheld_for_imported_number(gateway, portal_db):
    add_imported_application(portal_db, IMPORTED_MOBILE, datetime(2026, 3, 1))
    client = web_app.test_client()
    _, _, login_path = start_oauth(client)
    page = form_post(client, login_path, {"mobile": IMPORTED_MOBILE}).get_data(as_text=True)
    assert "For this number, the code is sent by SMS only." in page and not shown_codes(page)


def test_status_otp_page_shows_the_panel(gateway, portal_db):
    connection = portal_db()
    cursor = connection.cursor()
    cursor.execute("INSERT INTO portal_users (mobile, password_hash) VALUES (%s, %s)",
                   (MOBILE, portal.hash_password("05031956")))
    connection.commit()
    connection.close()
    client = web_app.test_client()
    response = form_post(client, "/status", {"mobile": MOBILE, "password": "05031956"})
    assert response.location.endswith("/status/verify")
    page = client.get("/status/verify").get_data(as_text=True)
    expected = portal_db.query("SELECT code FROM otps WHERE mobile = %s", (MOBILE,))[0]["code"]
    assert shown_codes(page) == [expected]
    assert '<a href="/status/verify">Refresh messages</a>' in page


BANNER = "Test deployment. SMS messages are simulated; use made-up details."


@pytest.mark.parametrize("path", ["/", "/about", "/apply", "/status", "/admin", "/oauth/login?rid=unknown"])
def test_banner_on_every_page_only_in_simulated_mode(gateway, monkeypatch, path):
    client = web_app.test_client()
    page = client.get(path).get_data(as_text=True)
    assert page.count(BANNER) == 1
    assert page.index(BANNER) < page.index('class="header"')
    monkeypatch.setattr(portal, "SMS_SIMULATED", False)
    assert BANNER not in client.get(path).get_data(as_text=True)
