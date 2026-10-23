# AGENTS.md — Seva Setu Engineering Guide

## Purpose and authority

Build a dependable, secure MCP integration for the Seva Setu pension portal, together with reproducible agent evaluations and the required deployment artifacts. The supplied portal remains the system of record. Prefer extending existing services over recreating them.

This file applies to the manager, all workers, reviewers, and fresh sessions. **The human project owner controls Git writes, environment changes, Docker operations, and deployment.** Project instructions do not replace the Codex sandbox or its approval controls. If two instructions conflict, follow the more restrictive permission rule and request clarification only when necessary.

## Sources and product invariants

Before editing, inspect the relevant portions of `docs/reference/assignment.md`, `README.md`, the Flask routes/services, database schema, OAuth implementation, configuration, and Docker Compose files. The Director's note (`docs/reference/director-note.mp3`) is the primary requirement source; read its cleaned transcript at `docs/reference/director-note.md`, including the editorial notes on uncertain passages. Where the transcript is marked uncertain, check the audio or ask the human rather than guessing.

Required outcomes:

- Separate citizen and officer MCP interfaces, compatible with external MCP clients.
- Citizens can apply for pensions and check their own application status; officers can review and decide cases with reasons.
- Preserve the existing portal's eligibility rules, deadlines, validation, authentication, audit trail, and deemed-approval logic.
- Restrict agent-enabled operations to a documented subset of blocks as required by the assessment.
- Agent-initiated changes must be visible in the existing portal and authoritative database.
- Design for older applicants, assisted applications, shared devices, and kiosks.
- Evaluate actual MCP interactions and verified database outcomes, not just LLM responses.

Never weaken pension rules or authorization to make a demo or test pass.

## Operating model: implement, verify, continue

1. Inspect relevant code and current project state.
2. Choose the highest-priority unblocked task and define acceptance criteria.
3. Implement in-scope code promptly; avoid planning-only cycles.
4. Run permitted deterministic tests; diagnose and fix failures.
5. Obtain independent reviews for significant or security-sensitive changes.
6. Retest after fixes, update project status, and move to the next task.

Be autonomous with safe work **inside the project**. If an operation is restricted, request permission for that operation and continue other safe work where possible. Do not assume that silence, previous approval, or an approaching deadline is permission.

## Manager, workers, and reviewers

**Manager:** Set shared contracts and file ownership, break tasks into independent workstreams, delegate when supported, consolidate review findings, coordinate code integration, verify evidence, and maintain concise handoffs. Do not build a custom orchestration framework.

**Citizen MCP worker:** Implement citizen tools, identity and authorization integration, submission and tracking flows, validations, understandable errors, and relevant tests.

**Officer MCP worker:** Implement officer-only tools, review queues, case inspection, decisions with reasons, authorization, auditability, and relevant tests.

**Evaluation worker:** Implement synthetic personas, real MCP-client scenarios, outcome/database assertions, trace capture, reproducible results, and the evaluation dashboard.

**Infrastructure workstream:** Prepare safe, documented configuration, health checks, persistence, and deployment instructions. Actual environment changes and deployment require permission.

Run independent functional, security/privacy, and adversarial reviews when useful. Reviewers should have fresh, task-specific context and report a reproducible issue, severity, affected file, expected and observed behavior, and proposed fix. Multiple LLM judges may disagree; **passing deterministic authorization, business-rule, and database tests is mandatory**. Never treat consensus or self-reported success as proof.

If parallel agents share one working directory, assign non-overlapping files. Use isolated worktrees only after the human has prepared or explicitly approved the necessary Git operations and paths. Do not claim subagents or tests were run unless they actually ran.

## Workspace and computer boundaries

**Default authorization:** Read and edit ordinary source code and documentation within this project directory; run existing, safe, non-destructive, project-local checks and tests; inspect Git read-only.

**Never modify Windows system files, registry, protected OS settings, or system directories.** Do not attempt privileged or administrator-level work, even as a workaround. Do not access outside the project directory without explicit permission.

Get **specific human approval before**:

- Installing or updating software, packages, dependencies, or tools; downloading and executing external binaries or scripts.
- Opening or controlling browsers or other GUI applications; using Playwright, Selenium, Puppeteer, Chrome DevTools, screenshots, keyboard/mouse automation, or computer-use tools.
- Starting Docker Desktop, WSL, Docker containers, or external services; running Docker commands (see Docker protocol below).
- Changing environment or system configurations; executing database migrations, seeds, resets, destructive SQL, or modifying persistent volumes.
- Deleting or moving existing files, resetting data, or making any potentially destructive change.
- Accessing external accounts, using credentials, making unapproved network-dependent changes, publishing services, or incurring costs.

