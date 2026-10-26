"""Checkpoint 2: a tester completes the citizen path with only what a test deployment shows.

Browser sign-in reads the OTP from the Simulated SMS panel, the proof is uploaded
directly to the ticket link without a browser session, and the assistant submits
through the real MCP transport. The database and the gateway are then checked.
"""
import hashlib
import json
import re
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from sevasetu import portal
from sevasetu.auth import oauth
from tests.test_shared import valid_pdf
from tests.test_simulated_sms import gateway  # noqa: F401  (pytest fixture)

MOBILE = "6000000701"
VERIFIER = "t" * 43


def hidden(page, name):
    return re.search(r'name="%s" value="([^"]+)"' % name, page).group(1)


async def browser_sign_in(browser):
    """What the tester does in the browser the assistant opened."""
    registration = await browser.post("/oauth/register", json={
        "redirect_uris": ["http://localhost/callback"], "client_name": "Tester assistant"})
    client_id = registration.json()["client_id"]
    authorize = await browser.get("/oauth/authorize", params={
        "client_id": client_id, "redirect_uri": "http://localhost/callback", "response_type": "code",
        "scope": "citizen", "resource": oauth.ISSUER + "/mcp/citizen", "state": "tester",
        "code_challenge_method": "S256",
        "code_challenge": oauth._b64url(hashlib.sha256(VERIFIER.encode()).digest())})
    login = authorize.headers["location"]
    page = (await browser.get(login)).text
    page = (await browser.post(login, data={"csrf_token": hidden(page, "csrf_token"), "mobile": MOBILE})).text
    codes = re.findall(r"Your Sewa Setu OTP is (\d{6})", page)
    assert len(codes) == 1, "the panel must show exactly this browser's OTP"
    consent = await browser.post(login, data={"csrf_token": hidden(page, "csrf_token"), "otp": codes[0]})
    assert consent.status_code == 302
    page = (await browser.get(consent.headers["location"])).text
    allowed = await browser.post(consent.headers["location"], data={
        "csrf_token": hidden(page, "csrf_token"), "consent_binding": hidden(page, "consent_binding"),
        "decision": "allow"})
    code = parse_qs(urlparse(allowed.headers["location"]).query)["code"][0]
    token = await browser.post("/oauth/token", data={
        "grant_type": "authorization_code", "client_id": client_id, "code": code,
        "code_verifier": VERIFIER, "redirect_uri": "http://localhost/callback",
        "resource": oauth.ISSUER + "/mcp/citizen"})
    assert token.status_code == 200
    return token.json()["access_token"]


def payload(result):
    return result.structuredContent or json.loads(result.content[0].text)


async def test_tester_signs_in_uploads_directly_submits_and_gets_the_sms(gateway, portal_db):
    from sevasetu.asgi import create_application
    application = create_application()
    transport = httpx.ASGITransport(app=application)
    data = {"applicant_name": "Synthetic Tester Widow", "dob": "05/03/1956", "gender": "Female",
            "marital_status": "Widowed", "husband_name": "", "village": "Char village",
            "block": "Sonari", "bank_account": "600000070101", "ifsc": ""}
    async with application.router.lifespan_context(application):
        async with httpx.AsyncClient(transport=transport, base_url=oauth.ISSUER) as browser:
            access_token = await browser_sign_in(browser)
        async with httpx.AsyncClient(transport=transport, base_url=oauth.ISSUER, timeout=20,
                                     headers={"Authorization": "Bearer " + access_token}) as http:
            async with streamable_http_client(oauth.ISSUER + "/mcp/citizen", http_client=http) as (read, write, _):
                async with ClientSession(read, write, read_timeout_seconds=timedelta(seconds=20)) as mcp:
                    await mcp.initialize()
                    eligibility = payload(await mcp.call_tool("citizen_check_eligibility",
                                                              {"dob": data["dob"], "block": "Sonari"}))
                    assert eligibility["eligible"] is True, eligibility
                    upload = payload(await mcp.call_tool("citizen_prepare_document_upload", {}))
                    # Route B: the client sends the file the citizen named; no cookie, no CSRF token.
                    async with httpx.AsyncClient(transport=transport) as sessionless:
                        sent = await sessionless.post(upload["upload_url"], headers={"Accept": "*/*"},
                                                      files={"document": ("proof.pdf", valid_pdf(), "application/pdf")})
                    assert sent.status_code == 200 and sent.text.startswith("Your document is attached.")
                    assert "set-cookie" not in sent.headers
                    preview = payload(await mcp.call_tool("citizen_preview_application",
                                                          {"data": data, "document_id": upload["document_id"]}))
                    assert preview["can_submit"] is True, preview
                    submitted = payload(await mcp.call_tool("citizen_submit_application", {
                        "data": data, "document_id": upload["document_id"], "declaration_confirmed": True}))
                    assert submitted["ok"] is True, submitted
    rows = portal_db.query("SELECT id, application_no, status, doc_path FROM applications WHERE mobile = %s", (MOBILE,))
    assert len(rows) == 1 and rows[0]["status"] == "PENDING" and rows[0]["doc_path"]
    assert rows[0]["application_no"] == submitted["application_no"]
    audit = portal_db.query("SELECT action, actor FROM audit_log WHERE application_id = %s", (rows[0]["id"],))
    assert audit == [{"action": "SUBMIT", "actor": "applicant:" + MOBILE}]
    texts = [m["text"] for m in gateway.messages if m["to"] == MOBILE]
    assert portal.APPLICATION_RECEIVED_SMS % rows[0]["application_no"] in texts
