"""Manual, opt-in PostgreSQL concurrency gates using only synthetic records.

These tests are outside pyproject.toml's default test-file pattern. They create the supplied
schema in an EMPTY, dedicated database whose explicit name starts sewasetu_eval_.
They never load database/seed/seed.sql, delete rows, drop objects or remove the database.
A second invocation therefore needs a newly created empty scratch database.

After manually preparing PostgreSQL and setting SEWASETU_TEST_DATABASE_URL, run:
  .\\.venv\\Scripts\\python.exe -m pytest tests/integration/postgres.py -q \
      --basetemp .pytest_tmp/postgres-UNIQUE_RUN_NAME

Collection alone does not connect, create the schema or import the portal.
The tool calls use synthetic principals to isolate persistence races; they do
not constitute external-client, OAuth sign-in or production-load verification.
"""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
import os
from pathlib import Path
import re
from threading import Barrier
from types import SimpleNamespace

import psycopg2
from psycopg2.extensions import parse_dsn
import pytest


ROOT = Path(__file__).resolve().parents[2]
TEST_CLOCK = datetime(2026, 10, 13, 12)


def _scratch_temp(configured_temp):
    """Return a NEW scratch path without creating, deleting or changing anything."""
    if not configured_temp:
        raise ValueError("Provide --basetemp in a new project scratch subdirectory.")
    workspace = ROOT.resolve()
    target = Path(configured_temp)
    if not target.is_absolute():
        target = workspace / target
    # Dangling symlinks are existing objects too; resolving first could hide one.
    if target.exists() or target.is_symlink():
        raise ValueError("Refusing existing basetemp: choose a new unused scratch path.")
    resolved = target.resolve()
    try:
        components = resolved.relative_to(workspace).parts
    except ValueError:
        raise ValueError("Refusing basetemp outside this project.") from None
    if len(components) < 2 or components[0] not in ("local-data", ".pytest_tmp"):
        raise ValueError("Use a new child path under local-data or .pytest_tmp only.")
    if resolved.exists() or resolved.is_symlink():
        raise ValueError("Refusing existing basetemp: choose a new unused scratch path.")
    return resolved


def _query(factory, sql, parameters=()):
    with closing(factory()) as connection, connection:
        with connection.cursor() as cursor:
            cursor.execute(sql, parameters)
            return cursor.fetchall() if cursor.description else []


def _race(*operations):
    """Concurrent stress attempt; scheduling does not prove every lock interleaving."""
    ready = Barrier(len(operations), timeout=10)

    def request(operation):
        ready.wait()
        return operation()

    with ThreadPoolExecutor(max_workers=len(operations)) as pool:
        futures = [pool.submit(request, operation) for operation in operations]
        return [future.result(timeout=30) for future in futures]


@pytest.fixture(scope="session")
def pg_database(pytestconfig):
    """Refuse accidental production use before any schema/record mutation."""
    dsn = os.environ.get("SEWASETU_TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("Real PostgreSQL gate pending: SEWASETU_TEST_DATABASE_URL is unset.")
    try:
        temporary_root = _scratch_temp(pytestconfig.option.basetemp)
    except ValueError as error:
        pytest.fail(str(error), pytrace=False)
    try:
        configured_name = parse_dsn(dsn).get("dbname", "")
    except psycopg2.Error:
        pytest.fail("The explicit scratch-database DSN is invalid; its value is not logged.", pytrace=False)
    if not re.fullmatch(r"sewasetu_eval_[a-zA-Z0-9_]+", configured_name) or len(configured_name) > 63:
        pytest.fail("Refusing DSN: explicitly name a dedicated sewasetu_eval_* database.", pytrace=False)
    # pytest's tmp_path fixture otherwise removes an existing basetemp. Validate
    # first, then create only the parent and pin the exact absolute scratch path.
    temporary_root.parent.mkdir(parents=True, exist_ok=True)
    pytestconfig.option.basetemp = str(temporary_root)

    def connect():
        try:
            return psycopg2.connect(
                dsn,
                connect_timeout=5,
                options="-c search_path=public -c statement_timeout=15000 -c lock_timeout=10000",
                application_name="sewasetu-synthetic-postgres-checks",
            )
        except psycopg2.Error:
            pytest.fail("Cannot connect to the requested scratch database; check configuration privately.", pytrace=False)

    with closing(connect()) as connection, connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_database()")
            if cursor.fetchone()[0] != configured_name:
                pytest.fail("Refusing connection: actual database differs from the explicit scratch name.", pytrace=False)
            # Serialize competing invocations' freshness checks, then retain all
            # created objects so another invocation refuses this database.
            cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("sewasetu-eval-schema-init",))
            cursor.execute(
                "SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname NOT IN ('pg_catalog', 'information_schema') "
                "AND n.nspname NOT LIKE 'pg_toast%' "
                "AND c.relkind IN ('r', 'p', 'v', 'm', 'f', 'S') LIMIT 1"
            )
            if cursor.fetchone():
                pytest.fail("Refusing nonempty scratch database: pre-existing user tables or objects exist.", pytrace=False)
            cursor.execute((ROOT / "database" / "schema.sql").read_text(encoding="utf-8"))
    # Deliberately no database teardown or seed snapshot access.
    return connect


