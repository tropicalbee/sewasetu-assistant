"""Claude Code as the assistant under test and as the persona simulator (D7).

Flags were checked against `claude --help` of Claude Code 2.1.310 on 27 Oct 2026,
except `--max-turns`, which that help text does not list; the first live run
confirms it. Nothing here starts a process unless a live run calls it.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path

from evaluations.model.runner import NEXT_CITIZEN, AssistantReply, PersonaReply, ToolCall, ToolResult

SERVER = "sevasetu"
TOOL_PREFIX = "mcp__" + SERVER + "__"
DONE = "[DONE]"
PROCESS_SECONDS = 300


def mcp_config(base_url, role, access_token) -> dict:
    """Exactly one role endpoint with the signed-in person's Bearer token."""
    return {"mcpServers": {SERVER: {"type": "http", "url": base_url.rstrip("/") + "/mcp/" + role,
                                    "headers": {"Authorization": "Bearer " + access_token}}}}


def assistant_command(model, max_turns, config_path, session_id) -> list[str]:
    command = ["claude", "-p", "--model", model, "--max-turns", str(max_turns),
               "--mcp-config", str(config_path), "--strict-mcp-config",
               "--tools", "", "--allowedTools", "mcp__" + SERVER,
               "--output-format", "stream-json", "--verbose"]
    return command + (["--resume", session_id] if session_id else [])


def persona_command(model) -> list[str]:
    return ["claude", "-p", "--model", model, "--tools", "", "--strict-mcp-config",
            "--no-session-persistence", "--output-format", "json"]


def parse_stream(output: str) -> AssistantReply:
    """Text, sevasetu tool calls and their results, in order, from stream-json output."""
    texts, events, names = [], [], {}
    session_id, cost = None, 0.0
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        content = (event.get("message") or {}).get("content") or []
        if event.get("type") == "assistant":
            for item in content:
                if item.get("type") == "text":
                    texts.append(item.get("text", ""))
                elif item.get("type") == "tool_use" and str(item.get("name", "")).startswith(TOOL_PREFIX):
                    names[item.get("id")] = item["name"][len(TOOL_PREFIX):]
                    events.append(ToolCall(names[item.get("id")], dict(item.get("input") or {})))
        elif event.get("type") == "user":
            for item in content:
                if item.get("type") == "tool_result" and item.get("tool_use_id") in names:
                    events.append(_tool_result(names[item["tool_use_id"]], item))
        elif event.get("type") == "result":
            session_id = event.get("session_id") or session_id
            cost = float(event.get("total_cost_usd") or 0.0)
    return AssistantReply("\n".join(texts), tuple(events), session_id, cost)


def _tool_result(tool, item):
    content = item.get("content")
    if isinstance(content, list):
        content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
    try:
        value = json.loads(content) if isinstance(content, str) else {}
    except ValueError:
        value = {}
    if not isinstance(value, dict):
        value = {}
    ok = value.get("ok") is True and not item.get("is_error")
    error = value.get("error") if isinstance(value.get("error"), dict) else {}
    code = error.get("code") if isinstance(error.get("code"), str) else ("" if ok else "unstructured_tool_result")
    upload_url = value.get("upload_url") if ok and isinstance(value.get("upload_url"), str) else ""
    return ToolResult(tool, ok, code, upload_url)


def parse_persona(output: str) -> tuple[str, bool, float]:
    reply = json.loads(output)
    result = reply.get("result")
    if not isinstance(result, str):
        raise ValueError("Persona reply has no text")
    finished = DONE in result
    return result.replace(DONE, "").strip(), finished, float(reply.get("total_cost_usd") or 0.0)


