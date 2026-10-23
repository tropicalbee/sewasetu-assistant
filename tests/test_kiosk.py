"""Shared phones and kiosks: immediate sign-out, OTP/registration limits, consent clarity."""
from datetime import datetime, timedelta

import jwt
import pytest

from sevasetu.auth import limits, oauth
from sevasetu.mcp import common
from sevasetu.web.application import app as web_app
from tests.test_shared import authorize_client, form_post, start_oauth

CITIZEN_RESOURCE = oauth.ISSUER + "/mcp/citizen"


def _signed_in_tokens(portal_db, role="citizen"):
    client = web_app.test_client()
    client_id, args = authorize_client(client, portal_db, role)
    tokens = client.post("/oauth/token", data=args).json
    return client, client_id, tokens


def _verifier(role="citizen"):
    return common.PortalTokenVerifier(role, oauth.ISSUER + "/mcp/" + role)


async def test_revoking_sign_in_stops_access_token_immediately(portal_db):
    client, _, tokens = _signed_in_tokens(portal_db)
    assert await _verifier().verify_token(tokens["access_token"]) is not None
    client.post("/oauth/revoke", data={"token": tokens["refresh_token"]})
    assert await _verifier().verify_token(tokens["access_token"]) is None


async def test_officer_sign_out_is_immediate_too(portal_db):
    client, _, tokens = _signed_in_tokens(portal_db, "officer")
    assert await _verifier("officer").verify_token(tokens["access_token"]) is not None
    client.post("/oauth/revoke", data={"token": tokens["refresh_token"]})
    assert await _verifier("officer").verify_token(tokens["access_token"]) is None


async def test_connected_apps_page_ends_assistant_access_at_once(portal_db):
    _, _, tokens = _signed_in_tokens(portal_db)
    citizen = web_app.test_client()
    with citizen.session_transaction() as state:
        state.update(logged_in=True, portal_mobile="6000000101", mobile_verified="6000000101")
    assert "Synthetic client" in citizen.get("/status/connections").data.decode()
    form_post(citizen, "/status/connections")
    assert await _verifier().verify_token(tokens["access_token"]) is None


async def test_rotation_keeps_new_token_valid_and_replay_kills_family(portal_db):
    client, client_id, first = _signed_in_tokens(portal_db)

    def refresh(token):
        return client.post("/oauth/token", data={"grant_type": "refresh_token", "client_id": client_id,
                                                  "refresh_token": token})

    second = refresh(first["refresh_token"]).json
    assert await _verifier().verify_token(second["access_token"]) is not None
    assert refresh(first["refresh_token"]).status_code == 400
    assert await _verifier().verify_token(second["access_token"]) is None


async def test_access_token_without_grant_is_rejected(portal_db, token_for):
    claims = jwt.decode(token_for("citizen", "6000000101"), options={"verify_signature": False})
    for forged_gid in (None, "no-such-grant", 123):
        changed = {key: value for key, value in claims.items() if key != "gid"}
        if forged_gid is not None:
            changed["gid"] = forged_gid
        forged = jwt.encode(changed, oauth._KEY_CACHE["priv"], algorithm="RS256")
        assert await _verifier().verify_token(forged) is None


async def test_expired_session_grant_rejects_access_token(portal_db, token_for):
    token = token_for("citizen", "6000000101")
    with common.transaction() as (_, cur):
        cur.execute("UPDATE oauth_refresh_tokens SET expires_at = %s", (datetime.now() - timedelta(seconds=1),))
    assert await _verifier().verify_token(token) is None


def test_otp_sends_are_capped_per_client(portal_db, monkeypatch):
    monkeypatch.setattr(limits, "OTP_SENDS_PER_CLIENT_HOUR", 2)
    client = web_app.test_client()
    _, _, login = start_oauth(client)
    for mobile in ("6000000201", "6000000202"):
        assert form_post(client, login, {"mobile": mobile}).status_code == 200
    assert form_post(client, login, {"mobile": "6000000203"}).status_code == 429
    assert portal_db.query("SELECT count(*) AS n FROM otps")[0]["n"] == 2


def test_counter_window_resets(portal_db):
    assert limits.allow("unit", 1, 3600) is True
    assert limits.allow("unit", 1, 3600) is False
    with common.transaction() as (_, cur):
        cur.execute("UPDATE request_counters SET window_start = %s", (datetime.now() - timedelta(hours=2),))
    assert limits.allow("unit", 1, 3600) is True


def test_client_registration_is_capped(portal_db, monkeypatch):
    monkeypatch.setattr(limits, "REGISTRATIONS_PER_CLIENT_HOUR", 1)
    client = web_app.test_client()
    body = {"redirect_uris": ["http://localhost/callback"], "client_name": "Synthetic"}
    assert client.post("/oauth/register", json=body).status_code == 201
    assert client.post("/oauth/register", json=body).status_code == 429


def test_consent_shows_redirect_host_and_unverified_name(portal_db):
    client = web_app.test_client()
    _, _, login = start_oauth(client)
    form_post(client, login, {"mobile": "6000000101"})
    code = portal_db.query("SELECT code FROM otps WHERE mobile=%s", ("6000000101",))[0]["code"]
    page = client.get(form_post(client, login, {"otp": code}).location).data.decode()
    assert "<b>localhost</b>" in page
    assert "not checked by the department" in page
