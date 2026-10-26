"""Portal integration/authentication checks with synthetic records only."""
import hashlib
import io
import re
import time
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import jwt
import pytest

from sevasetu import portal
from sevasetu.web.application import app as web_app
from sevasetu.auth import oauth
from sevasetu.mcp import common
from sevasetu import documents


def valid_pdf():
    from fpdf import FPDF
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.cell(text="Synthetic test document")
    return bytes(pdf.output())


def form_post(client, path, data=None, **kwargs):
    if path.startswith("/oauth/consent") and "consent_binding" not in (data or {}):
        page = client.get(path)
        match = re.search(r'name="consent_binding" value="([^"]+)"', page.data.decode())
        if match:
            data = {"consent_binding": match.group(1), **(data or {})}
    with client.session_transaction() as session:
        session.setdefault("csrf_token", "synthetic-csrf")
        token = session["csrf_token"]
    return client.post(path, data={"csrf_token": token, **(data or {})}, **kwargs)


def start_oauth(client, role="citizen"):
    registration = client.post("/oauth/register", json={"redirect_uris": ["http://localhost/callback"], "client_name": "Synthetic client"})
    assert registration.status_code == 201
    client_id = registration.json["client_id"]
    verifier = "v" * 43
    result = client.get("/oauth/authorize", query_string={
        "client_id": client_id, "redirect_uri": "http://localhost/callback", "response_type": "code",
        "scope": role, "resource": oauth.ISSUER + "/mcp/" + role, "state": "synthetic-state",
        "code_challenge_method": "S256", "code_challenge": oauth._b64url(hashlib.sha256(verifier.encode()).digest())})
    assert result.status_code == 302
    return client_id, verifier, result.location


def authorize_client(client, portal_db, role="citizen"):
    client_id, verifier, login_path = start_oauth(client, role)
    if role == "citizen":
        assert form_post(client, login_path, {"mobile": "6000000101"}).status_code == 200
        otp = portal_db.query("SELECT code FROM otps WHERE mobile = %s ORDER BY id DESC", ("6000000101",))[0]["code"]
        consent = form_post(client, login_path, {"otp": otp})
    else:
        consent = form_post(client, login_path, {"username": portal.ADMIN_USERNAME, "password": portal.ADMIN_PASSWORD})
    assert consent.status_code == 302
    code_response = form_post(client, consent.location, {"decision": "allow"})
    assert code_response.status_code == 302
    callback = parse_qs(urlparse(code_response.location).query)
    assert callback["state"] == ["synthetic-state"]
    token_args = {"grant_type": "authorization_code", "client_id": client_id,
        "code": callback["code"][0], "code_verifier": verifier, "redirect_uri": "http://localhost/callback",
        "resource": oauth.ISSUER + "/mcp/" + role}
    return client_id, token_args


@pytest.mark.parametrize("role", ["citizen", "officer"])
def test_oauth_login_consent_pkce_refresh_absolute_session(portal_db, role):
    client = web_app.test_client()
    client_id, args = authorize_client(client, portal_db, role)
    result = client.post("/oauth/token", data=args)
    assert result.status_code == 200
    assert oauth.verify_token(result.json["access_token"], oauth.ISSUER + "/mcp/" + role)["role"] == role
    assert client.post("/oauth/token", data=args).json["error"] == "invalid_grant"
    refresh = result.json["refresh_token"]
    rotated = client.post("/oauth/token", data={"grant_type": "refresh_token", "client_id": client_id, "refresh_token": refresh})
    assert rotated.status_code == 200
    assert rotated.json["session_ends"] == result.json["session_ends"]
    assert client.post("/oauth/token", data={"grant_type": "refresh_token", "client_id": client_id, "refresh_token": refresh}).json["error"] == "invalid_grant"
    client.post("/oauth/revoke", data={"token": rotated.json["refresh_token"]})
    assert client.post("/oauth/token", data={"grant_type": "refresh_token", "client_id": client_id, "refresh_token": rotated.json["refresh_token"]}).json["error"] == "invalid_grant"


def test_oauth_request_browser_binding_and_csrf(portal_db):
    owner, stranger = web_app.test_client(), web_app.test_client()
    _, _, login_path = start_oauth(owner)
    assert stranger.get(login_path).status_code == 400
    assert owner.post(login_path, data={"mobile": "6000000101"}).status_code == 400
    assert portal_db.query("SELECT count(*) AS n FROM otps")[0]["n"] == 0