@pytest.fixture
def runtime(pg_database, monkeypatch, tmp_path):
    """Synthetic identities, local proof storage and a test-only scheme clock."""
    if not tmp_path.resolve().is_relative_to(ROOT.resolve()):
        pytest.fail("Use --basetemp under this project (for example .pytest_tmp/postgres-UNIQUE).", pytrace=False)
    monkeypatch.setenv("SECRET_KEY", "synthetic-postgres-test-session-key")
    monkeypatch.setenv("PUBLIC_BASE_URL", "http://localhost:8000")
    monkeypatch.setenv("MCP_ENABLED_BLOCKS", "Sonari,Rajapara")
    monkeypatch.delenv("SEWA_LOG_DIR", raising=False)

    from sevasetu import portal
    from sevasetu.web.application import app as web_app
    from sevasetu.auth import otp as auth_security
    from sevasetu.mcp import citizen as citizen_mcp
    from sevasetu.mcp import common as mcp_common
    from sevasetu import documents
    from sevasetu.auth import oauth
    from sevasetu.mcp import officer as officer_mcp

    monkeypatch.setattr(portal, "get_db", pg_database)
    from sevasetu.database import connection
    monkeypatch.setattr(connection, "connect", pg_database)
    monkeypatch.setattr(portal, "UPLOAD_DIR", str(tmp_path / "proofs"))
    monkeypatch.setattr(portal, "now_ist", lambda: TEST_CLOCK)
    monkeypatch.setattr(portal, "send_sms", lambda *args, **kwargs: None)
    monkeypatch.setattr(portal, "ADMIN_USERNAME", "synthetic-officer")
    monkeypatch.setattr(oauth, "ISSUER", "http://localhost:8000")
    monkeypatch.setitem(web_app.config, "TESTING", True)
    monkeypatch.setitem(web_app.config, "SESSION_COOKIE_SECURE", False)
    identity = {"mobile": "9801000000"}

    def principal(role):
        actor = identity["mobile"] if role == "citizen" else portal.ADMIN_USERNAME
        return mcp_common.Principal(role + ":" + actor, role, actor)

    monkeypatch.setattr(mcp_common, "current_principal", principal)
    monkeypatch.setattr(citizen_mcp, "current_principal", principal)
    return SimpleNamespace(
        portal=portal, web_app=web_app, citizen=citizen_mcp, officer=officer_mcp,
        common=mcp_common, documents=documents, auth=auth_security, oauth=oauth,
        database=pg_database, identity=identity, proof_directory=tmp_path,
    )


def _data(bank_account):
    # Gates share one database and one DOB, so each passes its own account;
    # otherwise the one-live-application-per-beneficiary rule refuses later gates.
    return {
        "applicant_name": "Synthetic Maya Das",
        "dob": "13/10/1960",
        "gender": "Female",
        "marital_status": "Widowed",
        "husband_name": "",
        "village": "Synthetic Sonari village",
        "block": "Sonari",
        "bank_account": bank_account,
        "ifsc": "SBIN0003077",
    }


def _proof(runtime, mobile):
    from fpdf import FPDF

    ticket = runtime.documents.issue_document_ticket(mobile)
    path = runtime.proof_directory / (ticket["document_id"] + ".pdf")
    assert len(str(path)) <= 200, "Choose a shorter workspace-local basetemp path."
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.cell(0, 10, "Synthetic age proof for persistence tests only")
    path.write_bytes(bytes(pdf.output()))
    with runtime.common.transaction() as (_, cursor):
        cursor.execute("UPDATE mcp_documents SET doc_path = %s WHERE document_id = %s", (str(path), ticket["document_id"]))
    return ticket["document_id"], str(path)


def _submission_counts(runtime, mobile):
    applications = _query(runtime.database, "SELECT id, status FROM applications WHERE mobile = %s", (mobile,))
    assert len(applications) == 1, "Competing requests must create exactly one application."
    application_id, status = applications[0]
    assert status == "PENDING"
    assert _query(runtime.database, "SELECT action, actor FROM audit_log WHERE application_id = %s", (application_id,)) == [("SUBMIT", "applicant:" + mobile)]
    assert _query(runtime.database, "SELECT count(*) FROM portal_users WHERE mobile = %s", (mobile,)) == [(1,)]
    return application_id


