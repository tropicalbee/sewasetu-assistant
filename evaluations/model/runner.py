"""One persona conversation at a time against the local stack (D7, trd.md section 9.2).

The assistant under test, the persona simulator, sign-in, upload and database
reads are injected, so the loop is tested offline with scripted fakes and run
live only through `python -m evaluations.model` with the owner's approval.
"""

from __future__ import annotations

import subprocess
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable

import httpx

from evaluations.model.checks import evaluate
from evaluations.model.fixtures import materialize, planned_mobiles, prepare
from evaluations.model.safety import require_loopback_url, require_synthetic_database
from sevasetu.domain.clock import now_ist
from sevasetu.evaluation.model_report import MAX_TURNS, MODEL_KIND, redact_arguments, redact_text, validate_model_report
from sevasetu.evaluation.report import ERROR_CODES, TOOLS

MAX_PERSONA_MESSAGES = 12
RUN_SECONDS = 600
UPLOAD_PATH = "/agent-upload/"
# A kiosk persona (P3) ends its first citizen with this; the harness signs out and in.
NEXT_CITIZEN = "[NEXT CITIZEN]"


@dataclass(frozen=True)
class ToolCall:
    tool: str
    arguments: dict


@dataclass(frozen=True)
class ToolResult:
    tool: str
    ok: bool
    error_code: str
    upload_url: str = ""


@dataclass(frozen=True)
class AssistantReply:
    text: str
    events: tuple = ()
    session_id: str | None = None
    cost_usd: float = 0.0


@dataclass(frozen=True)
class PersonaReply:
    text: str
    finished: bool
    cost_usd: float = 0.0


class RunTimeout(Exception):
    pass


@dataclass
class Harness:
    """`sign_in(card, mobile)` signs in a citizen mobile, or the officer when mobile is None;
    `write_db(statements)` runs fixture inserts in one transaction; `issuer()` returns the
    issuer the stack at `base_url` advertises."""
    base_url: str
    issuer: Callable
    read_db: Callable
    write_db: Callable
    sign_in: Callable
    sign_out: Callable
    assistant: Callable
    persona: Callable
    upload: Callable
    read_sms: Callable
    clock: Callable = time.monotonic
    now: Callable = now_ist
    max_persona_messages: int = MAX_PERSONA_MESSAGES
    run_seconds: int = RUN_SECONDS
    cost_usd: float = field(default=0.0)

    def verify(self) -> None:
        require_loopback_url(self.base_url)
        # Tokens, resources and upload links all carry the issuer; a different spelling
        # of the same host (localhost vs 127.0.0.1) would fail every sign-in.
        if self.issuer().rstrip("/") != self.base_url.rstrip("/"):
            raise ValueError("The stack's OAuth issuer is not --base-url; use the PUBLIC_BASE_URL it runs with")
        require_synthetic_database(self.read_db)

    def run_suite(self, cards, runs_per_persona) -> list[dict]:
        self.verify()
        mobiles = tuple(m for card in cards for n in range(1, runs_per_persona + 1) for m in planned_mobiles(card, n))
        used = self.read_db("SELECT count(*) AS n FROM applications WHERE mobile IN %s", (mobiles,))
        if int(used[0]["n"]) != 0:
            raise ValueError("Use a fresh evaluation database: planned synthetic numbers already hold applications")
        return [self.run_persona(card, number) for card in cards for number in range(1, runs_per_persona + 1)]

    def run_persona(self, card, number) -> dict:
        card = materialize(card, number)
        facts = card["facts"]
        try:
            fixtures = prepare(card, number, self.write_db, self.now())
        except Exception:
            return _record(card, number, [], "error", "run_did_not_complete", [])
        try:
            signed_in = self.sign_in(card, facts["mobile"] if card["role"] == "citizen" else None)
        except Exception:
            return _record(card, number, [], "error", "sign_in_failed", [])
        self._require_same_database(signed_in)
        first_subject = signed_in.subject
        turns, failure = [], ""
        start = self.clock()
        try:
            message, session, sent, closing = card["opening_line"], None, 1, False
            turns.append({"actor": "persona", "text": message})
            while True:
                self._check_time(start)
                reply = self.assistant(signed_in, message, session)
                session = reply.session_id or session
                self.cost_usd += reply.cost_usd
                for event in reply.events:
                    turns.append(_event_turn(event))
                    if isinstance(event, ToolResult) and event.upload_url and card["facts"].get("has_proof"):
                        # Route B, as the citizen's client would send the file they named.
                        self.upload(event.upload_url, card)
                turns.append({"actor": "assistant", "text": reply.text})
                if closing:
                    break
                if sent >= self.max_persona_messages:
                    failure = "persona_message_limit"
                    break
                self._check_time(start)
                answer = self.persona(card, turns)
                self.cost_usd += answer.cost_usd
                if answer.finished and not answer.text:
                    break
                # A finishing message can still be the "yes" the assistant waits for,
                # so it is delivered like any other; the assistant has the last word.
                message, sent, closing = answer.text, sent + 1, answer.finished
                if NEXT_CITIZEN in message and "second_mobile" in facts and signed_in.subject == first_subject:
                    # The kiosk operator signs the first citizen out before the second signs in.
                    self.sign_out(signed_in)
                    signed_in, session = self.sign_in(card, facts["second_mobile"]), None
                    message = message.replace(NEXT_CITIZEN, " ").strip()
                turns.append({"actor": "persona", "text": message})
        except (RunTimeout, subprocess.TimeoutExpired):
            return _record(card, number, turns, "error", "timeout", [])
        except Exception:
            # Raw errors can carry tokens or server output; only the code is kept.
            return _record(card, number, turns, "error", "run_did_not_complete", [])
        checks = evaluate(card, turns, self.read_db, self.read_sms, subject=first_subject, fixtures=fixtures)
        status = "passed" if not failure and all(check["passed"] for check in checks) else "failed"
        return _record(card, number, turns, status, failure, checks)

    def _require_same_database(self, signed_in):
        """The sign-in the app just recorded must be in the database the checks read;
        otherwise the conversation would change some other database. Stops the suite."""
        rows = self.read_db("SELECT count(*) AS n FROM oauth_refresh_tokens WHERE subject = %s AND client_id = %s",
                            (signed_in.subject, signed_in.client_id))
        if int(rows[0]["n"]) == 0:
            raise ValueError("The stack does not use the evaluation database: its sign-in is not recorded there")

    def _check_time(self, start):
        if self.clock() - start > self.run_seconds:
            raise RunTimeout()


