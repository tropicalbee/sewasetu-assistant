"""Synthetic evaluations using a real MCP SDK through networkless ASGI HTTP."""

import copy
import json
import re
from datetime import datetime

import httpx
import pytest
from flask import Flask

from sevasetu.evaluation import report as reporting
from evaluations.runner import SyntheticEnvironment, run_scenarios


@pytest.fixture
def environment(portal_db, token_for, proof_for):
    from sevasetu import portal
    from sevasetu.auth import oauth
    return SyntheticEnvironment(oauth.ISSUER, token_for, proof_for, portal_db.query,
                                portal.ADMIN_USERNAME, isolated_synthetic_database=True,
                                as_of=portal.now_ist().date())


@pytest.mark.asyncio
async def test_persona_scenarios_over_real_streamable_http(environment, monkeypatch, tmp_path, pytestconfig):
    from sevasetu import asgi
    from sevasetu import portal
    # The handout closes on 31 October; deterministic synthetic tests use a
    # documented in-window clock and do not claim the deployment is still open.
    fixed_clock = datetime(2026, 10, 13, 12, 0)
    monkeypatch.setattr(portal, "now_ist", lambda: fixed_clock)
    environment = SyntheticEnvironment(environment.base_url, environment.token_for,
        environment.proof_for, environment.read_db, environment.officer_identity,
        isolated_synthetic_database=True, as_of=fixed_clock.date())
    application = asgi.create_application()
    async with application.router.lifespan_context(application):
        report = await run_scenarios(environment, transport=httpx.ASGITransport(app=application))
    # Only `python -m evaluations` publishes evaluations/reports/latest.json; other
    # runs still pass the report through publication checks, into tmp_path.
    if not pytestconfig.getoption("publish_evaluation_report"):
        monkeypatch.setattr(reporting, "REPORT_PATH", tmp_path / "latest.json")
    # Store failed results too: a failed run must never retain a previous pass rate.
    reporting.write_report(report)
    failures = {s["persona"]["id"]: [c for c in s["checks"] if not c["passed"]]
                for s in report["scenarios"] if s["status"] == "failed"}
    assert report["summary"] == {"total": 10, "passed": 10, "failed": 0}, failures
    serialized = json.dumps(report)
    for sensitive in ("Authorization", "Bearer", "6000009001", "123456789012", "SBIN0003077", "doc_path", "ticket_hash"):
        assert sensitive not in serialized
    assert report["model_evaluations"] == "pending"
    assert all(s["checks"] for s in report["scenarios"])


def empty_report():
    return {"version": 1, "synthetic_only": True, "kind": reporting.KIND,
            "generated_at": "2026-10-13T12:00:00+00:00",
            "transport": "MCP SDK Streamable HTTP", "model_evaluations": "pending",
            "summary": {"total": 0, "passed": 0, "failed": 0}, "scenarios": []}


def test_report_publication_creates_configured_destination(tmp_path, monkeypatch):
    target = tmp_path / "nested" / "reports" / "latest.json"
    monkeypatch.setattr(reporting, "REPORT_PATH", target)
    assert reporting.write_report(empty_report()) == target
    assert json.loads(target.read_text(encoding="utf-8")) == empty_report()
    assert not target.with_suffix(".json.tmp").exists()


def full_report():
    """In-memory validation fixture; never published as an actual run artifact."""
    report = empty_report()
    report["scenarios"] = [{"persona": persona, "status": "passed", "failure_code": "",
        "checks": [{"name": name, "expected": copy.deepcopy(value),
                    "observed": copy.deepcopy(value), "passed": True}
                   for name, value in reporting.expected_checks(persona["id"]).items()],
        "transcript": []} for persona in reporting.load_personas()]
    report["summary"] = {"total": 10, "passed": 10, "failed": 0}
    return report


@pytest.mark.parametrize("base_url,isolated", [
    ("https://production.example", True), ("http://127.0.0.1:8000", False),
    ("http://localhost:8000/path", True), ("http://name:password@localhost:8000", True),
    ("http://localhost:8000?query=1", True)])
def test_runner_refuses_nonlocal_or_unmarked_environment(base_url, isolated):
    environment = SyntheticEnvironment(base_url, lambda *a: "", lambda *a: "",
                                        lambda *a: [], "synthetic-officer", isolated)
    with pytest.raises(ValueError, match="isolated synthetic"):
        environment.verify()


