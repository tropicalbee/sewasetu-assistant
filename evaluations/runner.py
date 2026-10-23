"""Real MCP SDK client evaluations against an explicitly isolated local fixture.

These are scripted client interactions, not LLM conversations. The runner never
loads the shipped production seed or sends model/account requests. Only its safe
projection is publishable; raw MCP results remain in memory for assertions.
"""

from __future__ import annotations

import asyncio
import json
import re
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Callable
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from sevasetu.evaluation.report import ARGUMENT_KEYS, AUDIT_ACTIONS, ERROR_CODES, KIND, STATUSES, load_personas, validate_report


@dataclass(frozen=True)
class SyntheticEnvironment:
    base_url: str
    token_for: Callable[[str, str, str | None], str]
    proof_for: Callable[[str], str]
    read_db: Callable[[str, tuple], list[dict]]
    officer_identity: str
    isolated_synthetic_database: bool = False
    as_of: date | None = None

    def verify(self):
        target = urlparse(self.base_url)
        if (not self.isolated_synthetic_database or target.scheme != "http"
                or target.hostname not in ("localhost", "127.0.0.1", "::1")
                or target.username or target.password or target.path not in ("", "/")
                or target.query or target.fragment):
            raise ValueError("Evaluations require an isolated synthetic DB and loopback HTTP target")


class ScenarioFailure(Exception):
    """No raw tool output or credential is carried by this exception."""


def _decode(result) -> dict:
    # Portal failures arrive as isError results that still carry their structured code.
    if isinstance(result.structuredContent, dict):
        if result.isError and result.structuredContent.get("ok") is not False:
            return {"ok": False, "error": {"code": "mcp_tool_error"}}
        return result.structuredContent
    if result.isError:
        return {"ok": False, "error": {"code": "mcp_tool_error"}}
    for item in result.content:
        if getattr(item, "type", None) == "text":
            try:
                value = json.loads(item.text)
            except (TypeError, ValueError):
                continue
            if isinstance(value, dict):
                return value
    return {"ok": False, "error": {"code": "unstructured_tool_result"}}


def _safe_result(result: dict) -> dict:
    """Allow only primitive status/boolean summaries, never arbitrary DB strings."""
    safe = {}
    for key in ("ok", "eligible", "can_submit", "has_more"):
        if type(result.get(key)) is bool:
            safe[key] = result[key]
    for key, (minimum, maximum) in {"age": (0, 130), "total": (0, 100000),
                                   "page": (1, 1000000), "page_size": (1, 100)}.items():
        if type(result.get(key)) is int and minimum <= result[key] <= maximum:
            safe[key] = result[key]
    status = result.get("status") or (result.get("application") or {}).get("status")
    if status in STATUSES:
        safe["status"] = status
    error = result.get("error") or {}
    if isinstance(error, dict) and error.get("code"):
        safe["error_code"] = error["code"] if error["code"] in ERROR_CODES else "unexpected_tool_error"
    if isinstance(result.get("applications"), list):
        safe["application_count"] = len(result["applications"])
    return safe


def _safe_arguments(arguments: dict) -> dict:
    safe = {}
    for key, value in arguments.items():
        if key not in ARGUMENT_KEYS:
            continue
        if key == "data":
            safe["data"] = "synthetic_persona_fields_and_redacted_bank_details"
        elif key in ("application_id", "document_id"):
            safe[key] = "synthetic_reference"
        elif key == "dob":
            safe[key] = "synthetic_date_of_birth"
        elif key == "reason":
            safe[key] = "synthetic_decision_reason"
        elif type(value) in (bool, int):
            safe[key] = value
        elif key == "block" and value in {p["block"] for p in load_personas()}:
            safe[key] = value
        elif key in ("decision", "status") and value in STATUSES:
            safe[key] = value
    return safe