def test_bad_pkce_and_registration_rejected(portal_db):
    client = web_app.test_client()
    for body in ([1], {"redirect_uris": ["https://host/cb#fragment"]}, {"redirect_uris": ["https://user:pass@host/cb"]}, {"redirect_uris": ["http://169.254.169.254/cb"]}):
        assert client.post("/oauth/register", json=body).status_code == 400
    _, args = authorize_client(client, portal_db)
    args["code_verifier"] = "bad"
    assert client.post("/oauth/token", data=args).json["error"] == "invalid_grant"


def test_client_metadata_default_never_fetches_arbitrary_url(portal_db, monkeypatch):
    monkeypatch.delenv("OAUTH_CLIENT_METADATA_HOSTS", raising=False)
    def forbidden(*a, **k):
        raise AssertionError("Unexpected external fetch")
    monkeypatch.setattr(oauth.http, "get", forbidden)
    for target in ("https://169.254.169.254/metadata", "https://localhost/doc", "http://localhost.evil/doc", "https://example.org/doc"):
        assert oauth.load_client(target) is None


@pytest.mark.parametrize("role,identity", [("citizen", "6000000101"), ("officer", "test-officer")])
async def test_token_verifier_valid_and_wrong_audience(portal_db, token_for, role, identity):
    verifier = common.PortalTokenVerifier(role, oauth.ISSUER + "/mcp/" + role)
    assert (await verifier.verify_token(token_for(role, identity))).subject == role + ":" + identity
    assert await verifier.verify_token(token_for(role, identity, oauth.ISSUER + "/elsewhere")) is None
    assert await verifier.verify_token(token_for(role, identity, ttl=-1)) is None
    assert await verifier.verify_token("not-a-token") is None


@pytest.mark.parametrize("changed", [
    {"role": "officer"}, {"scope": "citizen officer"}, {"sub": "citizen:bad"},
    {"iss": "https://attacker.invalid"}, {"exp": 0}, {"kind": "unknown"},
    {"session_ends": 1}, {"client_id": None},
])
async def test_token_claim_mutations_fail_closed(portal_db, token_for, changed):
    raw = token_for("citizen", "6000000101")
    claims = jwt.decode(raw, options={"verify_signature": False})
    claims.update(changed)
    forged = jwt.encode(claims, oauth._KEY_CACHE["priv"], algorithm="RS256")
    assert await common.PortalTokenVerifier("citizen", oauth.ISSUER + "/mcp/citizen").verify_token(forged) is None


async def test_mcp_discovery_and_auth_transport(portal_db, token_for):
    from sevasetu.asgi import create_application
    application = create_application()
    async with application.router.lifespan_context(application):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=application), base_url=oauth.ISSUER) as client:
            for role in ("citizen", "officer"):
                response = await client.post("/mcp/" + role, json={})
                assert response.status_code == 401
                metadata_url = re.search('resource_metadata="([^"]+)"', response.headers["WWW-Authenticate"]).group(1)
                metadata = await client.get(metadata_url)
                assert metadata.status_code == 200
                assert metadata.json()["resource"] == oauth.ISSUER + "/mcp/" + role
                assert metadata.json()["scopes_supported"] == [role]
            response = await client.post("/mcp/officer", json={}, headers={"Authorization": "Bearer " + token_for("citizen", "6000000101")})
            assert response.status_code == 401
            assert (await client.get("/")).status_code == 200


def test_gateway_is_not_public(portal_db):
    client = web_app.test_client()
    assert client.get("/__gateway/api/messages?to=6000000101").status_code == 403


def test_upload_handoff_real_portal_and_ownership(portal_db):
    ticket = documents.issue_document_ticket("6000000101")
    path = urlparse(ticket["upload_url"]).path
    client = web_app.test_client()
    assert client.get(path).status_code == 200
    result = form_post(client, path, {"document": (io.BytesIO(valid_pdf()), "../../proof.pdf")}, content_type="multipart/form-data")
    assert result.status_code == 200
    with common.transaction() as (_, cur):
        filename = documents.document_path(cur, "6000000101", ticket["document_id"])
        assert filename.startswith(portal.UPLOAD_DIR)
        with pytest.raises(common.ToolError):
            documents.document_path(cur, "6000000102", ticket["document_id"])
    # Reusing the upload link cannot replace the proof.
    form_post(client, path, {"document": (io.BytesIO(b"invalid"), "proof.pdf")}, content_type="multipart/form-data")
    with common.transaction() as (_, cur):
        assert documents.document_path(cur, "6000000101", ticket["document_id"]) == filename


