"""One person, one live application; unique numbers; form-choice validation."""
import re
from datetime import datetime
from types import SimpleNamespace

import pytest

from sevasetu import portal
from sevasetu.database import applications
from sevasetu.domain import pension
from sevasetu.mcp import citizen
from sevasetu.web.application import app as web_app
from tests.test_shared import form_post

FIRST, SECOND = "9800000011", "9800000012"


@pytest.fixture
def signed_in(monkeypatch):
    principal = SimpleNamespace(subject="citizen:" + FIRST, role="citizen", identity=FIRST)

    def switch(mobile):
        principal.subject, principal.identity = "citizen:" + mobile, mobile

    monkeypatch.setattr(citizen, "current_principal", lambda role: principal)
    monkeypatch.setattr(portal, "now_ist", lambda: datetime(2026, 10, 13, 12))
    return switch


@pytest.fixture
def data():
    return {"applicant_name": "Synthetic Applicant", "dob": "01/01/1950", "gender": "Female",
            "marital_status": "Widowed", "husband_name": "", "village": "Synthetic village",
            "block": "Sonari", "bank_account": "123456789012", "ifsc": "SBIN0003077"}


def _rows(portal_db):
    return portal_db.query("SELECT mobile, status FROM applications ORDER BY id")


def test_same_beneficiary_cannot_apply_from_second_mobile(portal_db, proof_for, signed_in, data):
    assert citizen.citizen_submit_application(data, proof_for(FIRST), True)["ok"]
    signed_in(SECOND)
    document = proof_for(SECOND)
    preview = citizen.citizen_preview_application(data, document)
    assert preview["can_submit"] is False and portal.BENEFICIARY_EXISTS in preview["errors"]
    result = citizen.citizen_submit_application(data, document, True)
    assert result["error"]["code"] == "duplicate_beneficiary"
    assert _rows(portal_db) == [{"mobile": FIRST, "status": "PENDING"}]


def test_beneficiary_may_reapply_after_withdrawal(portal_db, proof_for, signed_in, data):
    first = citizen.citizen_submit_application(data, proof_for(FIRST), True)
    assert citizen.citizen_withdraw_application(first["application_id"], True)["ok"]
    signed_in(SECOND)
    assert citizen.citizen_submit_application(data, proof_for(SECOND), True)["ok"]


def test_different_person_on_shared_account_details_is_not_blocked(portal_db, proof_for, signed_in, data):
    assert citizen.citizen_submit_application(data, proof_for(FIRST), True)["ok"]
    signed_in(SECOND)
    spouse = {**data, "applicant_name": "Synthetic Spouse", "dob": "02/02/1952"}
    assert citizen.citizen_submit_application(spouse, proof_for(SECOND), True)["ok"]


def test_web_channel_applies_the_same_beneficiary_rule(portal_db, proof_for, signed_in, data):
    assert citizen.citizen_submit_application(data, proof_for(FIRST), True)["ok"]
    client = web_app.test_client()
    with client.session_transaction() as state:
        state.update(verified_mobile=SECOND, form_data=data, doc_path="synthetic-proof.pdf")
    response = form_post(client, "/declaration", {"declaration": "yes"})
    # Validation failures go back to /form/1; the beneficiary refusal returns home.
    assert response.status_code == 302 and response.location.endswith("/")
    with client.session_transaction() as state:
        assert any("bank account and date of birth" in message for _, message in state["_flashes"])
    assert _rows(portal_db) == [{"mobile": FIRST, "status": "PENDING"}]


@pytest.mark.parametrize("given,expected", [("female", "Female"), (" MALE ", "Male"), ("", ""),
                                            ("other", "Other")])
def test_gender_is_normalized_to_form_choices(given, expected):
    errors, cleaned = pension.validate_application(
        {"gender": given}, "", clock=lambda: datetime(2026, 10, 13))
    assert cleaned["gender"] == expected
    assert not any(error.startswith("gender") for error in errors)


@pytest.mark.parametrize("field,value", [("gender", "Unknown"), ("marital_status", "Divorced-ish")])
def test_values_outside_form_choices_are_rejected(field, value):
    errors, _ = pension.validate_application({field: value}, "", clock=lambda: datetime(2026, 10, 13))
    label = "gender" if field == "gender" else "marital status"
    assert any(error.startswith(label + " must be one of") for error in errors)


def test_marital_status_is_normalized(data):
    errors, cleaned = pension.validate_application(
        {**data, "marital_status": "widowed"}, "proof", clock=lambda: datetime(2026, 10, 13))
    assert errors == [] and cleaned["marital_status"] == "Widowed"


def test_application_number_skips_numbers_in_use(portal_db, monkeypatch):
    year = applications.now_ist().strftime("%y")
    connection = portal_db()
    cursor = connection.cursor()
    cursor.execute("INSERT INTO applications (application_no) VALUES (%s)", ("SSP" + year + "111111",))
    draws = iter([111111, 222222])
    monkeypatch.setattr(applications.random, "randint", lambda a, b: next(draws))
    assert applications.new_application_no(cursor) == "SSP" + year + "222222"
    connection.rollback()
    connection.close()


def test_application_number_allocation_fails_closed(portal_db, monkeypatch):
    year = applications.now_ist().strftime("%y")
    connection = portal_db()
    cursor = connection.cursor()
    cursor.execute("INSERT INTO applications (application_no) VALUES (%s)", ("SSP" + year + "111111",))
    monkeypatch.setattr(applications.random, "randint", lambda a, b: 111111)
    with pytest.raises(RuntimeError):
        applications.new_application_no(cursor)
    connection.rollback()
    connection.close()


def test_application_number_unique_index_in_schema_and_migration():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "database"
    statement = "CREATE UNIQUE INDEX IF NOT EXISTS uq_app_application_no ON applications(application_no);"
    migration = (root / "migrations" / "006_application_no_unique.sql").read_text(encoding="utf-8")
    assert statement in (root / "schema.sql").read_text(encoding="utf-8")
    assert statement in migration
    # Additive only: the migration must not change or remove data.
    assert not re.search(r"\b(UPDATE|DELETE|INSERT|DROP|ALTER|TRUNCATE)\b", migration, re.I)


def test_database_rejects_duplicate_application_number(portal_db):
    import sqlite3
    from pathlib import Path
    migration = Path(__file__).resolve().parents[1] / "database" / "migrations" / "006_application_no_unique.sql"
    with sqlite3.connect(portal_db.path) as raw:
        # Idempotent: re-applying over schema.sql (which already has the index) is harmless.
        raw.executescript(migration.read_text(encoding="utf-8") * 2)
    connection = portal_db()
    cursor = connection.cursor()
    cursor.execute("INSERT INTO applications (application_no) VALUES (%s)", ("SSP26999999",))
    with pytest.raises(sqlite3.IntegrityError):
        cursor.execute("INSERT INTO applications (application_no) VALUES (%s)", ("SSP26999999",))
    connection.rollback()
    connection.close()
