"""Officer authorization, data minimization and decision transaction tests."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from itertools import count
from threading import Barrier
from types import SimpleNamespace

import pytest

from sevasetu.mcp import officer


_sequence = count(1)


@pytest.fixture
def principal(monkeypatch, portal_db):
    monkeypatch.setattr(officer.portal, "ADMIN_USERNAME", "pilot-officer")
    identity = SimpleNamespace(
        subject="officer:pilot-officer", role="officer", identity="pilot-officer"
    )

    def current(required_role):
        if identity.role != required_role:
            raise officer.common.ToolError("forbidden", "Wrong role.")
        return identity

    monkeypatch.setattr(officer.common, "current_principal", current)
    monkeypatch.setattr(officer.common, "enabled_blocks", lambda: ("Sonari", "Rajapara"))
    return identity


@pytest.fixture
def application(principal):
    def create(
        *, block="Sonari", status="PENDING", mobile=None,
        submitted_at=None, doc_path="/private/proof.pdf",
        bank_account="123456789012", dob=date(1950, 1, 1),
    ):
        submitted_at = submitted_at or officer.portal.now_ist() - timedelta(days=1)
        sequence = next(_sequence)
        with officer.common.transaction() as (_, cur):
            cur.execute(
                "INSERT INTO applications (application_no, applicant_name, mobile, "
                "dob, gender, marital_status, husband_name, village, block, "
                "bank_account, ifsc, doc_path, status, submitted_at) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                (
                    "SSPTEST%05d" % sequence, "Synthetic applicant", mobile or "98000%05d" % sequence,
                    dob, "Female", "Married", "Synthetic husband",
                    "Synthetic village", block, bank_account, "SBIN0003077",
                    doc_path, status, submitted_at,
                ),
            )
            return cur.fetchone()[0]

    return create


def _state(application_id):
    with officer.common.transaction() as (_, cur):
        cur.execute(
            "SELECT status, decided_by FROM applications WHERE id = %s", (application_id,)
        )
        state = cur.fetchone()
        cur.execute(
            "SELECT action, actor, note FROM audit_log WHERE application_id = %s ORDER BY id",
            (application_id,),
        )
        return state, cur.fetchall()


def test_queue_restricts_blocks_status_and_has_stable_pagination(application):
    first = application()
    second = application(block="Rajapara")
    application(block="Namti")
    application(status="APPROVED")
    page_one = officer.officer_list_applications(page_size=1)
    page_two = officer.officer_list_applications(page=2, page_size=1)
    assert page_one["ok"] and page_two["ok"]
    assert page_one["total"] == page_two["total"] == 2
    assert page_one["has_more"] is True
    assert page_two["has_more"] is False
    assert page_one["applications"][0]["application_id"] == first
    assert page_two["applications"][0]["application_id"] == second
    assert all("mobile" not in item and "bank_account" not in item for item in page_one["applications"])
    assert officer.officer_list_applications(block="Rajapara")["total"] == 1
    assert officer.officer_list_applications(status="APPROVED")["total"] == 1
    assert officer.officer_list_applications(page=3, page_size=1)["applications"] == []


@pytest.mark.parametrize("role", ["citizen", "guest", "administrator"])
def test_other_roles_cannot_use_any_officer_tool(application, principal, role):
    application_id = application()
    principal.role = role
    results = [
        officer.officer_list_applications(),
        officer.officer_get_application(application_id),
        officer.officer_decide_application(application_id, "APPROVED", "Reviewed", True),
    ]
    assert all(result["ok"] is False and result["error"]["code"] == "forbidden" for result in results)
    assert _state(application_id) == (("PENDING", None), [])


def test_unconfigured_officer_identity_cannot_access_pilot(application, principal):
    application_id = application()
    principal.identity = "another-officer"
    principal.subject = "officer:another-officer"
    assert officer.officer_list_applications()["error"]["code"] == "forbidden"
    assert officer.officer_get_application(application_id)["error"]["code"] == "forbidden"
    assert officer.officer_decide_application(application_id, "APPROVED", "Reviewed", True)["error"]["code"] == "forbidden"
    assert _state(application_id) == (("PENDING", None), [])


def test_nonpilot_and_missing_application_share_generic_not_found(application):
    nonpilot_id = application(block="Namti")
    missing_id = nonpilot_id + 1000000
    assert officer.officer_get_application(nonpilot_id) == officer.officer_get_application(missing_id)
    assert officer.officer_decide_application(nonpilot_id, "REJECTED", "Reviewed", True) == officer.officer_decide_application(missing_id, "REJECTED", "Reviewed", True)
    assert officer.officer_get_application(nonpilot_id)["error"]["code"] == "not_found"
    assert officer.officer_list_applications(block="Namti")["error"]["code"] == "forbidden"
    assert _state(nonpilot_id) == (("PENDING", None), [])


def test_detail_masks_bank_contact_and_audit_identity(application):
    application_id = application(mobile="9876543210")
    with officer.common.transaction() as (_, cur):
        officer.portal.write_audit(cur, application_id, "SUBMIT", "applicant:9876543210")
    result = officer.officer_get_application(application_id)
    assert result["ok"] is True
    assert result["application"]["mobile"] == "******3210"
    assert result["application"]["bank_account"] == "********9012"
    assert result["application"]["has_age_proof"] is True
    assert result["audit"][0]["actor"] == "applicant:******3210"
    assert result["portal_url"] == officer.oauth.ISSUER + "/admin/application/%d" % application_id
    assert "doc_path" not in result["application"]
    assert "/private/proof.pdf" not in repr(result)
    assert "9876543210" not in repr(result)
    assert "123456789012" not in repr(result)
    without_proof = application(doc_path="")
    assert officer.officer_get_application(without_proof)["application"]["has_age_proof"] is False


@pytest.mark.parametrize("decision", ["APPROVED", "REJECTED"])
def test_decision_writes_one_atomic_audit_with_authenticated_actor(application, decision):
    application_id = application()
    result = officer.officer_decide_application(application_id, decision, "  Evidence reviewed.  ", True)
    assert result["ok"] is True
    assert result["status"] == decision
    assert result["decided_by"] == "pilot-officer"
    assert _state(application_id) == (
        (decision, "pilot-officer"),
        [(decision, "officer:pilot-officer", "Evidence reviewed.")],
    )
    repeat = officer.officer_decide_application(application_id, decision, "Second decision", True)
    assert repeat["error"]["code"] == "not_pending"
    assert len(_state(application_id)[1]) == 1


@pytest.mark.parametrize("reason", ["", "  \n\t", "x" * 501, None, 123])
@pytest.mark.parametrize("decision", ["APPROVED", "REJECTED"])
def test_both_decisions_require_reason_before_mutating(application, reason, decision):
    application_id = application()
    result = officer.officer_decide_application(application_id, decision, reason, True)
    assert result["error"]["code"] == "invalid_input"
    assert _state(application_id) == (("PENDING", None), [])


def test_500_character_reason_is_accepted(application):
    application_id = application()
    assert officer.officer_decide_application(application_id, "APPROVED", "x" * 500, True)["ok"]
    assert len(_state(application_id)[1][0][2]) == 500


@pytest.mark.parametrize("confirmed", [False, None, 1, "true"])
def test_decision_requires_explicit_true_confirmation(application, confirmed):
    application_id = application()
    result = officer.officer_decide_application(application_id, "APPROVED", "Reviewed", confirmed)
    assert result["error"]["code"] == "confirmation_required"
    assert _state(application_id) == (("PENDING", None), [])


def test_confirmation_defaults_to_false(application):
    application_id = application()
    result = officer.officer_decide_application(application_id, "APPROVED", "Reviewed")
    assert result["error"]["code"] == "confirmation_required"
    assert _state(application_id) == (("PENDING", None), [])


@pytest.mark.parametrize("status", ["WITHDRAWN", "APPROVED", "REJECTED", "DEEMED_APPROVED"])
def test_decision_preserves_every_nonpending_state(application, status):
    application_id = application(status=status)
    result = officer.officer_decide_application(application_id, "REJECTED", "Reviewed", True)
    assert result["error"]["code"] == "not_pending"
    assert _state(application_id) == ((status, None), [])


def test_audit_failure_rolls_back_application_decision(application, monkeypatch):
    application_id = application()

    def unavailable(*args):
        raise RuntimeError("synthetic audit failure; private database information")

    monkeypatch.setattr(officer.portal, "write_audit", unavailable)
    result = officer.officer_decide_application(application_id, "APPROVED", "Reviewed", True)
    assert result["ok"] is False
    assert "private database information" not in repr(result)
    assert _state(application_id) == (("PENDING", None), [])


def test_competing_synthetic_decisions_allow_only_one_audit(application):
    """Lightweight SQLite race; full PostgreSQL concurrency remains pending."""
    application_id = application()
    ready = Barrier(2)

    def decide(decision):
        ready.wait(timeout=5)
        return officer.officer_decide_application(application_id, decision, "Reviewed", True)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(decide, status) for status in ("APPROVED", "REJECTED")]
        results = [future.result(timeout=10) for future in futures]
    assert sum(result["ok"] is True for result in results) == 1
    loser = next(result for result in results if not result["ok"])
    assert loser["error"]["code"] == "not_pending"
    state, audit = _state(application_id)
    assert state[0] in ("APPROVED", "REJECTED")
    assert audit == [(state[0], "officer:pilot-officer", "Reviewed")]


@pytest.mark.parametrize("arguments", [
    {"page": 0}, {"page": True}, {"page": 1000001}, {"page_size": 0},
    {"page_size": 101}, {"page_size": False}, {"status": "unknown"},
    {"status": None}, {"block": None},
])
def test_invalid_queue_inputs_are_safe(principal, arguments):
    result = officer.officer_list_applications(**arguments)
    assert result["ok"] is False
    assert result["error"]["code"] == "invalid_input"


@pytest.mark.parametrize("application_id", [0, -1, True, "1", 2147483648])
def test_invalid_application_ids_are_safe(principal, application_id):
    assert officer.officer_get_application(application_id)["error"]["code"] == "invalid_input"
    assert officer.officer_decide_application(application_id, "APPROVED", "Reviewed", True)["error"]["code"] == "invalid_input"


@pytest.mark.asyncio
async def test_sdk_registers_only_officer_surface_and_boolean_schema(principal):
    from mcp.server.fastmcp import FastMCP

    server = FastMCP("Synthetic officer test")
    officer.register_tools(server)
    tools = {tool.name: tool for tool in await server.list_tools()}
    assert set(tools) == {
        "officer_list_applications", "officer_get_application", "officer_decide_application"
    }
    confirmation = tools["officer_decide_application"].inputSchema["properties"]["confirmed"]
    assert confirmation["type"] == "boolean"
    assert confirmation["default"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("confirmed", ["true", 1])
async def test_sdk_rejects_confirmation_coercion_before_deciding(application, confirmed):
    from mcp.server.fastmcp import FastMCP
    from mcp.server.fastmcp.exceptions import ToolError as SDKToolError

    application_id = application()
    server = FastMCP("Synthetic officer test")
    officer.register_tools(server)
    with pytest.raises(SDKToolError, match="valid boolean"):
        await server.call_tool(
            "officer_decide_application",
            {"application_id": application_id, "decision": "APPROVED", "reason": "Reviewed", "confirmed": confirmed},
        )
    assert _state(application_id) == (("PENDING", None), [])


FIXED_NOW = datetime(2026, 10, 20, 12, 0)


@pytest.fixture
def fixed_clock(monkeypatch):
    monkeypatch.setattr(officer.portal, "now_ist", lambda: FIXED_NOW)
    return FIXED_NOW


def test_decision_allowed_exactly_at_sla_boundary(application, fixed_clock):
    application_id = application(submitted_at=fixed_clock - timedelta(days=15))
    assert officer.officer_decide_application(application_id, "APPROVED", "Reviewed", True)["ok"]


@pytest.mark.parametrize("decision", ["APPROVED", "REJECTED"])
def test_decision_refused_after_sla_because_deemed_approved_by_law(application, fixed_clock, decision):
    application_id = application(submitted_at=fixed_clock - timedelta(days=15, seconds=1))
    result = officer.officer_decide_application(application_id, decision, "Reviewed", True)
    assert result["error"]["code"] == "deemed_approval_due"
    assert _state(application_id) == (("PENDING", None), [])


def test_refused_overdue_application_is_then_deemed_approved_by_job(application, fixed_clock, portal_db):
    from sevasetu.jobs import deemed_approval
    application_id = application(submitted_at=fixed_clock - timedelta(days=16))
    assert officer.officer_decide_application(application_id, "REJECTED", "Reviewed", True)["error"]["code"] == "deemed_approval_due"
    assert deemed_approval.run_once(clock=lambda: fixed_clock, connection_factory=portal_db, notify=lambda *a: None) == 1
    assert _state(application_id)[0] == ("DEEMED_APPROVED", "RTPS-AUTO")


def test_queue_and_detail_show_decision_window(application, fixed_clock):
    fresh = application(submitted_at=fixed_clock - timedelta(days=2))
    overdue = application(submitted_at=fixed_clock - timedelta(days=20))
    items = {item["application_id"]: item for item in officer.officer_list_applications()["applications"]}
    assert items[fresh]["can_decide"] is True and items[fresh]["days_pending"] == 2
    assert items[fresh]["decision_due_by"] == (fixed_clock + timedelta(days=13)).isoformat()
    assert items[overdue]["can_decide"] is False and items[overdue]["days_pending"] == 20
    assert officer.officer_get_application(overdue)["application"]["can_decide"] is False
    decided = application(status="APPROVED")
    assert "can_decide" not in officer.officer_get_application(decided)["application"]


def _portal_client():
    from sevasetu.web.application import app as web_app
    client = web_app.test_client()
    with client.session_transaction() as state:
        state.update(admin=True, logged_in=True, admin_user="pilot-officer")
    return client


@pytest.mark.parametrize("route", ["approve", "reject"])
@pytest.mark.parametrize("note", ["", "   ", "x" * 501])
def test_portal_decision_requires_reason(application, route, note):
    from tests.test_shared import form_post
    application_id = application()
    form_post(_portal_client(), "/admin/%s/%d" % (route, application_id), {"note": note})
    assert _state(application_id) == (("PENDING", None), [])


def test_portal_decision_records_reason_and_refuses_overdue(application, fixed_clock):
    from tests.test_shared import form_post
    client = _portal_client()
    overdue = application(submitted_at=fixed_clock - timedelta(days=16))
    page = client.get("/admin/application/%d" % overdue).data.decode()
    assert "stands approved by law" in page and "/admin/approve/" not in page
    form_post(client, "/admin/reject/%d" % overdue, {"note": "Late rejection"})
    assert _state(overdue) == (("PENDING", None), [])
    fresh = application(submitted_at=fixed_clock - timedelta(days=1))
    form_post(client, "/admin/reject/%d" % fresh, {"note": "  Proof unreadable  "})
    assert _state(fresh) == (("REJECTED", "pilot-officer"), [("REJECTED", "admin:pilot-officer", "Proof unreadable")])


def _checks(application_id):
    result = officer.officer_get_application(application_id)
    assert result["ok"] is True
    assert [c["name"] for c in result["checks"]] == list(officer.portal.RULE_CHECKS)
    return {check["name"]: check for check in result["checks"]}


def _number(application_id):
    with officer.common.transaction() as (_, cur):
        cur.execute("SELECT application_no FROM applications WHERE id = %s", (application_id,))
        return cur.fetchone()[0]


def test_rule_checks_pass_for_a_clean_pending_case(application, fixed_clock):
    application_id = application(submitted_at=fixed_clock - timedelta(days=2), bank_account="111100002222")
    checks = _checks(application_id)
    assert all(check["passed"] is True for check in checks.values())
    assert checks["age_at_submission_60_plus"]["label"] == "76 years at submission: meets the 60-year rule"
    assert checks["age_proof_attached"]["label"] == "Age proof attached"
    assert checks["no_other_live_application_same_person"]["label"] == (
        "No other live application for this bank account and date of birth")
    assert checks["no_other_live_application_same_mobile"]["label"] == (
        "No other live application for this mobile number")
    assert checks["within_decision_window"]["label"] == "Decide by 2 Nov 2026, 12:00 (13 days left)"


def test_rule_checks_flag_every_failure_without_unmasking(application, fixed_clock):
    application_id = application(
        submitted_at=fixed_clock - timedelta(days=20), doc_path="", mobile="9876543210",
        bank_account="555566667777", dob=date(1969, 6, 1),
    )
    same_person = application(status="APPROVED", bank_account="555566667777", dob=date(1969, 6, 1))
    same_mobile = application(block="Rajapara", mobile="9876543210", bank_account="999988887777")
    with officer.common.transaction() as (_, cur):
        cur.execute("SELECT count(*) FROM audit_log")
        audit_before = cur.fetchone()[0]
    checks = _checks(application_id)
    assert all(check["passed"] is False for check in checks.values())
    assert checks["age_at_submission_60_plus"]["label"] == "57 years at submission: below 60"
    assert checks["age_proof_attached"]["label"] == "Age proof missing"
    assert checks["no_other_live_application_same_person"]["label"] == (
        "Another live application exists for this bank account and date of birth: %s" % _number(same_person))
    assert checks["no_other_live_application_same_mobile"]["label"] == (
        "Another live application exists for this mobile number: %s" % _number(same_mobile))
    assert checks["within_decision_window"]["label"] == "Past the 15-day limit: stands approved by law"
    labels = repr(checks)
    assert "9876543210" not in labels and "555566667777" not in labels and "1969" not in labels
    # Reading the checks changes nothing.
    assert _state(application_id) == (("PENDING", None), [])
    with officer.common.transaction() as (_, cur):
        cur.execute("SELECT count(*) FROM audit_log")
        assert cur.fetchone()[0] == audit_before


def test_age_check_uses_the_submission_date(application, fixed_clock):
    # 59 when submitted ten days ago, 60 today: the rule applies at submission.
    application_id = application(submitted_at=fixed_clock - timedelta(days=10), dob=date(1966, 10, 15),
                                 bank_account="222233334444")
    check = _checks(application_id)["age_at_submission_60_plus"]
    assert check["passed"] is False and check["label"] == "59 years at submission: below 60"


def test_only_other_live_applications_count(application, fixed_clock):
    application_id = application(mobile="9811111111", bank_account="333344445555")
    for status in ("REJECTED", "WITHDRAWN"):
        application(status=status, mobile="9811111111", bank_account="333344445555")
    checks = _checks(application_id)
    assert checks["no_other_live_application_same_person"]["passed"] is True
    assert checks["no_other_live_application_same_mobile"]["passed"] is True
    application(status="DEEMED_APPROVED", bank_account="333344445555")
    assert _checks(application_id)["no_other_live_application_same_person"]["passed"] is False


def test_live_application_outside_officer_blocks_is_counted_not_named(application, fixed_clock):
    application_id = application(mobile="9822222222", bank_account="444455556666")
    hidden = application(block="Namti", mobile="9822222222", bank_account="444455556666")
    checks = _checks(application_id)
    for name, subject in (("no_other_live_application_same_person", "this bank account and date of birth"),
                          ("no_other_live_application_same_mobile", "this mobile number")):
        assert checks[name]["passed"] is False
        assert checks[name]["label"] == "Another live application exists for %s: 1 in another block" % subject
    assert _number(hidden) not in repr(checks)


def test_decision_window_not_applicable_once_decided(application, fixed_clock):
    application_id = application(status="APPROVED", bank_account="666677778888")
    check = _checks(application_id)["within_decision_window"]
    assert check["passed"] is None and check["label"] == "No decision due: status is APPROVED"


def test_unrecorded_fields_make_checks_not_applicable(application, fixed_clock):
    application_id = application(dob=None, bank_account="")
    checks = _checks(application_id)
    assert checks["age_at_submission_60_plus"]["passed"] is None
    assert checks["age_at_submission_60_plus"]["label"] == "Age at submission unknown: date of birth not recorded"
    assert checks["no_other_live_application_same_person"]["passed"] is None
    assert checks["no_other_live_application_same_person"]["label"] == (
        "Cannot check: bank account or date of birth not recorded")


def test_duplicate_label_names_at_most_ten_applications(application, fixed_clock):
    application_id = application(mobile="9833333333", bank_account="777788889999")
    others = [application(mobile="9833333333", bank_account="1000%08d" % n) for n in range(12)]
    application(block="Namti", mobile="9833333333", bank_account="200011112222")
    label = _checks(application_id)["no_other_live_application_same_mobile"]["label"]
    named = ", ".join(_number(other) for other in others[:10])
    assert label == ("Other live applications exist for this mobile number: %s, 2 more, 1 in another block" % named)


def test_plural_duplicates_named_and_counted(application, fixed_clock):
    application_id = application(mobile="9844444444", bank_account="300011112222")
    named = application(mobile="9844444444", bank_account="300011113333")
    for _ in range(2):
        application(block="Namti", mobile="9844444444", bank_account="300011114444")
    label = _checks(application_id)["no_other_live_application_same_mobile"]["label"]
    assert label == "Other live applications exist for this mobile number: %s, 2 in other blocks" % _number(named)


@pytest.mark.parametrize("age, passed, left", [
    (timedelta(days=15), True, "less than a day left"),
    (timedelta(days=15, microseconds=1), False, None),
    (timedelta(days=14), True, "1 day left"),
    (timedelta(days=13, hours=23), True, "1 day left"),
])
def test_decision_window_check_boundaries(application, fixed_clock, age, passed, left):
    application_id = application(submitted_at=fixed_clock - age, bank_account="400011112222")
    check = _checks(application_id)["within_decision_window"]
    assert check["passed"] is passed
    if left:
        assert check["label"].endswith("(%s)" % left)
    else:
        assert check["label"] == "Past the 15-day limit: stands approved by law"


def test_checks_for_unrecorded_mobile_and_submission_time(application, fixed_clock):
    application_id = application(bank_account="500011112222")
    with officer.common.transaction() as (_, cur):
        cur.execute("UPDATE applications SET mobile = NULL, submitted_at = NULL WHERE id = %s", (application_id,))
    checks = _checks(application_id)
    assert checks["age_at_submission_60_plus"]["passed"] is None
    assert checks["age_at_submission_60_plus"]["label"] == "Age at submission unknown: submission time not recorded"
    assert checks["no_other_live_application_same_mobile"]["passed"] is None
    assert checks["no_other_live_application_same_mobile"]["label"] == "Cannot check: mobile number not recorded"
    assert checks["within_decision_window"]["passed"] is True
    assert checks["within_decision_window"]["label"] == "No submission time recorded: no deemed-approval date"
