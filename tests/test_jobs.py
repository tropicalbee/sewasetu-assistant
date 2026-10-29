"""Deterministic statutory scheduler checks; no real database or SMS calls."""
import os
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from sevasetu.jobs import deemed_approval as job
from sevasetu.database.connection import transaction


@pytest.mark.parametrize("current,expected", [
    (datetime(2026, 10, 13, 1), datetime(2026, 10, 13, 2)),
    (datetime(2026, 10, 13, 2), datetime(2026, 10, 14, 2)),
    (datetime(2026, 12, 31, 23), datetime(2027, 1, 1, 2)),
])
def test_next_run_uses_statutory_local_time(current, expected):
    assert job.next_run(current) == expected


def seed_applications(clock):
    with transaction() as (_, cursor):
        for number, status, age in (("SYNTHETIC-OLD", "PENDING", 16),
                                    ("SYNTHETIC-EXACT", "PENDING", 15),
                                    ("SYNTHETIC-NEW", "PENDING", 14),
                                    ("SYNTHETIC-DECIDED", "APPROVED", 100)):
            cursor.execute("INSERT INTO applications (application_no,mobile,status,submitted_at) "
                           "VALUES (%s,%s,%s,%s)", (number, "6000000301", status, clock - timedelta(days=age)))


def test_deemed_approval_changes_only_overdue_pending_rows_once(portal_db):
    clock = datetime(2026, 10, 13, 2)
    seed_applications(clock)
    notifications = []
    assert job.run_once(clock=lambda: clock, notify=lambda *args: notifications.append(args)) == 1
    assert job.run_once(clock=lambda: clock, notify=lambda *args: notifications.append(args)) == 0
    rows = portal_db.query("SELECT application_no,status FROM applications ORDER BY id")
    assert [row["status"] for row in rows] == ["DEEMED_APPROVED", "PENDING", "PENDING", "APPROVED"]
    assert portal_db.query("SELECT action,actor FROM audit_log") == [
        {"action": "DEEMED_APPROVED", "actor": "system:rtps-cron"}]
    assert len(notifications) == 1 and "SYNTHETIC-OLD" in notifications[0][1]


def test_deemed_approval_rolls_back_if_audit_fails(portal_db, monkeypatch):
    clock = datetime(2026, 10, 13, 2)
    seed_applications(clock)
    def failure(*args, **kwargs):
        raise RuntimeError("Synthetic audit failure")
    monkeypatch.setattr(job, "write_audit", failure)
    with pytest.raises(RuntimeError):
        job.run_once(clock=lambda: clock, notify=lambda *args: None)
    assert portal_db.query("SELECT status FROM applications WHERE application_no=%s", ("SYNTHETIC-OLD",)) == [{"status": "PENDING"}]
    assert portal_db.query("SELECT count(*) AS n FROM audit_log") == [{"n": 0}]


def test_invalid_configuration_prevents_scheduler_mutation(portal_db, monkeypatch):
    clock = datetime(2026, 10, 13, 2)
    seed_applications(clock)
    monkeypatch.setenv("SMS_GATEWAY_URL", "file:///invalid-gateway")
    with pytest.raises(ValueError):
        job.run_once(clock=lambda: clock, notify=lambda *args: None)
    assert portal_db.query("SELECT status FROM applications WHERE application_no=%s", ("SYNTHETIC-OLD",)) == [{"status": "PENDING"}]
    assert portal_db.query("SELECT count(*) AS n FROM audit_log") == [{"n": 0}]


