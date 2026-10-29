"""Direct proof upload through the ticket link (D4): the ticket is the only credential."""
import io
from datetime import datetime, timedelta
from types import SimpleNamespace
from urllib.parse import urlparse

import pytest

from sevasetu import documents, portal
from sevasetu.database.connection import transaction
from sevasetu.mcp import citizen
from sevasetu.web.application import app as web_app
from tests.test_shared import form_post, valid_pdf

MOBILE = "6000000601"
CURL = {"Accept": "*/*", "User-Agent": "curl/8.9.1"}
BROWSER = {"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}
EXPIRED = "This link has expired. Ask your assistant for a new one."
ATTACHED = "Your document is attached. Go back to your assistant to check and submit your application."


@pytest.fixture
def link(portal_db):
    ticket = documents.issue_document_ticket(MOBILE)
    return ticket["document_id"], urlparse(ticket["upload_url"]).path


def direct_upload(path, content, filename="proof.pdf"):
    # A fresh client for every call: no cookie, no session, no CSRF token.
    return web_app.test_client().post(path, headers=CURL, content_type="multipart/form-data",
                                      data={"document": (io.BytesIO(content), filename)})


def stored_path(document_id):
    with transaction() as (_, cur):
        cur.execute("SELECT doc_path FROM mcp_documents WHERE document_id = %s", (document_id,))
        return cur.fetchone()[0]


def test_sessionless_upload_attaches_proof_and_preview_succeeds(link, monkeypatch):
    document_id, path = link
    response = direct_upload(path, valid_pdf())
    assert response.status_code == 200
    assert response.mimetype == "text/plain"
    assert response.get_data(as_text=True).strip() == ATTACHED
    assert "Set-Cookie" not in response.headers
    assert stored_path(document_id).startswith(portal.UPLOAD_DIR)
    principal = SimpleNamespace(subject="citizen:" + MOBILE, role="citizen", identity=MOBILE)
    monkeypatch.setattr(citizen, "current_principal", lambda role: principal)
    monkeypatch.setattr(portal, "now_ist", lambda: datetime(2026, 10, 13, 12))
    preview = citizen.citizen_preview_application({
        "applicant_name": "Synthetic Applicant", "dob": "05/03/1956", "gender": "Female",
        "marital_status": "Widowed", "husband_name": "", "village": "Char village", "block": "Sonari",
        "bank_account": "600000060101", "ifsc": ""}, document_id)
    assert preview["ok"] and preview["can_submit"], preview


def test_reused_ticket_is_refused_and_proof_kept(link):
    document_id, path = link
    assert direct_upload(path, valid_pdf()).status_code == 200
    first = stored_path(document_id)
    again = direct_upload(path, valid_pdf())
    assert again.status_code == 404
    assert again.get_data(as_text=True).strip() == EXPIRED
    assert stored_path(document_id) == first


def test_expired_ticket_is_refused(link):
    document_id, path = link
    with transaction() as (_, cur):
        cur.execute("UPDATE mcp_documents SET ticket_expires_at = %s WHERE document_id = %s",
                    (datetime.now() - timedelta(seconds=1), document_id))
    response = direct_upload(path, valid_pdf())
    assert response.status_code == 404 and response.get_data(as_text=True).strip() == EXPIRED
    assert stored_path(document_id) is None


def test_unknown_ticket_is_refused(portal_db):
    assert direct_upload("/agent-upload/not-a-real-ticket", valid_pdf()).status_code == 404


@pytest.mark.parametrize("content, filename, message", [
    (b"not a pdf", "proof.pdf", "Choose a valid JPG, PNG or PDF file."),
    (b"%PDF-1.4 broken", "proof.pdf", "Choose a readable, unencrypted JPG, PNG or PDF file."),
    (b"%PDF-" + b"0" * (5 * 1024 * 1024), "proof.pdf", "Choose a nonempty JPG, PNG or PDF up to 5 MB."),
    (b"GIF89a", "proof.gif", "Choose a valid JPG, PNG or PDF file."),
], ids=["wrong-signature", "unreadable-pdf", "too-large", "wrong-type"])
def test_bad_file_is_refused_with_the_validator_message(link, content, filename, message):
    document_id, path = link
    response = direct_upload(path, content, filename)
    assert response.status_code == 400
    assert response.get_data(as_text=True).strip() == message
    assert stored_path(document_id) is None
    # A refused file does not use up the link.
    assert direct_upload(path, valid_pdf()).status_code == 200


SIZE_MESSAGE = "Choose a nonempty JPG, PNG or PDF up to 5 MB."


def test_request_over_the_body_limit_gets_the_size_message(link):
    document_id, path = link
    oversized = b"%PDF-" + b"0" * (7 * 1024 * 1024)
    response = direct_upload(path, oversized)
    assert response.status_code == 400 and response.mimetype == "text/plain"
    assert response.get_data(as_text=True).strip() == SIZE_MESSAGE
    browser = web_app.test_client().post(path, headers=BROWSER, content_type="multipart/form-data",
                                         data={"document": (io.BytesIO(oversized), "proof.pdf")})
    page = browser.get_data(as_text=True)
    assert browser.status_code == 400 and 'role="alert"' in page and SIZE_MESSAGE in page
    assert 'name="document"' in page
    assert stored_path(document_id) is None
    assert direct_upload(path, valid_pdf()).status_code == 200


def test_body_limit_elsewhere_keeps_the_default_response(portal_db):
    response = web_app.test_client().post("/apply", data={"blob": "x" * (7 * 1024 * 1024)})
    assert response.status_code == 413


def test_missing_file_field_is_refused(link):
    _, path = link
    response = web_app.test_client().post(path, headers=CURL, data={"other": "value"})
    assert response.status_code == 400
    assert response.get_data(as_text=True).strip() == "Choose your age-proof document."


def test_plain_text_never_echoes_the_file(link):
    _, path = link
    response = direct_upload(path, valid_pdf(), "../../secret-name.pdf")
    body = response.get_data(as_text=True)
    assert "secret-name" not in body and "Synthetic test document" not in body
    assert portal.UPLOAD_DIR not in body


@pytest.mark.parametrize("path, data", [
    ("/apply", {"mobile": MOBILE, "captcha": "2"}),
    ("/verify", {"otp": "123456"}),
    ("/logout", {}),
    ("/oauth/login?rid=x", {"mobile": MOBILE}),
    ("/admin", {"username": "x", "password": "y"}),
    ("/status/reset", {"mobile": MOBILE}),
])
def test_csrf_still_enforced_on_every_other_post_route(portal_db, path, data):
    response = web_app.test_client().post(path, data=data)
    assert response.status_code == 400
    assert "Security token expired" in response.get_data(as_text=True)


def test_browser_pages_follow_the_upload_states(link):
    document_id, path = link
    client = web_app.test_client()
    ready = client.get(path, headers=BROWSER)
    page = ready.get_data(as_text=True)
    assert ready.mimetype == "text/html"
    assert "Attach age proof for your assistant" in page
    assert "birth certificate, school leaving certificate or Voter ID" in page
    assert "JPG, PNG or PDF, up to 5 MB" in page
    assert "10 more minutes" in page
    assert '<label for="document">' in page and 'accept=".jpg,.jpeg,.png,.pdf"' in page
    error = form_post(client, path, {"document": (io.BytesIO(b"fake"), "proof.pdf")},
                      headers=BROWSER, content_type="multipart/form-data")
    page = error.get_data(as_text=True)
    assert error.status_code == 400
    assert 'role="alert"' in page and "autofocus" in page and "Choose a valid JPG, PNG or PDF file." in page
    assert 'name="document"' in page
    done = form_post(client, path, {"document": (io.BytesIO(valid_pdf()), "proof.pdf")},
                     headers=BROWSER, content_type="multipart/form-data")
    assert done.status_code == 200 and ATTACHED in done.get_data(as_text=True)
    used = client.get(path, headers=BROWSER)
    assert used.status_code == 404 and EXPIRED in used.get_data(as_text=True)
    assert used.mimetype == "text/html"


def test_browser_form_works_without_a_csrf_token(link):
    document_id, path = link
    response = web_app.test_client().post(path, headers=BROWSER, content_type="multipart/form-data",
                                          data={"document": (io.BytesIO(valid_pdf()), "proof.pdf")})
    assert response.status_code == 200 and ATTACHED in response.get_data(as_text=True)


def test_upload_instructions_offer_the_direct_route(portal_db):
    instructions = documents.issue_document_ticket(MOBILE)["instructions"]
    assert 'multipart POST' in instructions and 'field "document"' in instructions
    assert "curl -F 'document=@\"<file>\"' '<upload_url>'" in instructions
    assert "confirm the file name with the citizen" in instructions
    assert "Do not search for files" in instructions
    assert "citizen_preview_application with the same document_id" in instructions
    assert "OTP" in instructions


def test_unexpected_error_log_never_records_the_ticket(link, monkeypatch, caplog):
    _, path = link
    ticket = path.rsplit("/", 1)[1]

    def broken(document):
        raise RuntimeError("synthetic storage fault")

    monkeypatch.setattr(documents, "save_proof", broken)
    monkeypatch.setitem(web_app.config, "PROPAGATE_EXCEPTIONS", False)
    with caplog.at_level("ERROR"):
        response = direct_upload(path, valid_pdf())
    assert response.status_code == 500
    # The path is the credential; the fault itself stays diagnosable.
    assert ticket not in caplog.text
    assert "/agent-upload/REDACTED [POST]" in caplog.text and "synthetic storage fault" in caplog.text
