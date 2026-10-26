"""Named block officers: credentials, lockout and block-scoped authority."""
from datetime import date
from itertools import count
from types import SimpleNamespace

import pytest

from sevasetu.auth import officers, oauth
from sevasetu.mcp import common, officer as officer_mcp
from sevasetu.web.application import app as web_app
from tests.test_shared import form_post

PASSWORD = "synthetic-officer-passphrase"
_sequence = count(1)


@pytest.fixture
def sonari_officer(portal_db):
    return officers.create_officer("sonari.bdo", "Synthetic Sonari Officer", PASSWORD, ["Sonari"])


def _application(block, status="PENDING"):
    sequence = next(_sequence)
    with common.transaction() as (_, cur):
        cur.execute(
            "INSERT INTO applications (application_no, applicant_name, mobile, dob, village, block, "
            "bank_account, ifsc, doc_path, status, submitted_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
            ("SSPOFF%05d" % sequence, "Synthetic applicant", "97000%05d" % sequence, date(1950, 1, 1),
             "Synthetic village", block, "123456789012", "SBIN0003077", "", status,
             officer_mcp.portal.now_ist()))
        return cur.fetchone()[0]


def _status(application_id):
    with common.transaction() as (_, cur):
        cur.execute("SELECT status, decided_by FROM applications WHERE id = %s", (application_id,))
        return cur.fetchone()


def _signed_in(username):
    client = web_app.test_client()
    with client.session_transaction() as state:
        state.update(admin=True, logged_in=True, admin_user=username)
    return client


def test_named_officer_authenticates_with_grants(sonari_officer):
    account = officers.authenticate("sonari.bdo", PASSWORD)
    assert account == officers.Officer("sonari.bdo", "Synthetic Sonari Officer", ("Sonari",))
    assert account.is_department is False
    assert officers.authenticate("sonari.bdo", "wrong-passphrase-value") is None
    assert officers.authenticate("unknown.officer", PASSWORD) is None


def test_department_account_still_signs_in_with_all_blocks(portal_db):
    account = officers.authenticate(officers.portal.ADMIN_USERNAME, officers.portal.ADMIN_PASSWORD)
    assert account.is_department and account.blocks == tuple(officers.portal.BLOCKS)


def test_five_failures_lock_the_account_even_for_correct_password(sonari_officer):
    for _ in range(officers.MAX_FAILURES):
        assert officers.authenticate("sonari.bdo", "wrong-passphrase-value") is None
    assert officers.authenticate("sonari.bdo", PASSWORD) is None


def test_success_resets_failure_count(sonari_officer):
    for _ in range(officers.MAX_FAILURES - 1):
        officers.authenticate("sonari.bdo", "wrong-passphrase-value")
    assert officers.authenticate("sonari.bdo", PASSWORD)
    for _ in range(officers.MAX_FAILURES - 1):
        officers.authenticate("sonari.bdo", "wrong-passphrase-value")
    assert officers.authenticate("sonari.bdo", PASSWORD)


def test_disabled_officer_loses_access_immediately(sonari_officer):
    officers.set_active("sonari.bdo", False)
    assert officers.lookup("sonari.bdo") is None
    assert officers.authenticate("sonari.bdo", PASSWORD) is None
    assert _signed_in("sonari.bdo").get("/admin/dashboard").status_code == 302


@pytest.mark.parametrize("username,name,password,blocks", [
    ("AB", "Name", PASSWORD, ["Sonari"]),
    ("Upper.Case", "Name", PASSWORD, ["Sonari"]),
    ("valid.name", "", PASSWORD, ["Sonari"]),
    ("valid.name", "Name", "short", ["Sonari"]),
    ("valid.name", "Name", PASSWORD, []),
    ("valid.name", "Name", PASSWORD, ["Atlantis"]),
])
def test_invalid_officer_definitions_are_rejected(portal_db, username, name, password, blocks):
    with pytest.raises(ValueError):
        officers.create_officer(username, name, password, blocks)


def test_officer_cannot_shadow_department_account(portal_db):
    with pytest.raises(ValueError):
        officers.create_officer(officers.portal.ADMIN_USERNAME, "Name", PASSWORD, ["Sonari"])


