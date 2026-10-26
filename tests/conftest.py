"""Synthetic SQLite fixtures; PostgreSQL syntax adapter is test-only."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
from datetime import date, datetime, timedelta

import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("SECRET_KEY", "synthetic-test-session-key-with-32-characters")
os.environ.setdefault("PUBLIC_BASE_URL", "http://localhost:8000")


def pytest_configure(config):
    # Each parallel test process gets its own workspace-local scratch directory.
    # Never redirect a reviewer into the user's files or another worker's fixtures.
    if config.option.basetemp is None:
        (ROOT / "local-data").mkdir(exist_ok=True)
        config.option.basetemp = str(ROOT / "local-data" / ("pytest-" + str(os.getpid()) + "-" + __import__("uuid").uuid4().hex[:8]))

def pytest_addoption(parser):
    parser.addoption("--publish-evaluation-report", action="store_true", default=False,
                     help="Publish the scripted persona report (used only by `python -m evaluations`).")


@pytest.fixture(autouse=True, scope="session")
def committed_report_untouched(pytestconfig):
    """Only `python -m evaluations` publishes the report; tests write under tmp_path."""
    if pytestconfig.getoption("publish_evaluation_report"):
        yield
        return
    report = ROOT / "evaluations" / "reports" / "latest.json"

    def snapshot():
        return report.read_bytes() if report.exists() else None

    before = snapshot()
    yield
    assert snapshot() == before, "A test rewrote evaluations/reports/latest.json; write under tmp_path instead."


sqlite3.register_adapter(datetime, lambda d: d.isoformat(" "))
sqlite3.register_adapter(date, lambda d: d.isoformat())
sqlite3.register_converter("TIMESTAMP", lambda b: datetime.fromisoformat(b.decode()))
sqlite3.register_converter("DATE", lambda b: date.fromisoformat(b.decode()))
sqlite3.register_converter("JSONB", lambda b: json.loads(b))


class Cursor:
    def __init__(self, connection):
        self.connection = connection
        self.raw = connection.raw.cursor()

    def execute(self, sql, params=()):
        if "pg_advisory_xact_lock" in sql:
            # SQLite has database locks, not PostgreSQL's per-mobile advisory locks.
            if not self.connection.raw.in_transaction:
                self.connection.raw.execute("BEGIN IMMEDIATE")
            self.raw.execute("SELECT 1")
            return self
        sql = re.sub(r"\s+FOR UPDATE\b", "", sql, flags=re.I)
        chunks = sql.split("%s")
        values, translated = [], chunks[0]
        for value, tail in zip(params, chunks[1:]):
            if isinstance(value, (tuple, list)):
                translated += "(" + ",".join("?" for _ in value) + ")"
                values.extend(value)
            else:
                translated += "?"
                values.append(value)
            translated += tail
        if len(chunks) == 1:
            translated, values = sql, list(params)
        self.raw.execute(translated, values)
        return self

    def fetchone(self):
        return self.raw.fetchone()

    def fetchall(self):
        return self.raw.fetchall()

    @property
    def rowcount(self):
        return self.raw.rowcount

    def close(self):
        self.raw.close()


class Connection:
    def __init__(self, path):
        self.raw = sqlite3.connect(path, timeout=15, detect_types=sqlite3.PARSE_DECLTYPES, check_same_thread=False)

    def cursor(self):
        return Cursor(self)

    def commit(self):
        self.raw.commit()

    def rollback(self):
        self.raw.rollback()

    def close(self):
        self.raw.close()


class SyntheticDB:
    def __init__(self, path):
        self.path = path

    def __call__(self):
        return Connection(self.path)

    def query(self, sql, params=()):
        conn = self()
        try:
            cursor = conn.cursor().execute(sql, params)
            rows = cursor.fetchall()
            names = [d[0] for d in cursor.raw.description]
            return [dict(zip(names, row)) for row in rows]
        finally:
            conn.close()


@pytest.fixture
def portal_db(tmp_path, monkeypatch):
    from sevasetu import portal
    from sevasetu.web.application import app as web_app
    from sevasetu.auth import oauth
    database = SyntheticDB(tmp_path / "synthetic.sqlite")
    schema = (ROOT / "database/schema.sql").read_text(encoding="utf-8")
    schema = re.sub(r"SERIAL PRIMARY KEY", "INTEGER PRIMARY KEY AUTOINCREMENT", schema)
    with sqlite3.connect(database.path) as conn:
        conn.executescript(schema)
    monkeypatch.setattr(portal, "get_db", database)
    from sevasetu.database import connection
    monkeypatch.setattr(connection, "connect", database)
    monkeypatch.setattr(portal, "UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setattr(portal, "send_sms", lambda *a, **k: None)
    monkeypatch.setattr(portal, "ADMIN_USERNAME", "test-officer")
    monkeypatch.setattr(portal, "ADMIN_PASSWORD", "synthetic-officer-password")
    monkeypatch.setenv("MCP_ENABLED_BLOCKS", "Sonari,Rajapara")
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(oauth, "_KEY_CACHE", {"kid": "synthetic-key", "priv": key})
    web_app.config.update(TESTING=True)
    yield database


@pytest.fixture
def token_for(portal_db):
    from sevasetu.auth import oauth
    from sevasetu.database.connection import transaction
    def mint(role, identity, audience=None, **kwargs):
        # Like a real sign-in, every access token belongs to a live grant family.
        audience = audience or oauth.ISSUER + "/mcp/" + role
        grant_id = kwargs.pop("grant_id", None) or os.urandom(8).hex()
        with transaction() as (_, cur):
            cur.execute("INSERT INTO oauth_refresh_tokens (token_hash, client_id, client_name, subject, role, "
                        "scope, resource, created_at, expires_at, grant_id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        (os.urandom(16).hex(), "synthetic-client", "Synthetic client", role + ":" + identity,
                         role, role, audience, datetime.now(), datetime.now() + timedelta(hours=2), grant_id))
        return oauth.mint_access_token(role + ":" + identity, role, role, audience, "synthetic-client",
                                       grant_id=grant_id, **kwargs)[0]
    return mint


@pytest.fixture
def proof_for(portal_db, tmp_path):
    def proof(mobile):
        from sevasetu.documents import issue_document_ticket
        from sevasetu.database.connection import transaction
        from fpdf import FPDF
        ticket = issue_document_ticket(mobile)
        path = Path(__import__('sevasetu.portal', fromlist=['portal']).UPLOAD_DIR) / (ticket["document_id"] + ".pdf")
        path.parent.mkdir(parents=True, exist_ok=True)
        pdf = FPDF()
        pdf.add_page()
        pdf.set_font("Helvetica", size=12)
        pdf.cell(text="Synthetic age-proof fixture")
        path.write_bytes(bytes(pdf.output()))
        with transaction() as (_, cur):
            cur.execute("UPDATE mcp_documents SET doc_path = %s WHERE document_id = %s",
                        (str(path), ticket["document_id"]))
        return ticket["document_id"]
    return proof
