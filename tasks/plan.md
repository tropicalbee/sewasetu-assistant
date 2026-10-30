# Implementation Plan: Seva Setu Assistant release

| | |
|---|---|
| Status | Draft for owner review (replaces the earlier draft of the same day) |
| Date | 26 October 2026 · branch `main` (formerly `refactor/package-boundaries`) · HEAD `396a10f` |
| Specs | [prd.md](../docs/spec/prd.md) · [app_Flow.md](../docs/spec/app_Flow.md) · [ui_spec.md](../docs/spec/ui_spec.md) · [trd.md](../docs/spec/trd.md) · [schema.md](../docs/spec/schema.md) |
| Task list | [todo.md](todo.md) (acceptance criteria and verification per task) |

## 1. Where the project stands

### Verified today

- `python -m pytest -q --tb=short`: **275 passed** in 68.65 s (26 Oct 2026).
  Warnings: Starlette WSGI deprecation; pytest could not write its cache.
- Seed measured (see [schema.md](../docs/spec/schema.md) §6).

### What earlier work produced

| Area | State | Evidence |
|---|---|---|
| Citizen and officer MCP servers, OAuth, named officers, shared validator, deemed-approval guard, data-integrity rules | Built | 275 synthetic tests |
| Scripted persona scenarios (10) | Built | Scripted, not model conversations |
| PostgreSQL, containers, real MCP client, deployment | **Never run** | [STATUS.md](../docs/STATUS.md) "Not yet verified" |

### Why it felt unplanned, and what these documents change

| Problem | Effect | Fix in this plan |
|---|---|---|
| No requirement traceability | Real gaps went unnoticed while hardening continued: the assistant claims an SMS that is never sent; testers cannot get OTPs; an automated tester cannot upload proof; no real-model evaluation | Every requirement in the PRD is tagged to the Director's note, the brief, the handout or the owner's rules, with a status |
| Decisions handed back to the owner | Work stalled on "pending owner decision" | 14 decisions taken with sources and rejected alternatives ([trd.md](../docs/spec/trd.md) §11). Only four questions remain that genuinely need the owner (§8) |
| Four documents carried overlapping tasks and status | No single next step | Document map (§2); `docs/TASKS.md` becomes a pointer to this plan |
| Verification lagged behind code | Nothing has run the way the testers will run it | Runtime and real-client checks are scheduled first in their lane, with gates |

## 2. Document map

| Question | Document | Kind |
|---|---|---|
| What are we building and why? | [prd.md](../docs/spec/prd.md) | Requirements |
| How do people and the system move through it? | [app_Flow.md](../docs/spec/app_Flow.md) | Requirements |
| What do screens and the assistant say and show? | [ui_spec.md](../docs/spec/ui_spec.md) | Requirements |
| Contracts, security, NFRs, deployment, evaluation, decisions | [trd.md](../docs/spec/trd.md) | Requirements |
| Tables, vocabularies, seed facts, report formats | [schema.md](../docs/spec/schema.md) | Requirements |
| What do we do next? | this file and [todo.md](todo.md) | Plan |
| What exists today? | [ARCHITECTURE.md](../docs/ARCHITECTURE.md) | As built |
| Which decisions were accepted? | [DECISIONS.md](../docs/DECISIONS.md) | Log |
| Which checks actually ran? | [STATUS.md](../docs/STATUS.md) | Evidence |

## 3. Dependency graph

```
Lane A: code, no permissions needed           Lane B: runtime, needs owner approvals
───────────────────────────────────           ─────────────────────────────────────
T1 SMS parity ──┐                              T11 PostgreSQL: seed, migrations, gates
T2 amount in policy ─┤                              │   (needs T3, T4)
T3 signing key ─────┤                              ▼
T4 migration 006 ───┤                          T12 Local stack + smoke script
T5 test-report side effect                          │   (needs T5-T8 for tester path)
                    ▼                               ▼
T6 OTP panel: web apply ──► T7 panel: OAuth +  T13 Real client, Director's scenario (local)
   status + banner                                  │
T8 direct proof upload                              ▼
T9 officer rule checks ──► T10 admin page      T14 Harness + one model persona
                                                    ├─► T15 persona suite
T18 housekeeping job                                ├─► T16 dashboard v2
T19 deployment files ─────────────────────────────►└─► T17 run, fix, re-run
T20 Linux lock (Docker approval)                    ▼
                                               T21 VM deployment + public smoke (owner)
                                                    ▼
                                               T22 docs truth pass ─► T23 submission pack
```

Lane A starts now. Lane B starts as soon as the owner approves Docker for T11.
T15 and T16 run in parallel once T14 fixes the report shape.

## 4. Phases

### Phase 1: Correctness gaps (P0, Lane A)

- [x] T1: Assistant submission sends the "application received" SMS (TR-C1)
- [x] T2: Pension amount read from policy by assistant and portal (TR-C2)
- [x] T3: Signing-key creation serialised (D9)
- [x] T4: Migration 006, unique application number (D10)
- [x] T5: Test suite no longer rewrites the committed evaluation report

**Checkpoint 1:** full suite and scripted scenarios pass; owner reviews the diff.

### Phase 2: Testers can complete the citizen path (P0, Lane A)