def test_repository_and_scheduler_preserve_ist_sla_boundary(portal_db, monkeypatch):
    from sevasetu import portal
    from sevasetu.database import applications
    submitted_ist = datetime(2026, 9, 28, 5)
    monkeypatch.setattr(applications, "now_ist", lambda: submitted_ist)
    monkeypatch.setattr(portal, "now_ist", lambda: submitted_ist)
    errors, cleaned = portal.validate_application({
        "applicant_name": "Synthetic Timezone Citizen", "dob": "01/01/1960",
        "village": "Synthetic village", "block": "Sonari", "bank_account": "123456789012"
    }, "synthetic-proof.pdf")
    assert not errors
    with transaction() as (_, cursor):
        application_id, _ = portal.create_application(cursor, "6000000302", cleaned)
    assert portal_db.query("SELECT submitted_at FROM applications WHERE id=%s", (application_id,)) == [
        {"submitted_at": submitted_ist}]
    assert portal_db.query("SELECT at FROM audit_log WHERE application_id=%s", (application_id,)) == [
        {"at": submitted_ist}]
    # A UTC server would otherwise store 23:30 the preceding day and approve early.
    assert job.run_once(clock=lambda: datetime(2026, 10, 13, 2), notify=lambda *args: None) == 0
    assert job.run_once(clock=lambda: datetime(2026, 10, 13, 5, 0, 1), notify=lambda *args: None) == 1


# Daily housekeeping (D11, trd.md section 5). These tables use the process clock.
NOW = datetime(2026, 11, 2, 2, 0)


def run_housekeeping(**kwargs):
    from sevasetu.jobs import housekeeping
    return housekeeping.run_once(clock=lambda: NOW, **kwargs)


def insert_secrets():
    with transaction() as (_, cursor):
        for mobile, age in (("6000000401", 25), ("6000000402", 23)):
            cursor.execute("INSERT INTO otps (mobile, code, created_at) VALUES (%s,%s,%s)",
                           (mobile, "123456", NOW - timedelta(hours=age)))
        for request_id, age in (("old-request", 25), ("new-request", 23)):
            cursor.execute("INSERT INTO oauth_requests (id, params, role, created_at) VALUES (%s,%s,%s,%s)",
                           (request_id, "{}", "citizen", NOW - timedelta(hours=age)))
        for code_hash, age in (("old-code", 25), ("new-code", 23)):
            cursor.execute("INSERT INTO oauth_codes (code_hash, client_id, created_at) VALUES (%s,%s,%s)",
                           (code_hash, "synthetic-client", NOW - timedelta(hours=age)))
        for token_hash, expires, revoked in (("expired-31-days", NOW - timedelta(days=31), None),
                                             ("revoked-31-days", NOW + timedelta(hours=1), NOW - timedelta(days=31)),
                                             ("expired-29-days", NOW - timedelta(days=29), None),
                                             ("revoked-29-days", NOW - timedelta(days=29), NOW - timedelta(days=29)),
                                             ("live", NOW + timedelta(hours=1), None)):
            cursor.execute("INSERT INTO oauth_refresh_tokens (token_hash, client_id, subject, role, created_at, "
                           "expires_at, revoked_at, grant_id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                           (token_hash, "synthetic-client", "citizen:6000000401", "citizen",
                            NOW - timedelta(days=40), expires, revoked, "grant-" + token_hash))
        for key, age in (("otp-client:old", 8), ("otp-client:recent", 6)):
            cursor.execute("INSERT INTO request_counters (counter_key, window_start, hits) VALUES (%s,%s,%s)",
                           (key, NOW - timedelta(days=age), 3))
        cursor.execute("INSERT INTO login_throttle (throttle_key, failures) VALUES (%s,%s)", ("synthetic-key", 2))
        cursor.execute("INSERT INTO oauth_keys (kid, private_pem, created_at) VALUES (%s,%s,%s)",
                       ("synthetic-kid", "synthetic", NOW - timedelta(days=400)))
        cursor.execute("INSERT INTO oauth_program_tokens (jti, label, created_at, expires_at, revoked_at) "
                       "VALUES (%s,%s,%s,%s,%s)", ("synthetic-jti", "Synthetic", NOW - timedelta(days=400),
                                                   NOW - timedelta(days=300), NOW - timedelta(days=300)))