def test_portal_admin_pages_are_scoped_to_granted_blocks(sonari_officer):
    own = _application("Sonari")
    other = _application("Rajapara")
    client = _signed_in("sonari.bdo")
    listing = client.get("/admin/applications?status=PENDING").data.decode()
    assert "SSPOFF" in listing and listing.count("/admin/application/") == 1
    assert client.get("/admin/application/%d" % own).status_code == 200
    assert client.get("/admin/application/%d" % other).status_code == 404
    assert client.get("/admin/application/%d/proof" % other).status_code == 404
    assert client.get("/ack/%d.pdf" % other).status_code == 404
    form_post(client, "/admin/approve/%d" % other, {"note": "Reviewed"})
    assert _status(other) == ("PENDING", None)
    form_post(client, "/admin/approve/%d" % own, {"note": "Reviewed"})
    assert _status(own) == ("APPROVED", "sonari.bdo")


def test_portal_login_records_named_officer(sonari_officer):
    client = web_app.test_client()
    assert form_post(client, "/admin", {"username": "sonari.bdo", "password": PASSWORD}).status_code == 302
    with client.session_transaction() as state:
        assert state["admin_user"] == "sonari.bdo"
    page = client.get("/admin/dashboard").data.decode()
    assert "Synthetic Sonari Officer" in page and "Rajapara" not in page


def test_admin_list_tolerates_invalid_page(sonari_officer):
    assert _signed_in("sonari.bdo").get("/admin/applications?page=x").status_code == 200


def test_named_officer_cannot_issue_program_tokens(sonari_officer):
    client = _signed_in("sonari.bdo")
    assert form_post(client, "/admin/tokens", {"label": "x", "days": "1"}).status_code == 403
    assert client.get("/admin/tokens").status_code == 200


@pytest.fixture
def mcp_principal(monkeypatch, sonari_officer):
    identity = SimpleNamespace(subject="officer:sonari.bdo", role="officer", identity="sonari.bdo")
    monkeypatch.setattr(common, "current_principal", lambda role: identity)
    return identity


def test_officer_tools_are_scoped_to_grants(mcp_principal):
    own = _application("Sonari")
    other = _application("Rajapara")
    queue = officer_mcp.officer_list_applications()
    assert queue["blocks"] == ["Sonari"] and [a["application_id"] for a in queue["applications"]] == [own]
    assert officer_mcp.officer_list_applications(block="Rajapara")["error"]["code"] == "forbidden"
    assert officer_mcp.officer_get_application(other)["error"]["code"] == "not_found"
    assert officer_mcp.officer_decide_application(other, "APPROVED", "Reviewed", True)["error"]["code"] == "not_found"
    decided = officer_mcp.officer_decide_application(own, "REJECTED", "Age proof unreadable", True)
    assert decided["ok"] and decided["decided_by"] == "sonari.bdo"
    assert _status(own) == ("REJECTED", "sonari.bdo")


def test_officer_without_pilot_blocks_is_forbidden(monkeypatch, portal_db):
    officers.create_officer("namti.bdo", "Synthetic Namti Officer", PASSWORD, ["Namti"])
    identity = SimpleNamespace(subject="officer:namti.bdo", role="officer", identity="namti.bdo")
    monkeypatch.setattr(common, "current_principal", lambda role: identity)
    assert officer_mcp.officer_list_applications()["error"]["code"] == "forbidden"


async def test_verifier_accepts_named_officer_until_disabled(sonari_officer, token_for):
    verifier = common.PortalTokenVerifier("officer", oauth.ISSUER + "/mcp/officer")
    token = token_for("officer", "sonari.bdo")
    assert (await verifier.verify_token(token)).subject == "officer:sonari.bdo"
    officers.set_active("sonari.bdo", False)
    assert await verifier.verify_token(token) is None


def test_cli_creates_officer_without_password_argument(portal_db, monkeypatch, capsys):
    monkeypatch.setenv("OFFICER_PASSWORD", PASSWORD)
    assert officers.main(["add", "rajapara.bdo", "--name", "Synthetic Rajapara Officer", "--blocks", "Rajapara"]) == 0
    assert officers.lookup("rajapara.bdo").blocks == ("Rajapara",)
    assert officers.main(["disable", "rajapara.bdo"]) == 0
    assert officers.lookup("rajapara.bdo") is None
    assert officers.main(["add", "bad", "--name", "X", "--blocks", "Atlantis"]) == 2
    assert PASSWORD not in capsys.readouterr().out


def test_failures_from_one_address_do_not_lock_out_the_real_officer(sonari_officer):
    for _ in range(officers.MAX_FAILURES):
        officers.authenticate("sonari.bdo", "wrong-passphrase-value", "203.0.113.9")
    assert officers.authenticate("sonari.bdo", PASSWORD, "203.0.113.9") is None
    assert officers.authenticate("sonari.bdo", PASSWORD, "198.51.100.7") is not None


