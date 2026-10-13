"""Public dashboard for validated, synthetic, scripted evaluation artifacts."""

import json

from flask import Blueprint, render_template

from sevasetu.evaluation import report as reporting

eval_dashboard = Blueprint("eval_dashboard", __name__)


@eval_dashboard.route("/eval-dashboard")
def dashboard():
    report = None
    unavailable = False
    try:
        if reporting.REPORT_PATH.stat().st_size > 512_000:
            raise ValueError("Evaluation report is too large")
        candidate = json.loads(reporting.REPORT_PATH.read_text(encoding="utf-8"))
        validated = reporting.validate_report(candidate)
        report = validated if validated["scenarios"] else None
    except FileNotFoundError:
        pass
    except (OSError, ValueError, TypeError, KeyError):
        unavailable = True
    return render_template("eval_dashboard.html", report=report,
                           personas=reporting.load_personas(), unavailable=unavailable)