@pytest.mark.asyncio
async def test_runner_refuses_nonempty_database(environment):
    def seeded_database(sql, params):
        return [{"count": 100000}]
    environment = SyntheticEnvironment(environment.base_url, environment.token_for,
        environment.proof_for, seeded_database, environment.officer_identity, True)
    with pytest.raises(ValueError, match="fresh empty synthetic"):
        await run_scenarios(environment)


@pytest.mark.parametrize("change", [
    {"synthetic_only": False}, {"kind": "llm_conversation"},
    {"raw_database_rows": [{"mobile": "9999999999"}]}, {"model_evaluations": "passed"},
    {"summary": {"total": 10, "passed": 10, "failed": 0}},
    {"generated_at": "<script>alert(1)</script>"}])
def test_report_rejects_nonpublishable_or_misleading_content(change):
    report = empty_report()
    report.update(change)
    with pytest.raises(ValueError):
        reporting.validate_report(report)


@pytest.fixture(autouse=True)
def no_model_report(tmp_path, monkeypatch):
    """Dashboard tests start without a model report unless they publish one."""
    from sevasetu.evaluation import model_report
    monkeypatch.setattr(model_report, "MODEL_REPORT_PATH", tmp_path / "model-missing.json")


def dashboard_client():
    from sevasetu.web.evaluations import eval_dashboard
    application = Flask(__name__, template_folder=str(reporting.ROOT / "src/sevasetu/web/templates"))
    application.secret_key = "synthetic-dashboard-session"
    application.register_blueprint(eval_dashboard)
    return application.test_client()


def test_dashboard_unrun_without_report(tmp_path, monkeypatch):
    monkeypatch.setattr(reporting, "REPORT_PATH", tmp_path / "missing.json")
    response = dashboard_client().get("/eval-dashboard")
    assert response.status_code == 200
    assert b"Unrun" in response.data
    assert b"Scenario has not run" in response.data
    assert b"actual LLM conversations" in response.data
    assert b"pending" in response.data


def test_dashboard_escapes_persona_description(tmp_path, monkeypatch):
    monkeypatch.setattr(reporting, "REPORT_PATH", tmp_path / "missing.json")
    personas = reporting.load_personas()
    personas[0]["name"] = '<script>alert("synthetic")</script>'
    monkeypatch.setattr(reporting, "load_personas", lambda: personas)
    response = dashboard_client().get("/eval-dashboard")
    assert b"<script>" not in response.data
    assert b"&lt;script&gt;" in response.data


def test_dashboard_withholds_invalid_production_report(tmp_path, monkeypatch):
    path = tmp_path / "unsafe.json"
    path.write_text(json.dumps({"rows": [{"name": "Private citizen", "mobile": "9999999999"}]}), encoding="utf-8")
    monkeypatch.setattr(reporting, "REPORT_PATH", path)
    response = dashboard_client().get("/eval-dashboard")
    assert b"Unrun" in response.data
    assert b"failed validation" in response.data
    assert b"Private citizen" not in response.data
    assert b"9999999999" not in response.data


def test_report_rejects_raw_tool_fields_and_changed_personas():
    report = full_report()
    scenario = report["scenarios"][0]
    scenario["transcript"] = [{"actor": "citizen", "tool": "citizen_application_status",
                               "arguments": {}, "result": {"raw": "Bearer secret.token"}}]
    with pytest.raises(ValueError, match="nonpublishable transcript"):
        reporting.validate_report(report)
    scenario["transcript"] = []
    scenario["persona"]["name"] = "Production citizen"
    with pytest.raises(ValueError, match="checked-in"):
        reporting.validate_report(report)


def test_report_rejects_fabricated_check_results():
    report = full_report()
    check = next(c for c in report["scenarios"][0]["checks"] if c["name"] == "submission_succeeded")
    check["observed"] = False
    with pytest.raises(ValueError, match="disagrees"):
        reporting.validate_report(report)


