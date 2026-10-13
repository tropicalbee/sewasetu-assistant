"""Deterministic statutory scheduler checks; no real database or SMS calls."""
from datetime import datetime, timedelta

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