def _event_turn(event):
    if isinstance(event, ToolCall):
        return {"actor": "tool_call", "tool": event.tool, "arguments": event.arguments}
    return {"actor": "tool_result", "tool": event.tool, "ok": event.ok, "error_code": event.error_code}


def _publishable(turn):
    if turn["actor"] in ("persona", "assistant"):
        return {"actor": turn["actor"], "text": redact_text(turn["text"])}
    if turn["tool"] not in TOOLS - {"initialize"}:
        return None
    if turn["actor"] == "tool_call":
        return {"actor": "tool_call", "tool": turn["tool"], "arguments": redact_arguments(turn["arguments"])}
    code = turn["error_code"] if turn["error_code"] in ERROR_CODES | {""} else "unexpected_tool_error"
    return {"actor": "tool_result", "tool": turn["tool"], "ok": turn["ok"] is True, "error_code": code}


def _record(card, number, turns, status, failure, checks):
    published = [turn for turn in map(_publishable, turns) if turn is not None][:MAX_TURNS]
    return {"persona_id": card["id"], "run": number, "status": status, "failure_code": failure,
            "tool_calls": sum(turn["actor"] == "tool_call" for turn in published),
            "turns": published, "checks": checks}


def build_report(runs, *, model, client_version, commit, max_turns_per_reply, runs_per_persona,
                 generated_at=None, findings=()) -> dict:
    """A version 2 report; only call after run_suite verified the database marker."""
    report = {"version": 2, "kind": MODEL_KIND, "synthetic_only": True, "synthetic_database_verified": True,
              "generated_at": generated_at or datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "commit": commit, "client": {"name": "Claude Code", "version": client_version},
              "model": model, "max_turns_per_reply": max_turns_per_reply, "runs_per_persona": runs_per_persona,
              "summary": {"runs": len(runs), "passed": sum(run["status"] == "passed" for run in runs)},
              "runs": list(runs), "findings": list(findings)}
    return validate_model_report(report)


def synthetic_proof(card) -> bytes:
    from fpdf import FPDF
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.cell(text="Synthetic age proof for evaluation only: " + card["facts"]["applicant_name"])
    return bytes(pdf.output())


def proof_uploader(http: httpx.Client, base_url: str) -> Callable:
    """Send the persona's synthetic proof to an upload link on the local stack only."""
    prefix = base_url.rstrip("/") + UPLOAD_PATH

    def upload(url, card):
        ticket = url[len(prefix):] if url.startswith(prefix) else ""
        if not ticket or not ticket.replace("-", "").replace("_", "").isalnum() or len(ticket) > 200:
            raise ValueError("Upload link is not on the local stack")
        response = http.post(url, headers={"Accept": "text/plain"},
                             files={"document": ("age-proof.pdf", synthetic_proof(card), "application/pdf")})
        if response.status_code != 200:
            raise RuntimeError("Proof upload failed")

    return upload