def test_housekeeping_removes_secrets_and_counters_past_retention(portal_db):
    insert_secrets()
    counts = run_housekeeping()
    assert portal_db.query("SELECT mobile FROM otps") == [{"mobile": "6000000402"}]
    assert portal_db.query("SELECT id FROM oauth_requests") == [{"id": "new-request"}]
    assert portal_db.query("SELECT code_hash FROM oauth_codes") == [{"code_hash": "new-code"}]
    assert portal_db.query("SELECT token_hash FROM oauth_refresh_tokens ORDER BY token_hash") == [
        {"token_hash": "expired-29-days"}, {"token_hash": "live"}, {"token_hash": "revoked-29-days"}]
    assert portal_db.query("SELECT counter_key FROM request_counters") == [{"counter_key": "otp-client:recent"}]
    assert counts["otps"] == 1 and counts["oauth_requests"] == 1 and counts["oauth_codes"] == 1
    assert counts["refresh_tokens"] == 2 and counts["request_counters"] == 1


def test_housekeeping_keeps_throttle_keys_clients_and_program_tokens(portal_db):
    insert_secrets()
    run_housekeeping()
    assert portal_db.query("SELECT count(*) AS n FROM login_throttle") == [{"n": 1}]
    assert portal_db.query("SELECT count(*) AS n FROM oauth_keys") == [{"n": 1}]
    assert portal_db.query("SELECT count(*) AS n FROM oauth_program_tokens") == [{"n": 1}]


def test_housekeeping_is_idempotent(portal_db):
    insert_secrets()
    run_housekeeping()
    assert set(run_housekeeping().values()) == {0}


def test_housekeeping_never_touches_applications_or_audit_log(portal_db):
    with transaction() as (_, cursor):
        for number, status, age in (("SYNTHETIC-H1", "WITHDRAWN", 900), ("SYNTHETIC-H2", "REJECTED", 400)):
            cursor.execute("INSERT INTO applications (application_no, mobile, status, submitted_at, doc_path) "
                           "VALUES (%s,%s,%s,%s,%s)", (number, "6000000403", status, NOW - timedelta(days=age), ""))
            cursor.execute("INSERT INTO audit_log (application_id, action, actor, at) VALUES (%s,%s,%s,%s)",
                           (1, "SUBMIT", "applicant:6000000403", NOW - timedelta(days=age)))
    before = (portal_db.query("SELECT * FROM applications ORDER BY id"),
              portal_db.query("SELECT * FROM audit_log ORDER BY id"))
    run_housekeeping()
    assert (portal_db.query("SELECT * FROM applications ORDER BY id"),
            portal_db.query("SELECT * FROM audit_log ORDER BY id")) == before


def upload_dir():
    from sevasetu import portal
    return Path(portal.UPLOAD_DIR)


def stored_proof(directory, name="0123456789abcdef0123456789abcdef.pdf"):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_bytes(b"%PDF-synthetic")
    return path


def insert_document(document_id, doc_path, expired_hours_ago):
    expires = NOW - timedelta(hours=expired_hours_ago)
    with transaction() as (_, cursor):
        cursor.execute("INSERT INTO mcp_documents (document_id, mobile, ticket_hash, ticket_expires_at, expires_at, "
                       "doc_path, created_at) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                       (document_id, "6000000404", "hash-" + document_id, expires - timedelta(hours=2), expires,
                        None if doc_path is None else str(doc_path), expires - timedelta(hours=2)))


def test_housekeeping_removes_unsubmitted_proof_24_hours_after_document_expiry(portal_db):
    old = stored_proof(upload_dir(), "a" * 32 + ".pdf")
    recent = stored_proof(upload_dir(), "b" * 32 + ".png")
    insert_document("doc-old", old, 25)
    insert_document("doc-recent", recent, 23)
    insert_document("doc-never-uploaded", None, 25)
    counts = run_housekeeping()
    assert portal_db.query("SELECT document_id FROM mcp_documents") == [{"document_id": "doc-recent"}]
    assert not old.exists() and recent.exists()
    assert counts["documents"] == 2 and counts["proof_files"] == 1


