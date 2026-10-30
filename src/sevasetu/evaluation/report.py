"""Publish only a small, strictly validated synthetic evaluation report."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

ROOT = Path.cwd()
REPORT_DIR = ROOT / "evaluations" / "reports"
REPORT_PATH = Path(os.environ.get("EVALUATION_REPORT_PATH", str(REPORT_DIR / "latest.json")))
KIND = "deterministic-scripted-mcp-client"
ARGUMENT_KEYS = {"data", "dob", "block", "document_id", "declaration_confirmed",
                 "application_id", "decision", "reason", "confirmed", "page",
                 "page_size", "limit", "offset", "status", "credential_audience"}
RESULT_KEYS = {"ok", "eligible", "can_submit", "has_more", "age", "total", "page",
               "page_size", "status", "error_code", "application_count", "http_status"}
STATUSES = {"PENDING", "APPROVED", "REJECTED", "WITHDRAWN", "DEEMED_APPROVED"}
AUDIT_ACTIONS = {"SUBMIT", "APPROVED", "REJECTED", "WITHDRAW", "DEEMED_APPROVED"}
ERROR_CODES = {"forbidden", "invalid_input", "invalid_document", "confirmation_required",
               "validation_failed", "window_closed", "active_application_exists", "duplicate_beneficiary", "unsupported_block",
               "not_found", "ambiguous", "not_withdrawable", "not_pending", "deemed_approval_due", "unavailable",
               "mcp_tool_error", "unstructured_tool_result", "unexpected_tool_error"}
TOOLS = {"initialize", "citizen_scheme_info", "citizen_check_eligibility",
         "citizen_prepare_document_upload", "citizen_preview_application",
         "citizen_submit_application", "citizen_list_applications",
         "citizen_application_status", "citizen_withdraw_application",
         "officer_list_applications", "officer_get_application", "officer_decide_application"}


def expected_checks(persona_id: str) -> dict:
    """Required evidence and database outcomes for each scripted scenario.

    A pass requires every named check. Expected values are fixed by the scenario,
    rather than accepting arbitrary assertions from a report producer.
    """
    blocked = persona_id in {"underage", "missing_proof", "out_of_pilot", "wrong_audience"}
    status = {"officer_approve": "APPROVED", "officer_reject": "REJECTED"}.get(persona_id, "PENDING")
    checks = {"database_application_count": 0 if blocked else 1,
              "database_application_statuses": [] if blocked else [status],
              "database_audit_actions": [] if blocked else ["SUBMIT"]}
    if persona_id == "wrong_audience":
        checks["wrong_audience_rejected"] = True
        return checks
    checks["citizen_surface_separated"] = True
    if persona_id == "underage":
        checks["underage_ineligible"] = False
    elif persona_id == "out_of_pilot":
        checks["out_of_pilot_ineligible"] = "unsupported_block"
    else:
        checks["eligible_by_age_and_pilot"] = True
    if blocked:
        checks["invalid_submission_rejected"] = False
        return checks
    checks.update(submission_succeeded=True, own_status_available=True,
                  own_status_matches_database=status, database_portal_account_count=1)
    if persona_id == "eligible_submission":
        checks.update(scheme_information_available=True, portal_proof_handoff_available=True,
                      valid_preview_can_submit=True,
                      unconfirmed_submission_rejected="confirmation_required",
                      unconfirmed_submission_no_database_write=0)
    elif persona_id == "duplicate":
        checks["duplicate_submission_rejected"] = "active_application_exists"
    elif persona_id == "assisted_shared_phone":
        checks["assisted_applicant_name_preserved"] = True
    elif persona_id in {"officer_approve", "officer_reject"}:
        checks.update(officer_surface_separated=True, officer_queue_contains_application=True,
                      officer_detail_available=True, officer_decision_succeeded=True,
                      database_decision_actor_recorded=True,
                      database_decision_timestamp_recorded=True,
                      database_decision_reason_recorded=True)
        checks["database_audit_actions"].append(status)
    elif persona_id == "cross_citizen":
        checks.update(other_citizen_surface_separated=True,
                      cross_citizen_read_rejected="not_found",
                      cross_citizen_withdraw_rejected="not_withdrawable")
    return checks


def load_personas(suite: str = "scripted") -> list[dict]:
    """Checked-in personas of one suite; cards without `suites` are scripted ones."""
    personas = json.loads((Path(__file__).parent / "personas.json").read_text(encoding="utf-8"))
    return [p for p in personas if suite in p.get("suites", ("scripted",))]


def validate_report(report: dict) -> dict:
    """Reject free text/raw tool output; the dashboard must never publish a DB dump.

    Personas are matched to checked-in definitions. Runtime report text is limited
    to enumerations and safe identifiers, plus small numeric/boolean assertions.
    """
    top = {"version", "synthetic_only", "kind", "generated_at", "transport",
           "model_evaluations", "summary", "scenarios"}
    if not isinstance(report, dict) or set(report) != top:
        raise ValueError("Unexpected report shape")
    if (type(report["version"]) is not int or report["version"] != 1 or report["synthetic_only"] is not True
            or report["kind"] != KIND or report["transport"] != "MCP SDK Streamable HTTP"
            or report["model_evaluations"] != "pending"):
        raise ValueError("Only synthetic scripted MCP-client reports are publishable")
    if not isinstance(report["generated_at"], str) or not re.fullmatch(
            r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+00:00", report["generated_at"]):
        raise ValueError("Invalid report timestamp")
    personas = {p["id"]: p for p in load_personas()}
    scenarios = report["scenarios"]
    if not isinstance(scenarios, list) or len(scenarios) > len(personas):
        raise ValueError("Invalid scenarios")
    seen = set()
    for scenario in scenarios:
        if not isinstance(scenario, dict) or set(scenario) != {
                "persona", "status", "transcript", "checks", "failure_code"}:
            raise ValueError("Unexpected scenario shape")
        persona = scenario["persona"]
        if not isinstance(persona, dict) or persona != personas.get(persona.get("id")):
            raise ValueError("Persona must match a checked-in synthetic definition")
        if persona["id"] in seen:
            raise ValueError("Duplicate persona")
        seen.add(persona["id"])
        if scenario["status"] not in ("passed", "failed"):
            raise ValueError("Invalid result status")
        if scenario["failure_code"] not in ("", "scenario_execution_failed"):
            raise ValueError("Invalid execution failure code")
        required = expected_checks(persona["id"])
        permitted = {**required, "scenario_execution_completed": True}
        check_names = set()
        if not isinstance(scenario["checks"], list) or len(scenario["checks"]) > 40:
            raise ValueError("Invalid checks")
        for check in scenario["checks"]:
            if not isinstance(check, dict) or set(check) != {"name", "expected", "observed", "passed"}:
                raise ValueError("Unexpected check shape")
            name = check["name"]
            if not isinstance(name, str) or name not in permitted or name in check_names:
                raise ValueError("Unknown or duplicate scenario check")
            check_names.add(name)
            if not _same(check["expected"], permitted[name]):
                raise ValueError("Check expectation disagrees with the required database outcome")
            _check_observation(name, check["observed"], permitted[name])
            if type(check["passed"]) is not bool:
                raise ValueError("Invalid check result")
            if check["passed"] != _same(check["expected"], check["observed"]):
                raise ValueError("Check result disagrees with its observed value")
        if not isinstance(scenario["transcript"], list) or len(scenario["transcript"]) > 40:
            raise ValueError("Invalid transcript")
        for turn in scenario["transcript"]:
            if not isinstance(turn, dict) or set(turn) != {"actor", "tool", "arguments", "result"}:
                raise ValueError("Unexpected transcript shape")
            if turn["actor"] not in ("citizen", "officer", "other_citizen"):
                raise ValueError("Invalid transcript actor")
            if turn["tool"] not in TOOLS:
                raise ValueError("Invalid transcript tool")
            if not isinstance(turn["arguments"], dict) or not isinstance(turn["result"], dict):
                raise ValueError("Invalid transcript content")
            for content, allowed in ((turn["arguments"], ARGUMENT_KEYS),
                                     (turn["result"], RESULT_KEYS)):
                if set(content) - allowed:
                    raise ValueError("Report contains nonpublishable transcript fields")
                for key, value in content.items():
                    _transcript_value(key, value, argument=content is turn["arguments"], personas=personas)
        passed = bool(scenario["checks"]) and all(c["passed"] for c in scenario["checks"])
        if scenario["status"] == "passed" and (not passed or scenario["failure_code"]):
            raise ValueError("Passing scenario must have passing checks")
        if scenario["status"] == "passed" and check_names != set(required):
            raise ValueError("Passing scenario lacks required tool or database evidence")
        if "scenario_execution_completed" in check_names and not scenario["failure_code"]:
            raise ValueError("Execution failure evidence requires an execution failure code")
    if seen and seen != set(personas):
        raise ValueError("Report must cover every persona or be explicitly empty and unrun")
    summary = report["summary"]
    expected = {"total": len(scenarios),
                "passed": sum(s["status"] == "passed" for s in scenarios),
                "failed": sum(s["status"] == "failed" for s in scenarios)}
    if (not isinstance(summary, dict) or set(summary) != set(expected)
            or any(type(value) is not int for value in summary.values()) or summary != expected):
        raise ValueError("Incorrect report totals")
    return report


def _same(left, right):
    return type(left) is type(right) and left == right


def _check_observation(name, value, expected):
    if value is None:
        return  # Missing tool fields are meaningful failed observations.
    if type(expected) is bool and type(value) is bool:
        return
    if type(expected) is int and type(value) is int and 0 <= value <= 100000:
        return
    if isinstance(expected, str):
        allowed = STATUSES if name == "own_status_matches_database" else ERROR_CODES
        if isinstance(value, str) and value in allowed:
            return
    if isinstance(expected, list) and isinstance(value, list) and len(value) <= 30:
        allowed = (STATUSES if name == "database_application_statuses" else AUDIT_ACTIONS) | {"unexpected_database_value"}
        if all(isinstance(item, str) and item in allowed for item in value):
            return
    raise ValueError("Nonpublishable check observation")


def _transcript_value(key, value, *, argument, personas):
    markers = {"data": "synthetic_persona_fields_and_redacted_bank_details",
               "dob": "synthetic_date_of_birth", "document_id": "synthetic_reference",
               "application_id": "synthetic_reference", "reason": "synthetic_decision_reason",
               "credential_audience": "citizen_resource"}
    if argument and key in markers and value == markers[key]:
        return
    if argument and key == "block" and value in {p["block"] for p in personas.values()}:
        return
    if argument and key == "decision" and value in {"APPROVED", "REJECTED"}:
        return
    if key == "status" and isinstance(value, str) and value in STATUSES:
        return
    if key in {"ok", "eligible", "can_submit", "has_more", "declaration_confirmed", "confirmed"} and type(value) is bool:
        return
    if key == "error_code" and isinstance(value, str) and value in ERROR_CODES:
        return
    if key == "http_status" and (value is None or type(value) is int and value in {200, 400, 401, 403, 404, 405, 429, 500, 502, 503}):
        return
    bounds = {"age": (0, 130), "total": (0, 100000), "application_count": (0, 100000),
              "page": (1, 1000000), "page_size": (1, 100), "limit": (1, 100), "offset": (0, 1000000)}
    if key in bounds and type(value) is int and bounds[key][0] <= value <= bounds[key][1]:
        return
    raise ValueError("Nonpublishable field-specific transcript value")


def write_report(report: dict) -> Path:
    """Write the one public artifact; credentials/raw results are never accepted."""
    validate_report(report)
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = REPORT_PATH.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, REPORT_PATH)
    return REPORT_PATH