- [x] T6: Simulated SMS panel on the web apply OTP page (D1)
- [x] T7: Simulated SMS panel on OAuth and status OTP pages, test-deployment banner (D1)
- [x] T8: Direct proof upload through the ticket link (D4)

**Checkpoint 2:** a scripted test signs in through OAuth using only the panel,
uploads proof without a browser session, submits, and finds the SMS.

### Phase 3: Officer help (P1, Lane A)

- [x] T9: Rule checks in `officer_get_application` (TR-O1, D6)
- [x] T10: Same rule checks and deemed-approval notice on the admin case page

### Phase 4: Runtime verification (P0, Lane B, owner approvals)

- [x] T11: PostgreSQL: fresh init with seed, upgrade path, gates
- [x] T12: Local Compose stack with smoke script
- [x] T13: Director's scenario with a real MCP client, both roles, locally

**Checkpoint 3:** gates pass on PostgreSQL; the Director's scenario works
locally with database evidence; turn counts recorded. Owner review before
spending on model evaluations.

### Phase 5: Model evaluations and dashboard (P1)

- [x] T14: Harness: real OAuth sign-in, one persona (P1), report v2
- [x] T15: Persona suite P1-P10, O1-O3 with fixtures and checks
- [x] T16: `/eval-dashboard` v2 (320 px browser check not run)
- [x] T17: Run three times per persona, fix findings, re-run, record

**Checkpoint 4:** model and scripted reports valid and shown; findings recorded
truthfully; full suite passes.

### Phase 6: Production hardening and deployment (P0/P1)

- [x] T18: Daily housekeeping of expired secrets and unsubmitted proof files (D11)
- [x] T19: Deployment files: Caddy override, `.env.example`, runbook with backups (D8); not yet run
- [ ] T20: Hash-locked Linux requirements used by the image (D14)
- [ ] T21: VM deployment, public smoke test, Director's scenario on the public URL (owner-run)

**Checkpoint 5:** release criteria in [prd.md](../docs/spec/prd.md) §8 hold on
the deployment.

### Phase 7: Submission (P1)

- [ ] T22: Documentation truth pass and decision log update
- [ ] T23: Design note, Loom outline, tester guide, submission checklist

**Checkpoint 6:** owner submits.

### Deferred (P2)

- Replace Starlette `WSGIMiddleware` (new dependency; compatibility testing)
- Connection pooling (only if NFR-2 fails)

## 5. Schedule

The scheme window closes **31 October 2026, 23:59 IST** (BR-2). After that no
application can be created in either channel, so the Director's scenario must be
proven on the deployment before then. The submission deadline is not stated in
the brief (Q2); the order below holds whatever the date.

| Day | Lane A (agent) | Lane B (owner + agent) |
|---|---|---|
| Mon 26 Oct | T1 to T5 | Owner answers Q1 to Q4; provisions VM |
| Tue 27 Oct | T6 to T8, T19 | T11, T12 (Docker approvals) |
| Wed 28 Oct | T9, T10, T14, T18 | T13 (real client); approve model spend |
| Thu 29 Oct | T15, T16, T20 | T17 runs; T21 deployment |
| Fri 30 Oct | T22, T23 | Director's scenario on the public URL; Loom; submit |
| Sat 31 Oct | Buffer | Scheme window closes 23:59 IST |

## 6. Parallel work

- Safe in parallel: Lane A tasks with each other (different files, see
  [todo.md](todo.md)); T19 with anything; T15 with T16.
- Sequential: T11 → T12 → T13 → T14; T21 after T19 and Checkpoint 4.
- Shared contract first: report v2 shape ([schema.md](../docs/spec/schema.md) §8.2)
  is fixed in T14 before T15 and T16 start.

## 7. Risks

| Risk | Impact | Mitigation |
|---|---|---|
| Testing continues after 31 Oct 23:59 IST | No application can be made | Rule unchanged (BR-2); assistant explains clearly; Q1 to the department |
| Seed or migrations fail on real PostgreSQL | Deployment blocked | T11 first in Lane B; schema fixes never edit the seed |
| Claude Code's OAuth or Streamable HTTP behaviour differs from SDK tests | Testers cannot connect | T13 uses the testers' client before any eval spend |
| Small model exceeds turn limits | Lower pass rate | Turn counts from T13 and T17; trim steps without weakening rules |
| Model spend higher than expected | Fewer runs | Cost measured on one persona in T14 before the suite |
| VM or DNS not ready by 29 Oct | No deployment | Owner provisions on 26 Oct; `sslip.io` hostname avoids DNS work |
| Running out of time | Missing items | P2 deferred; Phase 3 can slip before Phase 4 or 6 |

## 8. Owner actions (only these need you)

| When | Action |
|---|---|
| Now | Review and accept or amend these documents (decisions D1 to D14) |
| Now | Q1: ask the department whether testing goes past 31 Oct and whether the window will be extended |
| Now | Q2: confirm the submission deadline |
| Now | Q3: provision the VM (2 vCPU, 4 GB, 40 GB, Ubuntu LTS) and choose the hostname |
| Before T11 | Approve the exact Docker commands listed in T11 and T12 |
| Before T13 and T17 | Approve Claude Code model use and a spending cap (Q4) |
| T21 | Run the deployment commands from the runbook |
| T23 | Private repository, grader invitation and zip as listed in `BR§6`; Loom recording; form submission |
