"""Real OAuth sign-in over HTTP, as a tester's browser does it (trd.md section 9.2).

Citizens read the OTP from the Simulated SMS panel on the sign-in page (D1), so
the harness never needs the department password. Errors name only the step that
failed; tokens, OTPs and passwords never appear in messages or reprs.
"""

import base64
import hashlib
import re
import secrets
import time
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlparse

import httpx

from evaluations.model.safety import require_loopback_url
from sevasetu.evaluation.model_report import SYNTHETIC_MOBILE

REDIRECT_URI = "http://127.0.0.1/callback"
CLIENT_NAME = "Sewa Setu evaluation harness"
OTP_IN_PANEL = re.compile(r"Your Sewa Setu OTP is (\d{6})")
OTP_POLLS = 5


class SignInError(Exception):
    """A sign-in step failed; carries the step name and nothing from the response."""

    def __init__(self, step: str):
        super().__init__("Sign-in failed at step: " + step)
        self.step = step


@dataclass(frozen=True)
class SignIn:
    role: str
    subject: str
    client_id: str
    access_token: str = field(repr=False)
    refresh_token: str = field(repr=False)


def sign_in(http: httpx.Client, role: str, *, mobile=None, username=None, password=None,
            wait=time.sleep) -> SignIn:
    """Register, authorize with PKCE, sign in, consent and exchange the code."""
    base = str(http.base_url).rstrip("/")
    require_loopback_url(base)
    if role == "citizen" and not (isinstance(mobile, str) and SYNTHETIC_MOBILE.fullmatch(mobile)):
        raise ValueError("Citizen sign-in needs a mobile in the synthetic range")
    if role not in ("citizen", "officer"):
        raise ValueError("Unknown role")
    resource = base + "/mcp/" + role
    registered = http.post("/oauth/register", json={"redirect_uris": [REDIRECT_URI], "client_name": CLIENT_NAME})
    client_id = _json(registered, "register").get("client_id")
    if not client_id:
        raise SignInError("register")
    verifier, state = secrets.token_urlsafe(48), secrets.token_urlsafe(16)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    authorized = http.get("/oauth/authorize", params={
        "client_id": client_id, "redirect_uri": REDIRECT_URI, "response_type": "code", "scope": role,
        "resource": resource, "state": state, "code_challenge": challenge, "code_challenge_method": "S256"})
    login = _location(authorized, "authorize")
    if not (login.startswith("/") or login.startswith(base + "/")):
        # An error redirect goes to the client's callback; never follow it off the target.
        raise SignInError("authorize")
    page = _page(http.get(login), "login")
    if role == "citizen":
        page = _page(http.post(login, data={"csrf_token": _hidden(page, "csrf_token", "login"), "mobile": mobile}),
                     "mobile")
        code = _read_otp(http, login, page, wait)
        verified = http.post(login, data={"csrf_token": _hidden(page, "csrf_token", "otp"), "otp": code})
        consent = _location(verified, "otp_verify")
    else:
        signed = http.post(login, data={"csrf_token": _hidden(page, "csrf_token", "login"),
                                        "username": username or "", "password": password or ""})
        consent = _location(signed, "officer_login")
    page = _page(http.get(consent), "consent")
    allowed = http.post(consent, data={"csrf_token": _hidden(page, "csrf_token", "consent"),
                                       "consent_binding": _hidden(page, "consent_binding", "consent"),
                                       "decision": "allow"})
    query = parse_qs(urlparse(_location(allowed, "consent")).query)
    if query.get("state") != [state] or not query.get("code"):
        raise SignInError("consent")
    tokens = _json(http.post("/oauth/token", data={
        "grant_type": "authorization_code", "client_id": client_id, "code": query["code"][0],
        "code_verifier": verifier, "redirect_uri": REDIRECT_URI, "resource": resource}), "token")
    if not tokens.get("access_token") or not tokens.get("refresh_token"):
        raise SignInError("token")
    subject = role + ":" + (mobile if role == "citizen" else username)
    return SignIn(role, subject, client_id, tokens["access_token"], tokens["refresh_token"])


def revoke(http: httpx.Client, signed_in: SignIn) -> None:
    """Sign out, as a kiosk operator does between citizens."""
    require_loopback_url(str(http.base_url).rstrip("/"))
    response = http.post("/oauth/revoke", data={"token": signed_in.refresh_token, "client_id": signed_in.client_id})
    if response.status_code != 200:
        raise SignInError("revoke")


def _read_otp(http, login, page, wait):
    # The simulator delivers after 1 to 4 seconds; the panel says so and offers a refresh.
    for attempt in range(OTP_POLLS):
        codes = OTP_IN_PANEL.findall(page)
        if codes:
            return codes[0]  # newest first
        if attempt < OTP_POLLS - 1:
            wait(2)
            page = _page(http.get(login), "otp")
    raise SignInError("otp")


def _json(response, step):
    if response.status_code not in (200, 201):
        raise SignInError(step)
    try:
        value = response.json()
    except ValueError:
        raise SignInError(step) from None
    if not isinstance(value, dict):
        raise SignInError(step)
    return value


def _location(response, step):
    if response.status_code not in (302, 303) or not response.headers.get("location"):
        raise SignInError(step)
    return response.headers["location"]


def _page(response, step):
    if response.status_code != 200:
        raise SignInError(step)
    return response.text


def _hidden(page, name, step):
    match = re.search(r'name="%s" value="([^"]+)"' % name, page)
    if not match:
        raise SignInError(step)
    return match.group(1)