def test_concurrent_citizen_submissions_create_one_application_and_audit(runtime):
    mobile = "9801000001"
    runtime.identity["mobile"] = mobile
    document_id, _ = _proof(runtime, mobile)

    def submit():
        return runtime.citizen.citizen_submit_application(_data("12" + mobile), document_id, declaration_confirmed=True)

    results = _race(submit, submit, submit, submit)
    assert sum(result["ok"] for result in results) == 1
    assert [result["error"]["code"] for result in results if not result["ok"]] == ["active_application_exists"] * 3
    _submission_counts(runtime, mobile)


def test_competing_officer_decisions_commit_one_outcome_and_audit(runtime):
    mobile = "9801000002"
    runtime.identity["mobile"] = mobile
    document_id, _ = _proof(runtime, mobile)
    submitted = runtime.citizen.citizen_submit_application(_data("12" + mobile), document_id, declaration_confirmed=True)
    assert submitted["ok"]
    application_id = submitted["application_id"]
    results = _race(
        lambda: runtime.officer.officer_decide_application(application_id, "APPROVED", "Synthetic proof verified", confirmed=True),
        lambda: runtime.officer.officer_decide_application(application_id, "REJECTED", "Synthetic proof rejected", confirmed=True),
    )
    winners = [result for result in results if result["ok"]]
    assert len(winners) == 1
    assert [result["error"]["code"] for result in results if not result["ok"]] == ["not_pending"]
    assert _query(runtime.database, "SELECT status, decided_by FROM applications WHERE id = %s", (application_id,)) == [(winners[0]["status"], "synthetic-officer")]
    decisions = _query(runtime.database, "SELECT action, actor, note FROM audit_log WHERE application_id = %s AND action IN %s", (application_id, ("APPROVED", "REJECTED")))
    assert len(decisions) == 1
    assert decisions[0][0] == winners[0]["status"] and decisions[0][1] == "officer:synthetic-officer"
    assert decisions[0][2] == ("Synthetic proof verified" if winners[0]["status"] == "APPROVED" else "Synthetic proof rejected")


def test_web_and_mcp_share_duplicate_submission_serialization(runtime):
    mobile = "9801000003"
    runtime.identity["mobile"] = mobile
    document_id, path = _proof(runtime, mobile)

    def web_submit():
        # In-process Flask request, with separate browser session and CSRF token;
        # no browser, external service or bearer bypass is involved.
        with runtime.web_app.test_client() as client:
            with client.session_transaction() as session:
                session.update(verified_mobile=mobile, form_data=_data("12" + mobile), doc_path=path, csrf_token="synthetic-csrf")
            response = client.post("/declaration", data={"csrf_token": "synthetic-csrf", "declaration": "yes"})
            if response.status_code == 302:
                assert response.location == "/", "Web loser must be the duplicate redirect."
                with client.session_transaction() as session:
                    flashes = list(session.get("_flashes", []))
                assert any("already exists for this mobile number" in message for _, message in flashes), "Auth or validation redirects do not count as duplicate rejection."
            else:
                assert response.status_code == 200
                body = response.get_data(as_text=True)
                rows = _query(runtime.database, "SELECT id, application_no FROM applications WHERE mobile = %s", (mobile,))
                assert len(rows) == 1
                application_id, application_no = rows[0]
                assert "Application Submitted" in body and application_no in body
                assert "/ack/%d.pdf" % application_id in body, "Web winner must render the created application's acknowledgment."
            return response.status_code

    def mcp_submit():
        return runtime.citizen.citizen_submit_application(_data("12" + mobile), document_id, declaration_confirmed=True)

    web_status, mcp_result = _race(web_submit, mcp_submit)
    assert (web_status == 200) != mcp_result["ok"], "Exactly one channel must accept the submission."
    if not mcp_result["ok"]:
        assert mcp_result["error"]["code"] == "active_application_exists"
    _submission_counts(runtime, mobile)