def test_upload_rejects_empty_fake_and_expired(portal_db):
    ticket = documents.issue_document_ticket("6000000101")
    path = urlparse(ticket["upload_url"]).path
    client = web_app.test_client()
    client.get(path)
    assert form_post(client, path, {"document": (io.BytesIO(b"fake"), "proof.pdf")}, content_type="multipart/form-data").status_code == 400
    with common.transaction() as (_, cur):
        cur.execute("UPDATE mcp_documents SET ticket_expires_at = %s WHERE document_id = %s", (datetime.now() - timedelta(seconds=1), ticket["document_id"]))
    assert client.get(path).status_code == 404


def test_errors_do_not_log_sensitive_exception_values(portal_db, caplog):
    @common.safe_tool
    def broken():
        raise RuntimeError("secret-otp-and-bank-data")
    assert broken()["error"]["code"] == "unavailable"
    assert "secret-otp-and-bank-data" not in caplog.text


def test_otp_attempt_cap_single_use_and_issuance_throttle(portal_db):
    from sevasetu.auth.otp import issue_otp, consume_otp
    code = issue_otp("6000000101")
    assert issue_otp("6000000101") is None
    assert consume_otp("6000000101", code) is True
    assert consume_otp("6000000101", code) is False
    code = issue_otp("6000000102")
    for _ in range(5):
        assert consume_otp("6000000102", "invalid") is False
    assert consume_otp("6000000102", code) is False


def test_oauth_changing_mobile_invalidates_verified_subject(portal_db):
    client = web_app.test_client()
    _, _, path = start_oauth(client)
    form_post(client, path, {"mobile": "6000000101"})
    otp = portal_db.query("SELECT code FROM otps WHERE mobile = %s", ("6000000101",))[0]["code"]
    consent = form_post(client, path, {"otp": otp})
    assert consent.status_code == 302
    assert form_post(client, path, {"mobile": "6000000102"}).status_code == 200
    assert client.get(consent.location).status_code == 400


def test_refresh_replay_revokes_current_descendant(portal_db):
    client = web_app.test_client()
    client_id, args = authorize_client(client, portal_db)
    first = client.post("/oauth/token", data=args).json
    def refresh(token):
        return client.post("/oauth/token", data={"grant_type": "refresh_token", "client_id": client_id, "refresh_token": token})
    second = refresh(first["refresh_token"])
    assert second.status_code == 200
    assert refresh(first["refresh_token"]).status_code == 400
    assert refresh(second.json["refresh_token"]).status_code == 400


def test_old_connection_revoke_ends_rotated_family(portal_db):
    client = web_app.test_client()
    client_id, args = authorize_client(client, portal_db)
    first = client.post("/oauth/token", data=args).json
    second = client.post("/oauth/token", data={"grant_type": "refresh_token", "client_id": client_id, "refresh_token": first["refresh_token"]}).json
    client.post("/oauth/revoke", data={"token": first["refresh_token"]})
    assert client.post("/oauth/token", data={"grant_type": "refresh_token", "client_id": client_id, "refresh_token": second["refresh_token"]}).status_code == 400


def test_citizen_login_and_logout_clear_prior_admin_and_draft(portal_db):
    with common.transaction() as (_, cur):
        cur.execute("INSERT INTO portal_users (mobile,password_hash) VALUES (%s,%s)", ("6000000101", portal.hash_password("synthetic-password")))
    client = web_app.test_client()
    with client.session_transaction() as state:
        state.update(admin=True, admin_user="old-user", form_data={"applicant_name": "Old citizen"}, doc_path="old-proof")
    assert form_post(client, "/status", {"mobile": "6000000101", "password": "synthetic-password"}).status_code == 302
    with client.session_transaction() as state:
        assert state.get("pending_status_mobile") == "6000000101"
        assert "admin" not in state and "form_data" not in state and "doc_path" not in state
        assert "portal_mobile" not in state
    code = portal_db.query("SELECT code FROM otps WHERE mobile=%s ORDER BY id DESC", ("6000000101",))[0]["code"]
    assert form_post(client, "/status/verify", {"otp": code}).status_code == 302
    with client.session_transaction() as state:
        assert state.get("portal_mobile") == state.get("mobile_verified") == "6000000101"
    assert form_post(client, "/logout").status_code == 302
    with client.session_transaction() as state:
        assert not state