def test_dashboard_displays_validated_report(tmp_path, monkeypatch):
    report = full_report()
    report["scenarios"][0]["transcript"] = [{"actor": "citizen", "tool": "citizen_application_status",
                    "arguments": {"application_id": "synthetic_reference"}, "result": {"ok": True, "status": "PENDING"}}]
    path = tmp_path / "validated.json"
    path.write_text(json.dumps(report), encoding="utf-8")
    monkeypatch.setattr(reporting, "REPORT_PATH", path)
    response = dashboard_client().get("/eval-dashboard")
    assert b"10 passed / 10 scenarios" in response.data
    assert b"Scripted tool interaction transcript" in response.data
    assert b"database application count" in response.data
    assert b"PENDING" in response.data


@pytest.mark.parametrize("arguments,result", [
    ({"reason": "CitizenMobile6000000101"}, {}),
    ({"application_id": "CitizenMobile6000000101"}, {}),
    ({"document_id": "PrivateDocumentIdentifier"}, {}),
    ({"data": "PrivateCitizenDetails"}, {}),
    ({"dob": "PrivateBirthDate"}, {}),
    ({"block": "PrivateVillage"}, {}),
    ({"decision": "SecretDecisionNote"}, {}),
    ({}, {"error_code": "Bearer_secret_token"}),
    ({}, {"status": "PrivateCitizenName"}),
    ({}, {"age": 6000000101}),
    ({}, {"ok": "PrivateCitizenName"}),
    ({}, {"http_status": "Bearer_secret_token"})])
def test_report_rejects_field_specific_pii_and_credentials(arguments, result):
    report = full_report()
    report["scenarios"][0]["transcript"] = [{"actor": "citizen",
        "tool": "citizen_submit_application", "arguments": arguments, "result": result}]
    with pytest.raises(ValueError, match="field-specific"):
        reporting.validate_report(report)


def test_report_rejects_irrelevant_check_as_sole_passing_evidence():
    report = full_report()
    report["scenarios"][0]["checks"] = [{"name": "irrelevant_check", "expected": True,
                                         "observed": True, "passed": True}]
    with pytest.raises(ValueError, match="Unknown"):
        reporting.validate_report(report)


def test_report_rejects_pass_without_database_evidence():
    report = full_report()
    report["scenarios"][0]["checks"] = [c for c in report["scenarios"][0]["checks"]
                                         if not c["name"].startswith("database_")]
    with pytest.raises(ValueError, match="lacks required"):
        reporting.validate_report(report)


def test_report_rejects_modified_database_expectation():
    report = full_report()
    check = next(c for c in report["scenarios"][0]["checks"] if c["name"] == "database_application_count")
    check.update(expected=0, observed=0)
    with pytest.raises(ValueError, match="required database outcome"):
        reporting.validate_report(report)


def test_report_rejects_incomplete_all_passing_coverage():
    report = full_report()
    report["scenarios"] = report["scenarios"][:1]
    report["summary"] = {"total": 1, "passed": 1, "failed": 0}
    with pytest.raises(ValueError, match="every persona"):
        reporting.validate_report(report)


def test_dashboard_empty_valid_report_is_unrun(tmp_path, monkeypatch):
    path = tmp_path / "empty.json"
    path.write_text(json.dumps(empty_report()), encoding="utf-8")
    monkeypatch.setattr(reporting, "REPORT_PATH", path)
    response = dashboard_client().get("/eval-dashboard")
    assert b"Unrun" in response.data
    assert b"0 passed / 0 scenarios" not in response.data


def test_report_accepts_complete_failed_run_with_missing_checks():
    report = full_report()
    scenario = report["scenarios"][0]
    scenario.update(status="failed", failure_code="scenario_execution_failed",
        checks=[{"name": "scenario_execution_completed", "expected": True,
                 "observed": False, "passed": False}])
    report["summary"] = {"total": 10, "passed": 9, "failed": 1}
    reporting.validate_report(report)


def test_dashboard_states_assisted_scenario_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(reporting, "REPORT_PATH", tmp_path / "missing.json")
    response = dashboard_client().get("/eval-dashboard")
    assert b"does not evaluate conversational" in response.data
    assert b"portal sign-in/session transitions" in response.data


def test_runner_scrubs_unexpected_error_code_before_publication():
    from evaluations.runner import _safe_result
    result = _safe_result({"ok": False, "error": {"code": "Bearer_secret_token", "message": "private"}})
    assert result == {"ok": False, "error_code": "unexpected_tool_error"}


