"""Public dashboard for validated, synthetic evaluation reports (ui_spec.md section 6).

Both reports are validated on every request; an absent or invalid report is
shown as not run and nothing from an invalid file reaches the page.
"""

import json

from flask import Blueprint, render_template

from sevasetu.evaluation import model_report, report as reporting

eval_dashboard = Blueprint("eval_dashboard", __name__)

FAILURE_TEXT = {"run_did_not_complete": "Run did not complete",
                "timeout": "Run did not complete: the 10-minute limit was reached",
                "sign_in_failed": "Run did not complete: sign-in failed",
                "persona_message_limit": "Stopped at the 12-message limit"}
SPEAKERS = {"persona": "Person", "assistant": "Assistant", "tool_call": "Tool call", "tool_result": "Tool result"}


INVALID = (OSError, ValueError, TypeError, KeyError, RecursionError)
# The page is public; each report file is validated once per version (path, mtime, size).
_validated = {}


@eval_dashboard.route("/eval-dashboard")
def dashboard():
    report, unavailable = _cached("scripted", reporting.REPORT_PATH, _load_scripted)
    model, model_unavailable = _cached("model", model_report.MODEL_REPORT_PATH, _load_model)
    return render_template("eval_dashboard.html", report=report, personas=reporting.load_personas(),
                           unavailable=unavailable, model=_model_view(model) if model else None,
                           model_unavailable=model_unavailable)


def _cached(name, path, load):
    """(report or None, whether a file was present but invalid)."""
    try:
        stat = path.stat()
    except FileNotFoundError:
        return None, False
    except OSError:
        return None, True
    version = (str(path), stat.st_mtime_ns, stat.st_size)
    if name not in _validated or _validated[name][0] != version:
        _validated[name] = (version, load(path))
    return _validated[name][1]


def _load_scripted(path):
    try:
        if path.stat().st_size > 512_000:
            raise ValueError("Evaluation report is too large")
        validated = reporting.validate_report(json.loads(path.read_text(encoding="utf-8")))
        return (validated if validated["scenarios"] else None), False
    except FileNotFoundError:
        return None, False
    except INVALID:
        return None, True


def _load_model(path):
    try:
        return model_report.load_model_report(path), False
    except INVALID:
        return None, True


def pass_rate(passed, total):
    if not total:
        return "No runs recorded"
    return "%d of %d runs passed (%d%%)" % (passed, total, round(100 * passed / total))


def _value(value):
    if value is None:
        return "not observed"
    if type(value) is bool:
        return "yes" if value else "no"
    return str(value)


def _turn(turn):
    if turn["actor"] in ("persona", "assistant"):
        text = turn["text"]
    elif turn["actor"] == "tool_call":
        arguments = ", ".join("%s: %s" % (key, _value(value)) for key, value in turn["arguments"].items())
        text = turn["tool"] + (" (" + arguments + ")" if arguments else "")
    elif turn["ok"]:
        text = turn["tool"] + ": ok"
    elif turn["error_code"]:
        text = "%s: refused (%s)" % (turn["tool"], turn["error_code"])
    else:
        text = turn["tool"] + ": refused"
    return {"kind": turn["actor"], "speaker": SPEAKERS[turn["actor"]], "text": text}


def _model_view(report):
    """Display rows for a validated model report; personas come from the checked-in cards."""
    personas = model_report.model_personas()
    by_persona = {}
    for run in sorted(report["runs"], key=lambda run: run["run"]):
        by_persona.setdefault(run["persona_id"], []).append(run)
    runs, people = [], []
    for persona_id, persona in personas.items():
        results = []
        for run in by_persona.get(persona_id, []):
            anchor = "run-%s-%d" % (persona_id, run["run"])
            passed = run["status"] == "passed"
            results.append({"anchor": anchor, "run": run["run"], "passed": passed})
            runs.append({"anchor": anchor, "persona": persona, "run": run["run"], "passed": passed,
                         "reason": FAILURE_TEXT.get(run["failure_code"], ""),
                         "turns": [_turn(turn) for turn in run["turns"]],
                         "checks": [{"label": check["name"].replace("_", " "), "expected": _value(check["expected"]),
                                     "observed": _value(check["observed"]), "passed": check["passed"]}
                                    for check in run["checks"]]})
        people.append({"persona": persona, "results": results})
    summary = report["summary"]
    return {"report": report, "date": report["generated_at"][:10], "people": people, "runs": runs,
            "pass_rate": pass_rate(summary["passed"], summary["runs"]),
            "coverage": "%d of %d people" % (len(by_persona), len(personas))}