def test_housekeeping_keeps_proof_referenced_by_an_application(portal_db):
    proof = stored_proof(upload_dir())
    insert_document("doc-submitted", proof, 48)
    with transaction() as (_, cursor):
        cursor.execute("INSERT INTO applications (application_no, mobile, status, doc_path) VALUES (%s,%s,%s,%s)",
                       ("SYNTHETIC-H3", "6000000404", "PENDING", str(proof)))
    counts = run_housekeeping()
    assert portal_db.query("SELECT count(*) AS n FROM mcp_documents") == [{"n": 0}]
    assert proof.exists() and counts["proof_files"] == 0


def test_housekeeping_keeps_proof_an_application_names_by_another_spelling(portal_db):
    proof = stored_proof(upload_dir())
    insert_document("doc-submitted", proof, 48)
    with transaction() as (_, cursor):
        cursor.execute("INSERT INTO applications (application_no, mobile, status, doc_path) VALUES (%s,%s,%s,%s)",
                       ("SYNTHETIC-H4", "6000000404", "APPROVED", "uploads/../uploads/" + proof.name))
    run_housekeeping()
    assert proof.exists()


def test_housekeeping_keeps_proof_still_named_by_a_live_document(portal_db):
    proof = stored_proof(upload_dir())
    insert_document("doc-expired", proof, 48)
    insert_document("doc-live", proof, -1)
    run_housekeeping()
    assert proof.exists()
    assert portal_db.query("SELECT document_id FROM mcp_documents") == [{"document_id": "doc-live"}]


def test_housekeeping_never_touches_files_outside_upload_dir(portal_db, tmp_path):
    outside = stored_proof(tmp_path / "elsewhere")
    upload_dir().mkdir(parents=True, exist_ok=True)
    insert_document("doc-outside", outside, 48)
    insert_document("doc-traversal", upload_dir() / ".." / "elsewhere" / outside.name, 48)
    counts = run_housekeeping()
    assert outside.exists() and counts["proof_files"] == 0
    assert portal_db.query("SELECT count(*) AS n FROM mcp_documents") == [{"n": 0}]


def test_housekeeping_never_touches_nested_or_unexpected_files(portal_db):
    nested = stored_proof(upload_dir() / "nested")
    unexpected = stored_proof(upload_dir(), "notes.txt")
    insert_document("doc-nested", nested, 48)
    insert_document("doc-unexpected", unexpected, 48)
    run_housekeeping()
    assert nested.exists() and unexpected.exists()


def test_housekeeping_does_not_follow_symlinks_out_of_upload_dir(portal_db, tmp_path):
    target = stored_proof(tmp_path / "elsewhere")
    upload_dir().mkdir(parents=True, exist_ok=True)
    link = upload_dir() / ("c" * 32 + ".pdf")
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("This account cannot create symbolic links")
    insert_document("doc-link", link, 48)
    run_housekeeping()
    assert target.exists() and link.is_symlink()


def test_housekeeping_keeps_document_rows_when_upload_dir_is_missing(portal_db):
    assert not upload_dir().exists()
    insert_document("doc-unreachable", upload_dir() / ("d" * 32 + ".pdf"), 48)
    counts = run_housekeeping()
    # Deleting the rows now would orphan files a correctly mounted run could still remove.
    assert portal_db.query("SELECT count(*) AS n FROM mcp_documents") == [{"n": 1}]
    assert counts["documents"] == 0