def test_officer_can_download_only_portal_proof(portal_db, proof_for):
    document_id = proof_for("6000000101")
    with common.transaction() as (_, cur):
        path = documents.document_path(cur, "6000000101", document_id)
        cur.execute("INSERT INTO applications (application_no,block,doc_path) VALUES (%s,%s,%s) RETURNING id", ("SYNTHETIC", "Sonari", path))
        application_id = cur.fetchone()[0]
    client = web_app.test_client()
    url = f"/admin/application/{application_id}/proof"
    assert client.get(url).status_code == 403
    with client.session_transaction() as state:
        state["admin"] = True
    result = client.get(url)
    assert result.status_code == 200 and result.data.startswith(b"%PDF-")
    result.close()
    assert "attachment" in result.headers["Content-Disposition"]
    with common.transaction() as (_, cur):
        cur.execute("UPDATE applications SET doc_path=%s WHERE id=%s", (str(__import__('pathlib').Path('README.md').resolve()), application_id))
    assert client.get(url).status_code == 404


@pytest.mark.parametrize("content,name", [(b"%PDF-", "proof.pdf"), (b"\x89PNG\r\n\x1a\n", "proof.png"), (b"\xff\xd8\xff", "proof.jpg")])
def test_signature_only_proof_is_rejected(portal_db, content, name):
    from werkzeug.datastructures import FileStorage
    with pytest.raises(common.ToolError):
        documents.save_proof(FileStorage(stream=io.BytesIO(content), filename=name))


async def test_officer_sdk_rejects_coerced_integer_ids(portal_db, monkeypatch):
    from mcp.server.fastmcp import FastMCP
    from sevasetu.mcp import officer as officer_mcp
    server = FastMCP("strict-officer-inputs")
    officer_mcp.register_tools(server)
    for value in (True, "1", 1.0):
        with pytest.raises(Exception):
            await server.call_tool("officer_decide_application", {"application_id": value, "decision": "APPROVED", "reason": "Synthetic", "confirmed": True})
    assert portal_db.query("SELECT count(*) AS n FROM applications")[0]["n"] == 0


def test_stale_oauth_challenge_cannot_restore_previous_identity(portal_db):
    client = web_app.test_client()
    _, _, path = start_oauth(client)
    rid = parse_qs(urlparse(path).query)["rid"][0]
    form_post(client, path, {"mobile": "6000000101"})
    old_id = portal_db.query("SELECT pending_challenge_id FROM oauth_requests WHERE id=%s", (rid,))[0]["pending_challenge_id"]
    form_post(client, path, {"mobile": "6000000102"})
    assert oauth._bind_verified_citizen(rid, "6000000101", old_id) is False
    assert portal_db.query("SELECT subject FROM oauth_requests WHERE id=%s", (rid,))[0]["subject"] is None


def test_metadata_read_is_bounded_and_closed(portal_db, monkeypatch):
    class Oversized:
        is_redirect = False
        closed = False
        read = 0
        def __enter__(self):
            return self
        def __exit__(self, *args):
            self.closed = True
        def raise_for_status(self):
            pass
        def iter_content(self, chunk_size):
            assert chunk_size == 1
            for _ in range(100000):
                self.read += 1
                yield b"x"
    response = Oversized()
    def fake_get(*args, **kwargs):
        assert kwargs["stream"] is True and kwargs["allow_redirects"] is False
        return response
    monkeypatch.setenv("OAUTH_CLIENT_METADATA_HOSTS", "trusted.example")
    monkeypatch.setattr(oauth.http, "get", fake_get)
    assert oauth.load_client("https://trusted.example/client.json") is None
    assert response.closed and response.read == 65537