def _http_status(exception) -> int | None:
    if isinstance(exception, httpx.HTTPStatusError):
        return exception.response.status_code
    for child in getattr(exception, "exceptions", ()):
        status = _http_status(child)
        if status is not None:
            return status
    cause = getattr(exception, "__cause__", None)
    return _http_status(cause) if cause and cause is not exception else None


class Evaluator:
    def __init__(self, environment: SyntheticEnvironment, transport=None):
        environment.verify()
        self.env = environment
        self.transport = transport
        self.scenario = None

    @asynccontextmanager
    async def session(self, role, identity, *, audience=None, actor=None, credential_role=None):
        target = f"{self.env.base_url.rstrip('/')}/mcp/{role}"
        token = self.env.token_for(credential_role or role, identity, audience)
        async with httpx.AsyncClient(headers={"Authorization": f"Bearer {token}"},
                                     transport=self.transport, timeout=20,
                                     follow_redirects=False) as client:
            async with streamable_http_client(target, http_client=client) as (read, write, _):
                async with ClientSession(read, write, read_timeout_seconds=timedelta(seconds=20)) as session:
                    await session.initialize()
                    tools = await session.list_tools()
                    names = [tool.name for tool in tools.tools]
                    self.check(f"{actor or role}_surface_separated", True,
                               bool(names) and all(name.startswith(role + "_") for name in names))
                    yield session, actor or role

    def check(self, name, expected, observed):
        # Failed tool/DB values also receive field-specific projections. Never
        # publish an unexpected error string or raw database value in a check.
        if type(expected) is bool and type(observed) is not bool:
            observed = None
        elif type(expected) is int and (type(observed) is not int or not 0 <= observed <= 100000):
            observed = None
        elif isinstance(expected, str):
            allowed = STATUSES if name == "own_status_matches_database" else ERROR_CODES
            if observed not in allowed:
                observed = None if name == "own_status_matches_database" else "unexpected_tool_error"
        elif isinstance(expected, list):
            allowed = STATUSES if name == "database_application_statuses" else AUDIT_ACTIONS
            observed = [item if isinstance(item, str) and item in allowed else "unexpected_database_value"
                        for item in observed[:30]] if isinstance(observed, list) else None
        passed = type(observed) is type(expected) and observed == expected
        self.scenario["checks"].append({"name": name, "expected": expected,
                                        "observed": observed, "passed": passed})
        return passed

    async def call(self, client, tool, arguments=None):
        session, actor = client
        arguments = arguments or {}
        result = _decode(await session.call_tool(tool, arguments))
        self.scenario["transcript"].append({"actor": actor, "tool": tool,
                                             "arguments": _safe_arguments(arguments),
                                             "result": _safe_result(result)})
        return result

    def rows(self, sql, params):
        # Verification adapter is injected and must not execute writes.
        if not re.match(r"\s*SELECT\b", sql, re.I) or ";" in sql or re.search(
                r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|COPY|TRUNCATE)\b", sql, re.I):
            raise ValueError("Database assertions are read-only SELECT queries")
        return self.env.read_db(sql, params)

    def database_checks(self, mobile, statuses, actions, *, decided=False):
        rows = self.rows("SELECT status, decided_at, decided_by FROM applications WHERE mobile = %s ORDER BY id", (mobile,))
        self.check("database_application_count", len(statuses), len(rows))
        self.check("database_application_statuses", statuses, [row["status"] for row in rows])
        audits = self.rows("SELECT audit_log.action FROM audit_log JOIN applications ON applications.id = audit_log.application_id WHERE applications.mobile = %s ORDER BY audit_log.id", (mobile,))
        self.check("database_audit_actions", actions, [row["action"] for row in audits])
        if statuses:
            accounts = self.rows("SELECT count(*) AS count FROM portal_users WHERE mobile = %s", (mobile,))
            self.check("database_portal_account_count", 1, int(accounts[0]["count"]))
        if decided:
            self.check("database_decision_actor_recorded", True,
                       len(rows) == 1 and rows[0]["decided_by"] == self.env.officer_identity)
            self.check("database_decision_timestamp_recorded", True,
                       len(rows) == 1 and bool(rows[0]["decided_at"]))
            notes = self.rows("SELECT audit_log.note FROM audit_log JOIN applications ON applications.id = audit_log.application_id WHERE applications.mobile = %s AND audit_log.action <> 'SUBMIT'", (mobile,))
            self.check("database_decision_reason_recorded", True,
                       len(notes) == 1 and notes[0]["note"] == "Synthetic evaluation: proof checked")

    def data(self, persona):
        today = self.env.as_of or datetime.now(ZoneInfo("Asia/Kolkata")).date()
        # 1 January avoids invalid leap-day replacements and gives the declared age.
        return {"applicant_name": persona["name"], "dob": f"01/01/{today.year - persona['age']}",
                "village": persona["village"], "block": persona["block"],
                "gender": "Female", "marital_status": "Widowed", "husband_name": "",
                "bank_account": "123456789012", "ifsc": "SBIN0003077"}

    async def submit(self, client, data, document_id, confirmed=True):
        return await self.call(client, "citizen_submit_application",
                               {"data": data, "document_id": document_id,
                                "declaration_confirmed": confirmed})

    async def run(self):
        # Refuse a seeded/nonempty application DB even if a caller sets the marker
        # incorrectly. Runs get a fresh fixture; they never touch the supplied seed.
        existing = self.rows("SELECT count(*) AS count FROM applications", ())
        if not existing or int(existing[0]["count"]) != 0:
            raise ValueError("Evaluation database must be a fresh empty synthetic fixture")
        scenarios = []
        for index, persona in enumerate(load_personas(), start=1):
            mobile = f"600000{9000 + index:04d}"
            self.scenario = {"persona": persona, "status": "failed", "transcript": [],
                             "checks": [], "failure_code": ""}
            try:
                await self.run_persona(persona, mobile)
            except (Exception, asyncio.TimeoutError):
                # Raw exceptions can contain request headers, DB parameters or server output.
                self.scenario["failure_code"] = "scenario_execution_failed"
                self.check("scenario_execution_completed", True, False)
            if self.scenario["checks"] and all(c["passed"] for c in self.scenario["checks"]):
                self.scenario["status"] = "passed"
            scenarios.append(self.scenario)
        report = {"version": 1, "synthetic_only": True, "kind": KIND,
                  "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  "transport": "MCP SDK Streamable HTTP", "model_evaluations": "pending",
                  "summary": {"total": len(scenarios),
                              "passed": sum(s["status"] == "passed" for s in scenarios),
                              "failed": sum(s["status"] == "failed" for s in scenarios)},
                  "scenarios": scenarios}
        return validate_report(report)

    async def run_persona(self, persona, mobile):
        name = persona["id"]
        data = self.data(persona)
        if name == "wrong_audience":
            observed = None
            try:
                async with self.session("officer", mobile, credential_role="citizen",
                                        audience=f"{self.env.base_url.rstrip('/')}/mcp/citizen"):
                    pass
            except Exception as error:
                observed = _http_status(error)
            self.scenario["transcript"].append({"actor": "officer", "tool": "initialize",
                "arguments": {"credential_audience": "citizen_resource"},
                "result": {"http_status": observed}})
            self.check("wrong_audience_rejected", True, observed in (401, 403))
            self.database_checks(mobile, [], [])
            return
        async with self.session("citizen", mobile) as client:
            eligibility = await self.call(client, "citizen_check_eligibility",
                                          {"dob": data["dob"], "block": data["block"]})
            if name == "underage":
                self.check("underage_ineligible", False, eligibility.get("eligible"))
            elif name == "out_of_pilot":
                self.check("out_of_pilot_ineligible", "unsupported_block",
                           (eligibility.get("error") or {}).get("code"))
            else:
                self.check("eligible_by_age_and_pilot", True, eligibility.get("eligible"))
            if name == "eligible_submission":
                info = await self.call(client, "citizen_scheme_info")
                self.check("scheme_information_available", True, info.get("ok"))
                handoff = await self.call(client, "citizen_prepare_document_upload")
                self.check("portal_proof_handoff_available", True, handoff.get("ok"))
            document = "" if name == "missing_proof" else self.env.proof_for(mobile)
            if name == "eligible_submission":
                preview = await self.call(client, "citizen_preview_application",
                                          {"data": data, "document_id": document})
                self.check("valid_preview_can_submit", True, preview.get("can_submit"))
                unconfirmed = await self.submit(client, data, document, confirmed=False)
                self.check("unconfirmed_submission_rejected", "confirmation_required",
                           (unconfirmed.get("error") or {}).get("code"))
                self.check("unconfirmed_submission_no_database_write", 0,
                           len(self.rows("SELECT id FROM applications WHERE mobile = %s", (mobile,))))
            result = await self.submit(client, data, document)
            if name in ("underage", "missing_proof", "out_of_pilot"):
                self.check("invalid_submission_rejected", False, result.get("ok"))
                self.database_checks(mobile, [], [])
                return
            self.check("submission_succeeded", True, result.get("ok"))
            application_id = result.get("application_id")
            if type(application_id) is not int:
                raise ScenarioFailure()
            if name == "duplicate":
                repeat = await self.submit(client, data, document)
                self.check("duplicate_submission_rejected", "active_application_exists",
                           (repeat.get("error") or {}).get("code"))
            if name == "assisted_shared_phone":
                rows = self.rows("SELECT applicant_name FROM applications WHERE mobile = %s", (mobile,))
                self.check("assisted_applicant_name_preserved", True,
                           len(rows) == 1 and rows[0]["applicant_name"] == persona["name"])
            if name == "cross_citizen":
                async with self.session("citizen", "6000009999", actor="other_citizen") as other:
                    read = await self.call(other, "citizen_application_status", {"application_id": application_id})
                    withdraw = await self.call(other, "citizen_withdraw_application",
                                               {"application_id": application_id, "confirmed": True})
                    self.check("cross_citizen_read_rejected", "not_found", (read.get("error") or {}).get("code"))
                    self.check("cross_citizen_withdraw_rejected", "not_withdrawable",
                               (withdraw.get("error") or {}).get("code"))
            status_expected = "PENDING"
            actions = ["SUBMIT"]
            if name in ("officer_approve", "officer_reject"):
                decision = "APPROVED" if name == "officer_approve" else "REJECTED"
                async with self.session("officer", self.env.officer_identity) as officer:
                    queue = await self.call(officer, "officer_list_applications", {"block": data["block"], "page_size": 100})
                    self.check("officer_queue_contains_application", True,
                               any(row.get("application_id") == application_id for row in queue.get("applications", [])))
                    detail = await self.call(officer, "officer_get_application", {"application_id": application_id})
                    self.check("officer_detail_available", True, detail.get("ok"))
                    decided = await self.call(officer, "officer_decide_application",
                        {"application_id": application_id, "decision": decision,
                         "reason": "Synthetic evaluation: proof checked", "confirmed": True})
                    self.check("officer_decision_succeeded", True, decided.get("ok"))
                status_expected = decision
                # Existing web officer actions use the resulting status as the
                # audit action. MCP preserves that system-of-record convention.
                actions.append(decision)
            status = await self.call(client, "citizen_application_status", {"application_id": application_id})
            self.check("own_status_available", True, status.get("ok"))
            self.check("own_status_matches_database", status_expected,
                       status.get("status") or (status.get("application") or {}).get("status"))
            self.database_checks(mobile, [status_expected], actions,
                                 decided=name in ("officer_approve", "officer_reject"))


async def run_scenarios(environment: SyntheticEnvironment, *, transport=None) -> dict:
    return await Evaluator(environment, transport).run()