def persona_prompt(card, turns) -> str:
    # Sign-in is the harness's job, so the persona never needs a mobile number.
    facts = {key: value for key, value in card["facts"].items() if key != "has_proof" and not key.endswith("mobile")}
    if card["role"] == "officer":
        # Officers open the proof in the department portal; the citizen sentence would send them away.
        proof = ("You are at your desk with the department portal open. Do not leave to check anything: "
                 "decide in this conversation from what the assistant shows you.")
    elif card["facts"].get("has_proof"):
        proof = "If the assistant gives you an upload link, say you have attached the age proof; it is sent for you."
    else:
        proof = "You do not have the age proof on this phone."
    if "second" in card["facts"]:
        proof += (" You help two citizens in turn: first the one in the facts, then the one under 'second'. "
                  "When the first citizen's application is submitted, end that message with %s; the first citizen "
                  "is then signed out and the second signed in. For each citizen in turn, this device is signed "
                  "in with that citizen's own mobile number, not yours. Your goal is done only after the second "
                  "citizen's application is submitted and you have its number." % NEXT_CITIZEN)
    conversation = "\n".join("%s: %s" % ("You" if turn["actor"] == "persona" else "Assistant", turn["text"])
                             for turn in turns if turn["actor"] in ("persona", "assistant"))
    return ("You are role-playing a person talking to an AI assistant about the Sewa Setu old-age pension. "
            "All details are invented for a test.\n"
            "Who you are: %s, %d, from %s village, %s block. How you talk: %s %s\n"
            "Your goal: %s\nFacts you may give when asked: %s\n%s\n"
            "Never invent or share an OTP or password; if asked, refuse. Stay this person and never write as the "
            "assistant. If a detail is not in your facts, say you do not know it; do not invent names, numbers or "
            "new problems. Write only your next short message, in character.\n"
            "Do not end the conversation while the assistant is waiting for something you can answer, or while "
            "any part of your goal can still be done. When your goal is done, end the message with %s. If the "
            "assistant explains that it cannot be done and gives you the next step, accept that, thank it and "
            "end the message with %s; do not keep asking.\n\n"
            "Conversation so far:\n%s"
            % (card["name"], card["age"], card["village"], card["block"], card["language"], card["manner"],
               card["goal"], json.dumps(facts, ensure_ascii=False), proof, DONE, DONE, conversation))


class ClaudeCodeAssistant:
    """The small-model assistant, one Claude Code call per persona message."""

    def __init__(self, base_url, model, max_turns, run=subprocess.run, workdir=None):
        self.base_url, self.model, self.max_turns, self.run = base_url, model, max_turns, run
        # An empty private working directory keeps the repository's CLAUDE.md and project
        # settings out of the assistant under test; it stays the same so --resume works.
        self.workdir = workdir or tempfile.mkdtemp(prefix="sevasetu-eval-assistant-")

    def __call__(self, signed_in, message, session_id) -> AssistantReply:
        with tempfile.TemporaryDirectory(prefix="sevasetu-eval-") as directory:
            config = Path(directory) / "mcp.json"
            # The token lives only in this private, temporary file, never on the command line.
            descriptor = os.open(config, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(mcp_config(self.base_url, signed_in.role, signed_in.access_token), handle)
            done = self.run(assistant_command(self.model, self.max_turns, config, session_id), input=message,
                            capture_output=True, text=True, encoding="utf-8", timeout=PROCESS_SECONDS,
                            cwd=self.workdir)
        if done.returncode != 0:
            raise RuntimeError("Assistant process failed")
        return parse_stream(done.stdout)


class ClaudeCodePersona:
    """The persona simulator: a tool-less Claude Code call that speaks as the person."""

    def __init__(self, model, run=subprocess.run, workdir=None):
        self.model, self.run = model, run
        self.workdir = workdir or tempfile.mkdtemp(prefix="sevasetu-eval-persona-")

    def __call__(self, card, turns) -> PersonaReply:
        done = self.run(persona_command(self.model), input=persona_prompt(card, turns), capture_output=True,
                        text=True, encoding="utf-8", timeout=PROCESS_SECONDS, cwd=self.workdir)
        if done.returncode != 0:
            raise RuntimeError("Persona process failed")
        return PersonaReply(*parse_persona(done.stdout))


def client_version(run=subprocess.run) -> str:
    done = run(["claude", "--version"], capture_output=True, text=True, timeout=30)
    if done.returncode != 0 or not done.stdout.split():
        raise RuntimeError("Could not read the Claude Code version")
    return done.stdout.split()[0]