async def test_admin_can_revoke_program_token_immediately(portal_db):
    client = web_app.test_client()
    assert form_post(client, "/admin/tokens", {"revoke_program": "nonexistent"}).status_code == 302
    with client.session_transaction() as state:
        state.update(admin=True, admin_user=portal.ADMIN_USERNAME)
    result = form_post(client, "/admin/tokens", {"audience": oauth.ISSUER + "/mcp/officer", "days": "1", "label": "Synthetic token"})
    assert result.status_code == 200
    raw = re.search(r"<pre[^>]*>([^<]+)</pre>", result.data.decode()).group(1).strip()
    verifier = common.PortalTokenVerifier("officer", oauth.ISSUER + "/mcp/officer")
    access = await verifier.verify_token(raw)
    assert access is not None
    jti = jwt.decode(raw, options={"verify_signature": False})["jti"]
    assert form_post(client, "/admin/tokens", {"revoke_program": jti}).status_code == 200
    assert await verifier.verify_token(raw) is None


def test_dob_login_alone_cannot_read_or_withdraw(portal_db):
    client = web_app.test_client()
    with client.session_transaction() as state:
        state.update(logged_in=True, portal_mobile="6000000101")
    assert client.get("/application/1").status_code == 302
    assert client.get("/ack/1.pdf").status_code == 403
    assert form_post(client, "/application/1/withdraw").status_code == 302
    assert client.get("/status/connections").status_code == 302


def test_old_consent_screen_cannot_approve_new_identity(portal_db):
    client = web_app.test_client()
    _, _, login = start_oauth(client)
    form_post(client, login, {"mobile": "6000000101"})
    code = portal_db.query("SELECT code FROM otps WHERE mobile=%s", ("6000000101",))[0]["code"]
    consent = form_post(client, login, {"otp": code}).location
    binding = re.search(r'name="consent_binding" value="([^"]+)"', client.get(consent).data.decode()).group(1)
    form_post(client, login, {"mobile": "6000000102"})
    code = portal_db.query("SELECT code FROM otps WHERE mobile=%s", ("6000000102",))[0]["code"]
    form_post(client, login, {"otp": code})
    assert form_post(client, consent, {"decision": "allow", "consent_binding": binding}).status_code == 400
    assert portal_db.query("SELECT count(*) AS n FROM oauth_codes")[0]["n"] == 0


def test_consent_identity_change_during_request_cannot_mint_stale_subject(portal_db, monkeypatch):
    client = web_app.test_client()
    _, _, login = start_oauth(client)
    form_post(client, login, {"mobile": "6000000101"})
    code = portal_db.query("SELECT code FROM otps WHERE mobile=%s", ("6000000101",))[0]["code"]
    consent = form_post(client, login, {"otp": code}).location
    binding = re.search(r'name="consent_binding" value="([^"]+)"', client.get(consent).data.decode()).group(1)
    original_load = oauth._load_request
    def changed_after_read(rid):
        loaded = original_load(rid)
        with common.transaction() as (_, cur):
            cur.execute("UPDATE oauth_requests SET subject=%s WHERE id=%s", ("citizen:6000000102", rid))
        return loaded
    monkeypatch.setattr(oauth, "_load_request", changed_after_read)
    assert form_post(client, consent, {"decision": "allow", "consent_binding": binding}).status_code == 400
    assert portal_db.query("SELECT count(*) AS n FROM oauth_codes")[0]["n"] == 0


def test_truncated_jpeg_cannot_be_age_proof(portal_db):
    from PIL import Image
    from werkzeug.datastructures import FileStorage
    buffer = io.BytesIO()
    Image.new("RGB", (32, 32), "white").save(buffer, format="JPEG")
    for removed in (2, 10):
        with pytest.raises(common.ToolError):
            documents.save_proof(FileStorage(stream=io.BytesIO(buffer.getvalue()[:-removed]), filename="proof.jpg"))