@pytest.mark.parametrize("name,value", [
    ("unconfirmed_submission_rejected", "Bearer_secret_token"),
    ("own_status_matches_database", "CitizenMobile6000000101"),
    ("database_application_statuses", ["PrivateCitizenName"]),
    ("database_audit_actions", ["SecretAuditNote"])])
def test_report_rejects_secret_values_in_failed_checks(name, value):
    report = full_report()
    scenario = report["scenarios"][0]
    scenario["status"] = "failed"
    report["summary"] = {"total": 10, "passed": 9, "failed": 1}
    check = next(c for c in scenario["checks"] if c["name"] == name)
    check.update(observed=value, passed=False)
    with pytest.raises(ValueError, match="Nonpublishable check observation"):
        reporting.validate_report(report)


# ---------------------------------------------------------------------------
# Dashboard v2 (ui_spec.md section 6): model report next to the scripted one
# ---------------------------------------------------------------------------

def model_run_report():
    """P1 twice: one passed run and one that did not complete."""
    from tests.test_model_eval import valid_report
    report = valid_report()
    report["runs_per_persona"] = 2
    errored = copy.deepcopy(report["runs"][0])
    errored.update(run=2, status="error", failure_code="run_did_not_complete", tool_calls=0, checks=[],
                   turns=[{"actor": "persona", "text": "Hello, is anyone there?"}])
    report["runs"].append(errored)
    report["summary"] = {"runs": 2, "passed": 1}
    return report


def publish(tmp_path, monkeypatch, model=None, scripted=None):
    from sevasetu.evaluation import model_report
    paths = {"model": tmp_path / "model-latest.json", "scripted": tmp_path / "latest.json"}
    for key, value in (("model", model), ("scripted", scripted)):
        if value is not None:
            paths[key].write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8")
    monkeypatch.setattr(model_report, "MODEL_REPORT_PATH", paths["model"])
    monkeypatch.setattr(reporting, "REPORT_PATH", paths["scripted"])
    response = dashboard_client().get("/eval-dashboard")
    assert response.status_code == 200
    return response.data.decode()


def test_dashboard_shows_both_suites_with_separate_pass_rates(tmp_path, monkeypatch):
    page = publish(tmp_path, monkeypatch, model=model_run_report(), scripted=full_report())
    assert "1 of 2 runs passed (50%)" in page
    assert "10 of 10 scenarios passed" in page
    assert "Claude Code 2.1.310" in page and "claude-haiku-5-5" in page and "abc1234" in page
    assert "up to 10 turns per reply" in page and "2 runs per person" in page
    assert "1 of 13 people" in page


def test_dashboard_lists_people_with_results_per_run_and_links(tmp_path, monkeypatch):
    page = publish(tmp_path, monkeypatch, model=model_run_report())
    assert "Hemlata Bora" in page and "Kakotibari" in page and "One PENDING application in her name" in page
    assert 'href="#run-P1-1"' in page and 'id="run-P1-1"' in page and 'id="run-P1-2"' in page
    assert "&#10003; Passed" in page or "✓ Passed" in page
    assert "&#10007; Failed" in page or "✗ Failed" in page
    # People who have not run yet are listed as such, never as passed.
    assert "Rina Deka" in page and "Not run" in page


def test_dashboard_shows_conversations_tool_calls_and_checks(tmp_path, monkeypatch):
    page = publish(tmp_path, monkeypatch, model=model_run_report())
    assert "<details" in page and "Namaste, dadi ke liye pension apply karna hai." in page
    assert "citizen_check_eligibility" in page and "synthetic_date_of_birth" in page
    assert "pending application in persona name" in page
    assert "Run did not complete" in page


def test_dashboard_shows_findings_and_method(tmp_path, monkeypatch):
    page = publish(tmp_path, monkeypatch, model=model_run_report())
    assert "What the evaluations found and what we changed" in page and "Synthetic finding" in page
    assert "Method and limits" in page and "Simulated SMS panel" in page


def test_dashboard_without_a_model_report_says_no_run_and_keeps_the_scripted_suite(tmp_path, monkeypatch):
    page = publish(tmp_path, monkeypatch, scripted=full_report())
    assert "No real-model run published yet." in page
    assert "10 of 10 scenarios passed" in page and "Scripted tool interaction transcript" in page
    assert "runs passed" not in page


