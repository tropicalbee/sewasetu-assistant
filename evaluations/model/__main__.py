"""Run model-conversation evaluations against the local stack (spends model credit).

    python -m evaluations.model --model <id> --persona P1 --runs 1 --approve-model-spend

Run from the repository root with PYTHONPATH=src. Needs SEWASETU_EVAL_DATABASE_URL
(a sewasetu_eval_* PostgreSQL database behind the local stack, read only here) and,
for officer personas, SEWASETU_EVAL_OFFICER_USERNAME and SEWASETU_EVAL_OFFICER_PASSWORD.
The stack must run with SMS_SIMULATED=true.
Writes the validated report to the model report path and prints the run cost.
"""

import argparse
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from evaluations.model.safety import require_loopback_url
from sevasetu.evaluation.model_report import MODEL_REPORT_PATH, model_personas


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m evaluations.model", description=__doc__.splitlines()[0])
    parser.add_argument("--model", required=True, help="Model id for both the assistant and the persona")
    parser.add_argument("--persona", action="append", choices=sorted(model_personas()),
                        help="Persona id; repeat for several. Default: every model persona")
    parser.add_argument("--runs", type=int, default=3, choices=range(1, 11), metavar="1-10")
    parser.add_argument("--max-turns", type=int, default=10, choices=range(1, 51), metavar="1-50")
    parser.add_argument("--base-url", default="http://localhost:8000",
                        help="Exactly the stack's PUBLIC_BASE_URL (the OAuth issuer)")
    parser.add_argument("--sms-gateway-url", default="http://127.0.0.1:8025",
                        help="Loopback address of the simulated gateway, for the SMS check")
    parser.add_argument("--output", type=Path, default=MODEL_REPORT_PATH)
    parser.add_argument("--approve-model-spend", action="store_true",
                        help="Required: confirms the owner approved model spend for this run")
    return parser


def main(argv=None) -> int:
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as exit_:
        return int(exit_.code or 0)
    if not args.approve_model_spend:
        print("Refusing to run: pass --approve-model-spend once the owner has approved the spend.", file=sys.stderr)
        return 2
    try:
        require_loopback_url(args.base_url)
        require_loopback_url(args.sms_gateway_url)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2
    return run(args)


def run(args) -> int:
    import httpx

    from evaluations.model.claude_code import ClaudeCodeAssistant, ClaudeCodePersona, client_version
    from evaluations.model.runner import Harness, build_report, proof_uploader
    from evaluations.model.signin import revoke, sign_in
    from sevasetu.evaluation.model_report import write_model_report

    dsn = os.environ.get("SEWASETU_EVAL_DATABASE_URL")
    if not dsn:
        print("Set SEWASETU_EVAL_DATABASE_URL to the sewasetu_eval_* database.", file=sys.stderr)
        return 2
    personas = model_personas()
    cards = [personas[name] for name in (args.persona or sorted(personas))]

    def signed_in(card, mobile):
        # A fresh client per sign-in is a fresh browser: no cookies carry over.
        with httpx.Client(base_url=args.base_url, timeout=20) as browser:
            if mobile is None:
                return sign_in(browser, "officer", username=os.environ.get("SEWASETU_EVAL_OFFICER_USERNAME", ""),
                               password=os.environ.get("SEWASETU_EVAL_OFFICER_PASSWORD", ""))
            return sign_in(browser, "citizen", mobile=mobile)

    def signed_out(signed):
        with httpx.Client(base_url=args.base_url, timeout=20) as browser:
            revoke(browser, signed)

    def issuer():
        with httpx.Client(base_url=args.base_url, timeout=20) as client:
            response = client.get("/.well-known/oauth-authorization-server")
            response.raise_for_status()
            return response.json()["issuer"]

    with httpx.Client(timeout=20) as uploads, httpx.Client(base_url=args.sms_gateway_url, timeout=5) as gateway:
        harness = Harness(base_url=args.base_url, issuer=issuer, read_db=postgres_reader(dsn),
                          write_db=postgres_writer(dsn),
                          sign_in=signed_in, sign_out=signed_out,
                          assistant=ClaudeCodeAssistant(args.base_url, args.model, args.max_turns),
                          persona=ClaudeCodePersona(args.model), upload=proof_uploader(uploads, args.base_url),
                          read_sms=sms_reader(gateway))
        runs = harness.run_suite(cards, args.runs)
    report = build_report(runs, model=args.model, client_version=client_version(), commit=commit(),
                          max_turns_per_reply=args.max_turns, runs_per_persona=args.runs)
    path = write_model_report(report, args.output)
    print("%d of %d runs passed; model cost USD %.4f; report %s"
          % (report["summary"]["passed"], report["summary"]["runs"], harness.cost_usd, path))
    return 0


def postgres_reader(dsn):
    """Read-only SELECTs on the evaluation database."""
    import psycopg2
    import psycopg2.extras

    def read_db(sql, params):
        if not re.match(r"\s*SELECT\b", sql, re.I) or ";" in sql:
            raise ValueError("Evaluation checks are read-only SELECT queries")
        connection = psycopg2.connect(dsn)
        try:
            connection.set_session(readonly=True)
            with connection.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cursor:
                cursor.execute(sql, params)
                return [dict(row) for row in cursor.fetchall()]
        finally:
            connection.close()

    return read_db


def postgres_writer(dsn):
    """Fixture inserts only, in one transaction; nothing is updated or deleted."""
    import psycopg2

    def write_db(statements):
        for sql, _ in statements:
            if not re.match(r"INSERT INTO (applications|audit_log) ", sql) or ";" in sql:
                raise ValueError("Fixtures only insert applications and audit rows")
        connection = psycopg2.connect(dsn)
        try:
            with connection, connection.cursor() as cursor:
                for sql, params in statements:
                    cursor.execute(sql, params)
        finally:
            connection.close()

    return write_db


def sms_reader(gateway, wait=time.sleep, attempts=6):
    """Texts sent to a mobile; waits while the simulator still has messages in transit (1-4 s)."""
    def read_sms(mobile):
        try:
            for attempt in range(attempts):
                response = gateway.get("/api/messages", params={"to": mobile})
                response.raise_for_status()
                messages = [m for m in response.json()["messages"] if m.get("to") == mobile]
                if all(m.get("text") for m in messages) or attempt == attempts - 1:
                    return [m["text"] for m in messages if m.get("text")]
                wait(1)
        except Exception:
            return None
    return read_sms


def commit() -> str:
    done = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=30)
    if done.returncode != 0:
        raise RuntimeError("Could not read the commit")
    return done.stdout.strip()


if __name__ == "__main__":
    raise SystemExit(main())