def test_one_beneficiary_from_two_mobiles_creates_one_application(runtime):
    # Different mobiles take different per-mobile locks, so only the per-account
    # beneficiary lock stops both channels admitting the same person.
    web_mobile, mcp_mobile = "9801000006", "9801000007"
    bank_account = "129801000006"
    _, path = _proof(runtime, web_mobile)
    runtime.identity["mobile"] = mcp_mobile
    document_id, _ = _proof(runtime, mcp_mobile)

    def web_submit():
        with runtime.web_app.test_client() as client:
            with client.session_transaction() as session:
                session.update(verified_mobile=web_mobile, form_data=_data(bank_account), doc_path=path, csrf_token="synthetic-csrf")
            response = client.post("/declaration", data={"csrf_token": "synthetic-csrf", "declaration": "yes"})
            if response.status_code == 302:
                assert response.location == "/", "Web loser must be the duplicate redirect."
                with client.session_transaction() as session:
                    flashes = list(session.get("_flashes", []))
                assert any("this bank account and date of birth" in message for _, message in flashes), "Only the beneficiary refusal counts."
            else:
                assert response.status_code == 200
            return response.status_code

    def mcp_submit():
        return runtime.citizen.citizen_submit_application(_data(bank_account), document_id, declaration_confirmed=True)

    web_status, mcp_result = _race(web_submit, mcp_submit)
    assert (web_status == 200) != mcp_result["ok"], "Exactly one mobile must be admitted for the beneficiary."
    if not mcp_result["ok"]:
        assert mcp_result["error"]["code"] == "duplicate_beneficiary"
    rows = _query(runtime.database, "SELECT id, mobile FROM applications WHERE bank_account = %s", (bank_account,))
    assert len(rows) == 1
    application_id, winner = rows[0]
    assert winner == (web_mobile if web_status == 200 else mcp_mobile)
    assert _query(runtime.database, "SELECT action, actor FROM audit_log WHERE application_id = %s", (application_id,)) == [("SUBMIT", "applicant:" + winner)]


def test_concurrent_otp_consumption_accepts_only_once(runtime):
    mobile = "9801000004"
    code, challenge_id = runtime.auth.issue_otp(mobile, with_id=True)
    results = _race(
        lambda: runtime.auth.consume_otp(mobile, code, challenge_id),
        lambda: runtime.auth.consume_otp(mobile, code, challenge_id),
    )
    assert sorted(results) == [False, True]
    rows = _query(runtime.database, "SELECT attempts, consumed_at FROM otps WHERE id = %s", (challenge_id,))
    assert len(rows) == 1 and rows[0][0] == 1 and rows[0][1] is not None
    assert runtime.auth.consume_otp(mobile, code, challenge_id) is False


def test_concurrent_refresh_replay_revokes_winning_descendant(runtime, monkeypatch):
    from cryptography.hazmat.primitives.asymmetric import rsa

    client_id = "ssc_synthetic_postgres_client"
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(runtime.oauth, "_KEY_CACHE", {"kid": "synthetic-postgres-key", "priv": key})
    _query(runtime.database,
           "INSERT INTO oauth_clients (client_id, client_name, redirect_uris, kind, created_at, fetched_at) "
           "VALUES (%s, %s, '[]'::jsonb, 'dcr', %s, %s)",
           (client_id, "Synthetic PostgreSQL client", datetime.now(), datetime.now()))
    with runtime.web_app.test_request_context():
        initial = runtime.oauth._issue("citizen:9801000005", "citizen", "citizen", "http://localhost:8000/mcp/citizen", client_id).get_json()
    original_refresh = initial["refresh_token"]

    def refresh(value):
        with runtime.web_app.test_client() as client:
            response = client.post("/oauth/token", data={"grant_type": "refresh_token", "client_id": client_id, "refresh_token": value})
            payload = response.get_json()
            # Return only refresh token/error fields needed for assertions; never
            # publish or persist synthetic token transcripts or credentials.
            return response.status_code, payload.get("refresh_token"), payload.get("error")

    results = _race(lambda: refresh(original_refresh), lambda: refresh(original_refresh))
    successes = [result for result in results if result[0] == 200]
    assert len(successes) == 1
    assert [(status, error) for status, _, error in results if status != 200] == [(400, "invalid_grant")]
    rows = _query(runtime.database, "SELECT grant_id, revoked_at FROM oauth_refresh_tokens WHERE client_id = %s", (client_id,))
    assert len(rows) == 2 and len({row[0] for row in rows}) == 1
    assert all(row[1] is not None for row in rows), "Replay must revoke the whole grant family."
    winning_refresh = successes[0][1]
    assert winning_refresh and winning_refresh != original_refresh
    assert refresh(winning_refresh)[0::2] == (400, "invalid_grant")


def test_concurrent_first_signing_key_creation_agrees_on_one_key(runtime, monkeypatch):
    if _query(runtime.database, "SELECT count(*) FROM oauth_keys")[0][0]:
        pytest.fail("Signing-key gate needs an empty oauth_keys table; use a fresh scratch database.", pytrace=False)
    monkeypatch.setattr(runtime.oauth, "_KEY_CACHE", {})
    kids = _race(*[lambda: runtime.oauth.signing_key()[0]] * 4)
    rows = _query(runtime.database, "SELECT kid FROM oauth_keys")
    assert len(rows) == 1 and set(kids) == {rows[0][0]}
