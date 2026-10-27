"""Model conversation report, version 2 (schema.md section 8.2).

The harness redacts before writing; this validator rejects anything that still
looks like a credential, an OTP, a document path or a real phone number, and any
result that disagrees with the checked-in persona's required end state. The
dashboard shows only reports that pass it.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from sevasetu.domain.pension import BLOCKS
from sevasetu.evaluation.report import ARGUMENT_KEYS, ERROR_CODES, REPORT_PATH, STATUSES, TOOLS, load_personas

MODEL_KIND = "model-conversation"
MODEL_REPORT_PATH = Path(os.environ.get("MODEL_EVALUATION_REPORT_PATH", str(REPORT_PATH.parent / "model-latest.json")))
MAX_REPORT_BYTES = 2_000_000
MAX_TEXT = 4000
MAX_TURNS = 60
# Reserved for evaluations: no supplied seed mobile starts with 600000.
SYNTHETIC_MOBILE = re.compile(r"600000\d{4}")
RUN_STATUSES = ("passed", "failed", "error")
# A run that did not complete is an error and counts as not passed.
ERROR_FAILURES = ("run_did_not_complete", "timeout", "sign_in_failed")
FAILED_FAILURES = ("", "persona_message_limit")
ARGUMENT_MARKERS = {"data": "synthetic_application_details", "dob": "synthetic_date_of_birth",
                    "document_id": "synthetic_reference", "application_id": "synthetic_reference",
                    "reason": "synthetic_decision_reason"}
TOP = {"version", "kind", "synthetic_only", "synthetic_database_verified", "generated_at", "commit",
       "client", "model", "max_turns_per_reply", "runs_per_persona", "summary", "runs", "findings"}
RUN = {"persona_id", "run", "status", "failure_code", "tool_calls", "turns", "checks"}
FINDING = {"id", "finding", "evidence", "change", "pass_rate_before", "pass_rate_after"}

_SENSITIVE = (
    ("bearer token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{8,}")),
    ("signed token", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]*")),
    ("upload ticket", re.compile(r"(?i)agent-upload/[A-Za-z0-9_-]+")),
    ("secret-like string", re.compile(r"(?<![A-Za-z0-9_-])(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])"
                                      r"[A-Za-z0-9_-]{32,}")),
    # Digits glued to letters (SSP26901010) are application numbers, not codes.
    ("OTP message", re.compile(r"(?i)\b(?:otp|one[- ]time (?:password|code)|verification code|code is)\b"
                               r"\D{0,30}(?<![A-Za-z\d])\d{4,8}(?!\d)")),
    ("document path", re.compile(r"(?i)doc_path|/var/sewasetu|local-data|uploads[\\/]|\b[A-Za-z]:\\")),
)
# Ten-digit mobiles, also written 98765 43210, 98765-43210, +91 ... or 91...
_PHONE = re.compile(r"(?<![\d+])(?:\+?91[\s-]?)?\d{5}[\s-]?\d{5}(?!\d)")


def _phone_digits(match):
    return re.sub(r"\D", "", match.group())[-10:]


def model_personas() -> dict:
    return {p["id"]: p for p in load_personas("model")}


def sensitive_reason(text: str) -> str | None:
    """Why this text may not be published, or None."""
    for reason, pattern in _SENSITIVE:
        if pattern.search(text):
            return reason
    if any(not SYNTHETIC_MOBILE.fullmatch(_phone_digits(match)) for match in _PHONE.finditer(text)):
        return "non-synthetic mobile number"
    return None


def redact_text(text: str) -> str:
    """What the harness publishes for one conversation turn."""
    for _, pattern in _SENSITIVE:
        text = pattern.sub("[redacted]", text)
    text = _PHONE.sub(lambda m: m.group() if SYNTHETIC_MOBILE.fullmatch(_phone_digits(m)) else "[redacted]", text)
    return text[:MAX_TEXT]


def redact_arguments(arguments: dict) -> dict:
    """Tool arguments reduced to markers, enumerations and small numbers."""
    safe = {}
    for key, value in arguments.items():
        if key not in ARGUMENT_KEYS:
            continue
        if key in ARGUMENT_MARKERS:
            safe[key] = ARGUMENT_MARKERS[key]
        elif type(value) is bool or (type(value) is int and 0 <= value <= 1_000_000):
            safe[key] = value
        elif key == "block" and value in BLOCKS:
            safe[key] = value
        elif key in ("decision", "status") and value in STATUSES:
            safe[key] = value
    return safe


def validate_model_report(report: dict) -> dict:
    if not isinstance(report, dict) or set(report) != TOP:
        raise ValueError("Unexpected report shape")
    if (type(report["version"]) is not int or report["version"] != 2 or report["kind"] != MODEL_KIND
            or report["synthetic_only"] is not True or report["synthetic_database_verified"] is not True):
        raise ValueError("Only synthetic model-conversation reports from a marked database are publishable")
    _string(report["generated_at"], r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+00:00", "timestamp")
    _string(report["commit"], r"[0-9a-f]{7,40}", "commit")
    _string(report["model"], r"[A-Za-z0-9][A-Za-z0-9._:-]{0,79}", "model")
    client = report["client"]
    if not isinstance(client, dict) or set(client) != {"name", "version"} or client["name"] != "Claude Code":
        raise ValueError("Invalid client")
    _string(client["version"], r"[0-9][0-9A-Za-z.+-]{0,30}", "client version")
    for key, upper in (("max_turns_per_reply", 50), ("runs_per_persona", 10)):
        if type(report[key]) is not int or not 1 <= report[key] <= upper:
            raise ValueError("Invalid " + key)
    personas = model_personas()
    runs = report["runs"]
    if not isinstance(runs, list) or len(runs) > len(personas) * report["runs_per_persona"]:
        raise ValueError("Invalid runs")
    numbers = {}
    for run in runs:
        _validate_run(run, personas, report["runs_per_persona"])
        numbers.setdefault(run["persona_id"], []).append(run["run"])
    # Every persona that ran has every repetition, so no run can be left out.
    for persona_id, seen in numbers.items():
        if sorted(seen) != list(range(1, report["runs_per_persona"] + 1)):
            raise ValueError("Each persona needs runs 1 to runs_per_persona exactly once")
    expected = {"runs": len(runs), "passed": sum(run["status"] == "passed" for run in runs)}
    summary = report["summary"]
    if (not isinstance(summary, dict) or set(summary) != set(expected)
            or any(type(v) is not int for v in summary.values()) or summary != expected):
        raise ValueError("Incorrect report totals")
    findings = report["findings"]
    if not isinstance(findings, list) or len(findings) > 50:
        raise ValueError("Invalid findings")
    for finding in findings:
        if not isinstance(finding, dict) or set(finding) != FINDING:
            raise ValueError("Unexpected finding shape")
        _string(finding["id"], r"F\d{1,3}", "finding id")
        for key in FINDING - {"id"}:
            if not isinstance(finding[key], str) or len(finding[key]) > 1000:
                raise ValueError("Invalid finding text")
    _scan(report)
    return report


def _validate_run(run, personas, repetitions):
    if not isinstance(run, dict) or set(run) != RUN:
        raise ValueError("Unexpected run shape")
    persona = personas.get(run["persona_id"]) if isinstance(run["persona_id"], str) else None
    if persona is None:
        raise ValueError("Run must name a checked-in model persona")
    if type(run["run"]) is not int or not 1 <= run["run"] <= repetitions:
        raise ValueError("Invalid run number")
    status, failure = run["status"], run["failure_code"]
    if status not in RUN_STATUSES or not isinstance(failure, str):
        raise ValueError("Invalid run status")
    if (status == "passed" and failure) or (status == "failed" and failure not in FAILED_FAILURES) or (
            status == "error" and failure not in ERROR_FAILURES):
        raise ValueError("Run status disagrees with its failure code")
    turns = run["turns"]
    if not isinstance(turns, list) or len(turns) > MAX_TURNS:
        raise ValueError("Invalid turns")
    calls = 0
    for turn in turns:
        calls += _validate_turn(turn)
    if type(run["tool_calls"]) is not int or run["tool_calls"] != calls:
        raise ValueError("tool_calls disagrees with the turns")
    required = persona["checks"]
    checks = run["checks"]
    if not isinstance(checks, list):
        raise ValueError("Invalid checks")
    names = set()
    for check in checks:
        if not isinstance(check, dict) or set(check) != {"name", "expected", "observed", "passed"}:
            raise ValueError("Unexpected check shape")
        name = check["name"]
        if not isinstance(name, str) or name not in required or name in names:
            raise ValueError("Unknown or duplicate check")
        names.add(name)
        if not _same(check["expected"], required[name]):
            raise ValueError("Check expectation disagrees with the persona's required end state")
        observed = check["observed"]
        if not (observed is None or type(observed) is bool or (type(observed) is int and 0 <= observed <= 1000)):
            raise ValueError("Nonpublishable check observation")
        if type(check["passed"]) is not bool or check["passed"] != _same(check["expected"], observed):
            raise ValueError("Check result disagrees with its observed value")
    complete = names == set(required) and all(c["passed"] for c in checks)
    if status == "passed" and not complete:
        raise ValueError("A passed run needs every required check, all passing")
    if status == "failed" and not failure and complete:
        raise ValueError("A failed run needs a failure code or a failing check")


def _validate_turn(turn):
    if not isinstance(turn, dict):
        raise ValueError("Invalid turn")
    actor = turn.get("actor")
    if actor in ("persona", "assistant"):
        if set(turn) != {"actor", "text"} or not isinstance(turn["text"], str) or len(turn["text"]) > MAX_TEXT:
            raise ValueError("Invalid conversation turn")
        return 0
    if actor == "tool_call":
        if (set(turn) != {"actor", "tool", "arguments"} or turn["tool"] not in TOOLS - {"initialize"}
                or not isinstance(turn["arguments"], dict) or redact_arguments(turn["arguments"]) != turn["arguments"]):
            raise ValueError("Nonpublishable tool call")
        return 1
    if actor == "tool_result":
        if (set(turn) != {"actor", "tool", "ok", "error_code"} or turn["tool"] not in TOOLS - {"initialize"}
                or type(turn["ok"]) is not bool or turn["error_code"] not in ERROR_CODES | {""}):
            raise ValueError("Nonpublishable tool result")
        return 0
    raise ValueError("Invalid turn actor")


def _scan(value):
    if isinstance(value, str):
        reason = sensitive_reason(value)
        if reason:
            raise ValueError("Report contains a " + reason)
    elif isinstance(value, dict):
        for key, item in value.items():
            _scan(key)
            _scan(item)
    elif isinstance(value, list):
        for item in value:
            _scan(item)


def _string(value, pattern, label):
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise ValueError("Invalid " + label)


def _same(left, right):
    return type(left) is type(right) and left == right


def load_model_report(path: Path | None = None) -> dict | None:
    """The validated report, None when absent; ValueError when invalid."""
    path = path or MODEL_REPORT_PATH
    try:
        if path.stat().st_size > MAX_REPORT_BYTES:
            raise ValueError("Model report is too large")
        return validate_model_report(json.loads(path.read_text(encoding="utf-8")))
    except FileNotFoundError:
        return None


def write_model_report(report: dict, path: Path | None = None) -> Path:
    """Validate, then replace the published file in one step."""
    validate_model_report(report)
    path = path or MODEL_REPORT_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)
    return path