def test_username_ceiling_limits_distributed_guessing(sonari_officer, monkeypatch):
    monkeypatch.setattr(officers, "MAX_FAILURES_PER_USERNAME", 3)
    for address in ("203.0.113.1", "203.0.113.2", "203.0.113.3"):
        officers.authenticate("sonari.bdo", "wrong-passphrase-value", address)
    assert officers.authenticate("sonari.bdo", PASSWORD, "198.51.100.7") is None


def test_sms_gateway_inbox_is_department_only(sonari_officer, monkeypatch):
    from sevasetu.web import public

    def unreachable(*args, **kwargs):
        raise public.requests.ConnectionError("synthetic")
    monkeypatch.setattr(public.requests, "get", unreachable)
    assert _signed_in("sonari.bdo").get("/__gateway/api/messages").status_code == 403
    officers.set_active("sonari.bdo", False)
    assert _signed_in("sonari.bdo").get("/__gateway/api/messages").status_code == 403
    assert _signed_in(officers.portal.ADMIN_USERNAME).get("/__gateway/api/messages").status_code == 502


def test_named_officer_cannot_revoke_department_program_token(sonari_officer):
    from datetime import datetime, timedelta
    with common.transaction() as (_, cur):
        cur.execute("INSERT INTO oauth_program_tokens (jti, label, subject, audience, issued_by, created_at, expires_at) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s)",
                    ("department-jti", "Nightly job", "officer:" + officers.portal.ADMIN_USERNAME,
                     oauth.ISSUER, officers.portal.ADMIN_USERNAME, datetime.now(), datetime.now() + timedelta(days=1)))
    client = _signed_in("sonari.bdo")
    response = form_post(client, "/admin/tokens", {"revoke_subject": "x", "revoke_program": "department-jti"})
    assert response.status_code == 403
    with common.transaction() as (_, cur):
        cur.execute("SELECT revoked_at FROM oauth_program_tokens WHERE jti = %s", ("department-jti",))
        assert cur.fetchone()[0] is None
    assert form_post(client, "/admin/tokens", {"revoke_subject": "x"}).status_code == 200


def _case_page(client, application_id):
    response = client.get("/admin/application/%d" % application_id)
    assert response.status_code == 200
    return response.data.decode()


def test_admin_case_page_shows_the_officer_tool_rule_checks(mcp_principal):
    import html
    case = _application("Sonari")
    _application("Sonari")  # same bank account and date of birth: a duplicate person
    checks = officer_mcp.officer_get_application(case)["checks"]
    assert any(check["passed"] is False for check in checks)
    page = _case_page(_signed_in("sonari.bdo"), case)
    assert 'class="rule-checks"' in page
    for check in checks:
        assert html.escape(check["label"]) in page
    assert page.count('class="ok"') == sum(check["passed"] is True for check in checks)
    assert page.count('class="fail"') == sum(check["passed"] is False for check in checks)
    assert "&#10003;" in page and "&#10007;" in page


def test_admin_case_page_past_cutoff_shows_notice_not_form(sonari_officer, monkeypatch):
    from datetime import timedelta
    case = _application("Sonari")
    later = officer_mcp.portal.now_ist() + timedelta(days=16)
    monkeypatch.setattr(officer_mcp.portal, "now_ist", lambda: later)
    client = _signed_in("sonari.bdo")
    page = _case_page(client, case)
    assert "Past the 15-day limit: stands approved by law" in page
    assert "stands approved by law and will be recorded as deemed approved" in page
    assert "/admin/approve/" not in page and "/admin/reject/" not in page
    form_post(client, "/admin/approve/%d" % case, {"note": "Reviewed"})
    assert _status(case) == ("PENDING", None)


def test_admin_case_page_shows_decide_by_date_for_open_case(sonari_officer, monkeypatch):
    from datetime import datetime
    monkeypatch.setattr(officer_mcp.portal, "now_ist", lambda: datetime(2026, 10, 30, 10, 30))
    case = _application("Sonari")
    page = _case_page(_signed_in("sonari.bdo"), case)
    assert "Decide by 14 Nov 2026, 10:30. After that" in page
    assert "Decide by 14 Nov 2026, 10:30 (15 days left)" in page
    assert "/admin/approve/%d" % case in page



def test_admin_case_page_marks_checks_that_do_not_apply(mcp_principal):
    case = _application("Sonari", status="APPROVED")
    checks = officer_mcp.officer_get_application(case)["checks"]
    page = _case_page(_signed_in("sonari.bdo"), case)
    assert sum(check["passed"] is None for check in checks) == 1
    assert page.count('class="na"') == 1 and "&ndash;" in page
    assert "No decision due: status is APPROVED" in page