def test_failed_proof_removal_keeps_its_row_for_the_next_run(portal_db, monkeypatch):
    from sevasetu.jobs import housekeeping
    stuck = stored_proof(upload_dir(), "e" * 32 + ".pdf")
    other = stored_proof(upload_dir(), "f" * 32 + ".pdf")
    insert_document("doc-stuck", stuck, 48)
    insert_document("doc-other", other, 48)
    real_remove = os.remove

    def remove(path):
        if os.path.basename(path) == stuck.name:
            raise PermissionError(path)
        real_remove(path)

    monkeypatch.setattr(housekeeping.os, "remove", remove)
    counts = run_housekeeping()
    # Without its row the file would never be swept again.
    assert portal_db.query("SELECT document_id FROM mcp_documents") == [{"document_id": "doc-stuck"}]
    assert stuck.exists() and not other.exists()
    assert counts["documents"] == 1 and counts["proof_files"] == 1
    monkeypatch.setattr(housekeeping.os, "remove", real_remove)
    counts = run_housekeeping()
    assert portal_db.query("SELECT count(*) AS n FROM mcp_documents") == [{"n": 0}]
    assert not stuck.exists() and counts["proof_files"] == 1


def test_proof_already_gone_still_lets_its_row_go(portal_db):
    insert_document("doc-gone", upload_dir() / ("9" * 32 + ".pdf"), 48)
    upload_dir().mkdir(parents=True, exist_ok=True)
    counts = run_housekeeping()
    assert portal_db.query("SELECT count(*) AS n FROM mcp_documents") == [{"n": 0}]
    assert counts["documents"] == 1 and counts["proof_files"] == 0


def test_two_expired_documents_naming_one_proof_both_go(portal_db):
    proof = stored_proof(upload_dir())
    insert_document("doc-first", proof, 48)
    insert_document("doc-second", proof, 30)
    counts = run_housekeeping()
    assert not proof.exists() and counts["proof_files"] == 1
    assert portal_db.query("SELECT count(*) AS n FROM mcp_documents") == [{"n": 0}]


def test_housekeeping_logs_counts_without_paths(portal_db, caplog):
    proof = stored_proof(upload_dir())
    insert_document("doc-old", proof, 48)
    with caplog.at_level("INFO"):
        run_housekeeping()
    assert "housekeeping_completed" in caplog.text
    assert proof.name not in caplog.text and "6000000404" not in caplog.text


def test_scheduler_runs_housekeeping_after_deemed_approval(monkeypatch):
    from sevasetu.jobs import housekeeping
    calls = []
    monkeypatch.setattr(job, "run_once", lambda: calls.append("deemed_approval"))
    monkeypatch.setattr(housekeeping, "run_once", lambda: calls.append("housekeeping"))
    monkeypatch.setattr("sys.argv", ["deemed_approval"])
    assert job.main() == 0
    assert calls == ["deemed_approval", "housekeeping"]


def test_housekeeping_failure_is_reported_after_deemed_approval(monkeypatch, caplog):
    from sevasetu.jobs import housekeeping
    calls = []
    def broken():
        raise RuntimeError("password=synthetic-secret")
    monkeypatch.setattr(job, "run_once", lambda: calls.append("deemed_approval"))
    monkeypatch.setattr(housekeeping, "run_once", broken)
    monkeypatch.setattr("sys.argv", ["deemed_approval"])
    assert job.main() == 1
    assert calls == ["deemed_approval"]
    assert "housekeeping_failed" in caplog.text and "synthetic-secret" not in caplog.text


def test_failed_deemed_approval_skips_housekeeping(monkeypatch):
    from sevasetu.jobs import housekeeping
    calls = []
    def broken():
        raise RuntimeError("synthetic")
    monkeypatch.setattr(job, "run_once", broken)
    monkeypatch.setattr(housekeeping, "run_once", lambda: calls.append("housekeeping"))
    monkeypatch.setattr("sys.argv", ["deemed_approval"])
    assert job.main() == 1 and calls == []


def test_compose_scheduler_shares_the_upload_volume():
    compose = (Path(__file__).resolve().parents[1] / "infrastructure/compose.yaml").read_text(encoding="utf-8")
    scheduler = compose.split("\n  scheduler:\n", 1)[1].split("\n  smsgw:\n", 1)[0]
    assert "UPLOAD_DIR: /var/sewasetu/uploads" in scheduler
    assert "- uploads:/var/sewasetu/uploads" in scheduler