def test_pension_amount_is_read_from_policy_by_assistant_and_portal(portal_db, monkeypatch):
    import configparser
    from pathlib import Path
    from sevasetu.domain import pension
    from sevasetu.mcp import citizen
    policy = configparser.ConfigParser()
    policy.read(Path(pension.__file__).with_name("policy.ini"), encoding="utf-8")
    configured = policy.getint("pension", "monthly_amount_rupees")
    assert pension.DEFAULT_POLICY.monthly_amount_rupees == portal.MONTHLY_PENSION_RUPEES == configured

    assert configured != 375
    monkeypatch.setattr(portal, "MONTHLY_PENSION_RUPEES", 375)
    monkeypatch.setattr(citizen, "current_principal", lambda role: None)
    assert citizen.citizen_scheme_info()["monthly_pension_rupees"] == 375
    client = web_app.test_client()
    for path in ("/", "/about"):
        page = client.get(path).get_data(as_text=True)
        assert "Rs. 375" in page and "Rs. %d" % configured not in page, path


def test_no_hard_coded_pension_amount_in_source():
    from pathlib import Path
    source = Path(__file__).resolve().parents[1] / "src"
    amount = re.compile(r"(Rs\.?|₹|INR)\s*\d|pension_rupees\"?\s*[:=]\s*\d")
    offenders = [str(path.relative_to(source)) for path in source.rglob("*")
                 if path.suffix in (".py", ".html") and amount.search(path.read_text(encoding="utf-8"))]
    assert offenders == []


def _spied_database(portal_db, statements, after_empty_key_read=None):
    """Record SQL sent by signing_key(); optionally act once after its first empty key read."""
    def connect():
        connection = portal_db()
        make_cursor = connection.cursor

        def cursor():
            cur = make_cursor()
            execute, fetchone = cur.execute, cur.fetchone

            def spy_execute(sql, params=()):
                statements.append(sql)
                return execute(sql, params)

            def spy_fetchone():
                row = fetchone()
                if row is None and after_empty_key_read and "FROM oauth_keys" in statements[-1]:
                    after_empty_key_read()
                return row

            cur.execute, cur.fetchone = spy_execute, spy_fetchone
            return cur

        connection.cursor = cursor
        return connection
    return connect


def _insert_key(portal_db, kid, created_at):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    pem = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption()).decode("ascii")
    connection = portal_db()
    try:
        connection.cursor().execute("INSERT INTO oauth_keys (kid, private_pem, created_at) VALUES (%s, %s, %s)",
                                    (kid, pem, created_at))
        connection.commit()
    finally:
        connection.close()


def test_signing_key_creation_rechecks_under_lock_after_competing_insert(portal_db, monkeypatch):
    statements, competed = [], []

    def other_process_commits_first():
        if not competed:
            competed.append(True)
            _insert_key(portal_db, "competitor-kid", datetime(2026, 1, 1))

    monkeypatch.setattr(oauth, "_KEY_CACHE", {})
    monkeypatch.setattr(portal, "get_db", _spied_database(portal_db, statements, other_process_commits_first))
    kid, _ = oauth.signing_key()
    assert competed and kid == "competitor-kid"
    assert [row["kid"] for row in portal_db.query("SELECT kid FROM oauth_keys")] == ["competitor-kid"]
    assert any("pg_advisory_xact_lock" in sql for sql in statements)


def test_concurrent_first_signing_key_calls_agree_on_one_key(portal_db, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    monkeypatch.setattr(oauth, "_KEY_CACHE", {})
    statements = []
    monkeypatch.setattr(portal, "get_db", _spied_database(portal_db, statements))
    ready = Barrier(4, timeout=10)

    def first_call():
        ready.wait()
        return oauth.signing_key()[0]

    with ThreadPoolExecutor(max_workers=4) as pool:
        kids = [future.result(timeout=60) for future in [pool.submit(first_call) for _ in range(4)]]
    rows = portal_db.query("SELECT kid FROM oauth_keys")
    assert len(rows) == 1 and set(kids) == {rows[0]["kid"]}
    assert any("pg_advisory_xact_lock" in sql for sql in statements)


def test_existing_signing_key_is_loaded_without_lock(portal_db, monkeypatch):
    _insert_key(portal_db, "existing-kid", datetime(2026, 1, 1))
    statements = []
    monkeypatch.setattr(oauth, "_KEY_CACHE", {})
    monkeypatch.setattr(portal, "get_db", _spied_database(portal_db, statements))
    assert oauth.signing_key()[0] == "existing-kid"
    assert not any("pg_advisory_xact_lock" in sql for sql in statements)
    assert portal_db.query("SELECT count(*) AS n FROM oauth_keys")[0]["n"] == 1