For any approval request, state the **exact operation or command, purpose, affected resources, and expected side effects**. Approval is limited to that specific action. If approval is denied, do not retry via another tool or subagent.

Do not expose secrets, OTPs, keys, or sensitive personal data in logs, commits, screenshots, or test reports. Use synthetic records for evaluations. Treat existing public OTP/SMS access, fixed secrets, and overly broad administrative permissions as release-blocking issues.

## Docker and local environment protocol

Docker is **off by default** and must never be started automatically. Prefer implementation, static checks, and lightweight tests while the daemon is stopped.

When Docker becomes necessary:

1. Explain which integration test needs it and propose the precise command(s), resource usage, ports/volumes affected, and whether persistent data may change.
2. **Option A (preferred):** Request approval for that specific Docker command. Run it only after explicit approval and only if the sandbox/environment allows it.
3. **Option B:** If approval is withheld or the human prefers manual control, provide exact copy-paste commands for the human to execute. Then inspect the output or artifacts they provide and continue.
4. Do not automatically start Docker Desktop/WSL, pull images, delete volumes, run `down -v`, prune, reset a database, or silently change ports or environment configuration.

Permission to run one Docker command is not blanket permission for subsequent commands. Never report Docker-based tests as passed when the daemon was unavailable or no test actually ran.

## Git: human-owned writes

Codex may use **read-only** Git commands such as `git status`, `git diff`, `git log`, and branch listing/inspection. Inspect before suggesting a commit checkpoint.

**All Git writes belong to the human:** no `git init`, add/stage, commit, branch creation/switching/deletion, worktree creation/removal, checkout, cherry-pick, rebase, merge, reset, push, or direct `.git` modifications. Do not request elevated permission to do them.

The manager may coordinate edits and verify compatibility in the authorized working tree; **it may not perform Git merges**, even into an integration branch. Recommend sensible branch/worktree boundaries and provide exact human-executable commands, staging paths, and conventional commit messages at meaningful milestones. Do not interrupt implementation for trivial commits. Verify Git state before reporting a commit or merge as complete.

Preserve existing changes and full history. Never discard another worker's work. If Git is not initialized or has no initial commit, continue safe project-local work and clearly describe the manual Git prerequisite for worktrees.

## Technical and evaluation standards

- Use supported MCP SDK/transport and clear, small-model-friendly tool names, parameter schemas, and error messages.
- Reuse existing portal services and OAuth guarantees; verify token identity, scope, audience, expiration, and citizen/officer isolation as applicable.
- Do not create a competing system-of-record database or duplicate eligibility logic without a strong reason.
- Test both allowed workflows and denied/invalid cases; verify the resulting database state and audit trail.
- Keep evaluation fixtures isolated from production data. Record scenario, persona, tool calls, assertions, outcome, model/rubric metadata when used, and observed failures.
- An LLM judge can assess clarity and usability, but cannot override failing deterministic tests. Do not fabricate results or improvements.
- Never deploy an unauthenticated officer write endpoint, expose secrets, or present an untested flow as production-ready.

## Durable project context

Maintain concise, truthful project files when relevant:

- `docs/ARCHITECTURE.md` — Components, contracts, authentication, data flow.
- `docs/TASKS.md` — Owners, dependencies, priorities, acceptance criteria.
- `docs/STATUS.md` — Completed work, tests actually run, blockers, next actions.
- `docs/DECISIONS.md` — Important decisions and trade-offs.

Fresh sessions should consult these files and the current code, not depend on previous chat transcripts. Avoid duplicated plans and stale instructions.

## Priorities and completion

**P0:** Secure, correct citizen and officer MCP workflows against the existing portal.

**P1:** Reproducible persona evaluations, database assertions, dashboard, deployment readiness, and required submission materials.

**P2:** Additional features, optimization, aesthetics, and optional polish.

A feature is done only when relevant functionality and integration checks pass, security findings are addressed, and documentation matches reality. If an environment-dependent test is blocked, mark it **not run**, not passed.

## Reporting

Provide one concise update at meaningful checkpoints: what changed, which agents actually ran, tests and results, important fixes, blockers/permission requests, and the next task. Explain key architectural decisions clearly enough that the human can demonstrate the project. Do not generate long routine status messages.

**Principle:** Autonomous project-local engineering; independent, evidence-based review; human control of Git, Docker approvals, system access, and deployment.