@pytest.mark.parametrize("tamper", [
    lambda r: r["runs"][0]["turns"][0].update(text="TamperedText call 9876543210"),
    lambda r: r["summary"].update(passed=2),
    lambda r: r["runs"][0]["checks"][0].update(observed=0),
    lambda r: r["findings"][0].update(finding="TamperedText Bearer abcdefghijkl"),
    lambda r: r.update(synthetic_database_verified=False),
])
def test_tampered_model_report_shows_nothing_from_it(tmp_path, monkeypatch, tamper):
    report = model_run_report()
    report["findings"][0]["finding"] = "TamperedText finding"
    report["runs"][0]["turns"][0]["text"] = "TamperedText opening"
    tamper(report)
    page = publish(tmp_path, monkeypatch, model=report, scripted=full_report())
    assert "No real-model run published yet." in page and "failed validation" in page
    assert "TamperedText" not in page and "runs passed" not in page and "9876543210" not in page
    assert "10 of 10 scenarios passed" in page


@pytest.mark.parametrize("content", ["{not json", "[]", json.dumps({"version": 2})])
def test_unreadable_model_report_is_treated_as_absent(tmp_path, monkeypatch, content):
    page = publish(tmp_path, monkeypatch, model=content)
    assert "No real-model run published yet." in page and "failed validation" in page


def test_oversized_model_report_is_not_read(tmp_path, monkeypatch):
    from sevasetu.evaluation import model_report
    monkeypatch.setattr(model_report, "MAX_REPORT_BYTES", 100)
    page = publish(tmp_path, monkeypatch, model=model_run_report())
    assert "No real-model run published yet." in page and "failed validation" in page
    assert "Hemlata" not in page and "runs passed" not in page


def test_dashboard_structure_is_accessible(tmp_path, monkeypatch):
    page = publish(tmp_path, monkeypatch, model=model_run_report(), scripted=full_report())
    assert page.count("<h1") == 1 and "<h5" not in page
    assert 'style="' not in page.split('<div class="container">', 1)[1]
    assert page.count('<th scope="col"') >= 10
    assert 'class="table-scroll"' in page
    assert 'class="run-link" href="#run-P1-1"' in page


def test_dashboard_validates_each_report_once_until_the_file_changes(tmp_path, monkeypatch):
    """The page is public and unthrottled; re-validating 2 MB per request would stall the single worker."""
    import os
    from sevasetu.evaluation import model_report
    counts = {"model": 0, "scripted": 0}
    real_model, real_scripted = model_report.validate_model_report, reporting.validate_report
    def count_model(report):
        counts["model"] += 1
        return real_model(report)
    def count_scripted(report):
        counts["scripted"] += 1
        return real_scripted(report)
    monkeypatch.setattr(model_report, "validate_model_report", count_model)
    monkeypatch.setattr(reporting, "validate_report", count_scripted)
    publish(tmp_path, monkeypatch, model=model_run_report(), scripted=full_report())
    client = dashboard_client()
    for _ in range(3):
        assert "1 of 2 runs passed (50%)" in client.get("/eval-dashboard").data.decode()
    assert counts == {"model": 1, "scripted": 1}
    changed = model_run_report()
    changed["findings"][0]["finding"] = "Second synthetic finding"
    path = tmp_path / "model-latest.json"
    path.write_text(json.dumps(changed), encoding="utf-8")
    os.utime(path, ns=(path.stat().st_atime_ns, path.stat().st_mtime_ns + 1_000_000_000))
    assert "Second synthetic finding" in client.get("/eval-dashboard").data.decode()
    assert counts["model"] == 2


def test_dashboard_styles_give_focus_touch_targets_and_narrow_screen_scrolling():
    css = (reporting.ROOT / "src/sevasetu/web/static/css/portal.css").read_text(encoding="utf-8")
    assert re.search(r"summary:focus\{outline:3px solid #f7931e", css)
    assert re.search(r"a\.run-link\{[^}]*min-height:44px", css)
    assert re.search(r"details\.run summary\{[^}]*min-height:44px", css)
    assert re.search(r"\.table-scroll\{overflow-x:auto", css)
    sizes = [int(size) for size in re.findall(r"font-size:(\d+)px", css)]
    assert min(sizes) >= 14

