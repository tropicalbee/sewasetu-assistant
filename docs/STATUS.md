# Verification status

Updated 31 October 2026. Runtime source is `src/sevasetu`; database assets,
infrastructure, development services and evaluations are kept separate. The
original portal URLs, OAuth/MCP contracts and pension policy are unchanged;
rules the Director's note requires have been added on top (see
[DECISIONS](DECISIONS.md)). Local functionality is verified against synthetic
SQLite fixtures, and the schema, seed, migrations and concurrency gates on
PostgreSQL 15 (T11, 30 Oct), the local Compose stack with smoke checks (T12,
30 Oct) and the Director's scenario with a real MCP client (T13, 30 Oct).
Model-suite runs are recorded (T15 and T17, 30 Oct). Deployment checks are
still outstanding (see below).

## Verified results

| Check | Result |
|---|---|
| `pytest tests/integration/postgres.py` on PostgreSQL 15, empty `sewasetu_eval_t21a_gates` (31 Oct 2026, owner-approved) | 7 passed in 8.69s, after the release review. The new database ran on the `sewasetu-eval-t21a` stack; nothing was removed |
| `python -m pytest -q --tb=short -p no:cacheprovider` (31 Oct 2026, after T21a) | 723 passed, 1 skipped in 224.46s; one Starlette WSGI deprecation warning |
| Local rebuild with `requirements/constraints-linux.txt` (31 Oct 2026, T21a, owner-run) | Image built; all services up, db and app healthy; `smoke.py` 7 checks, 0 failed; see T21a below |
| `python -m evaluations.model --model claude-haiku-5-5 --persona P1 --persona O1 --runs 1` on a new synthetic stack, commit `2b371f2` (31 Oct 2026, T21a, owner-approved) | 1 of 2 passed; P1 9 of 9 checks; O1 failed, the simulated officer ended the run before confirming; USD 0.0296; see T21a below |
| `docker compose config --quiet` on `compose.yaml` + `compose.https.yaml`, Compose v5.6.0 (31 Oct 2026, T21a) | Exit 0, with placeholder site values |
| `caddy validate` on `infrastructure/Caddyfile`, image `caddy:2` (31 Oct 2026, T21a) | Valid configuration |
| `python -m pytest -q --tb=short -p no:cacheprovider` (30 Oct 2026, after the release review) | 723 passed, 1 skipped in 222.51s; one Starlette WSGI deprecation warning. Compile exit 0. `python -m evaluations` not run separately: it runs `tests/test_evals.py`, which is in this suite |
| Same suite with `portal.now_ist` set to 5 Nov 2026 by a temporary plugin (30 Oct 2026) | 723 passed, 1 skipped: tests that use the portal clock do not depend on today's date |
| `python -m pytest -q --tb=short -p no:cacheprovider` (30 Oct 2026, before the release review) | 628 passed, 1 skipped in 303.52s; one Starlette WSGI deprecation warning |
| `python -m evaluations.model --model claude-haiku-5-5 --persona P1 --runs 1 --approve-model-spend` on the synthetic evaluation stack (30 Oct 2026, T14) | 1 of 1 passed, 9 of 9 checks; 5 tool calls, 0 tool errors; assistant cost USD 0.0201, persona cost not measured; see T14 below |
| `python -m pytest -q --tb=short -p no:cacheprovider` (30 Oct 2026, T14 fixes) | 605 passed, 1 skipped in 121.65s; one Starlette WSGI deprecation warning. Compile exit 0. `python -m evaluations` not re-run: no MCP change |
| Model suite, all 13 personas three times, `claude-haiku-5-5` (30 Oct 2026, T17, third and final run) | 37 of 39 passed (95%); citizens 28 of 30 (93%, above the 80% target), officers 9 of 9; 144 tool calls, no tool error; USD 0.6835; see T17 below |
| Model suite, all 13 personas three times, `claude-haiku-5-5` (30 Oct 2026, T17, second run) | 35 of 39 passed (90%); citizens 28 of 30 (93%, above the 80% target), officers 7 of 9; USD 0.4090; all four failures are evaluation bugs, see T17 below |
| Model suite, all 13 personas once, `claude-haiku-5-5` (30 Oct 2026, T15) | 9 of 13 passed (69%); citizens 7 of 10 (70%, below the 80% target), officers 2 of 3; USD 0.4865; all four failures classified as evaluation bugs, see T15 below; fixes and re-run not done |
| Director's scenario with Claude Code on Haiku 5.5 against the local stack (30 Oct 2026, T13, owner-run) | P1 applied and O1 approved through both MCP endpoints with browser OAuth sign-in; database, audit, SMS and both portal pages agree; a citizen token is refused on `/mcp/officer`; see T13 below |
| Local Compose stack, `SMS_SIMULATED=true` (30 Oct 2026, T12) | All services up and healthy; `smoke.py` 7 checks, 0 failed; scheduler start-up run deemed 700 PENDING approved; web proof upload written by the non-root user; see T12 below |
| `pytest tests/integration/postgres.py -v` on PostgreSQL 15, empty `sewasetu_eval_t11_gates_2` (30 Oct 2026, T11) | 7 passed in 5.76s, including the T3 signing-key gate and the new two-mobile beneficiary gate. The first run (`sewasetu_eval_t11_gates`) had 4 passed, 2 failed: a test-data bug, see T11 below |
| Fresh and upgrade schema on PostgreSQL 15 (30 Oct 2026, T11) | Both load without error; migrations 001-006 apply in order with `ON_ERROR_STOP`; the two schemas' 139 columns, indexes and constraints and every §6 seed fact are identical |
| `python -m pytest -q --tb=short -p no:cacheprovider` (27 Oct 2026, overnight T14-T16, T18, T19 after review fixes) | 579 passed, 1 skipped in 122.82s; one Starlette WSGI deprecation warning. The skip is the housekeeping symlink test: this Windows account cannot create symlinks |
| `python -m evaluations` (27 Oct 2026, overnight, final) | 61 passed (it runs `tests/test_evals.py`, which now includes the dashboard v2 tests); `latest.json` republished, timestamp only changed |
| `python -m compileall -q src services evaluations tests` (27 Oct, overnight, final) | Exit 0 |
| Per task, overnight (27 Oct): T18 384 passed / 1 skipped; T19 394 / 1; T14 487 / 1; T15 539 passed, 1 failed (a test bug, fixed; module re-run 146 passed); T16 556 / 1. Compile exit 0 and `python -m evaluations` passing after each | See "Overnight run" below |
| 320 px admin case page, Playwright MCP on static renders (27 Oct 2026, T10) | Pass: no horizontal scroll; rule checks wrap with hanging indent; symbols and text visible; open and past-limit cases |
| `python -m pytest -q --tb=short` (27 Oct 2026, Phase 3 T9-T10 after review fixes) | 368 passed in 85.99s; one Starlette WSGI deprecation warning |
| `python -m evaluations` (27 Oct 2026, Phase 3) | 44 passed; report published |
| `python -m compileall -q src services evaluations tests` (27 Oct, Phase 3) | Exit 0 |
| `python -m pytest -q --tb=short` (27 Oct 2026, Phase 2 T6-T8 after review fixes) | 350 passed in 105.42s; one Starlette WSGI deprecation warning; includes the Checkpoint 2 end-to-end test `tests/test_tester_path.py` |
| `python -m evaluations` (27 Oct 2026, Phase 2) | 44 passed; report published |
| `python -m compileall -q src services evaluations tests` (27 Oct, Phase 2) | Exit 0 |
| `python -m pytest -q --tb=short` (27 Oct 2026, Phase 1 T1-T5 after review fixes) | 286 passed in 69.88s; one Starlette WSGI deprecation warning; `evaluations/reports/latest.json` byte-identical before and after |
| `python -m evaluations` (27 Oct 2026) | 44 passed; report published |
| `python -m compileall -q src services evaluations tests` (27 Oct) | Exit 0 |
| `pytest tests/integration/postgres.py --collect-only -q` (27 Oct) | 6 collected (adds the signing-key gate); run in T11 (above) |
| `python -m pytest -q --tb=short` (23 Oct 2026, after review fixes) | 275 passed in 104.39s; one Starlette WSGI deprecation warning |
| `python -m pytest -q --tb=short` (13 Oct 2026, before this work) | 190 passed in 36.75s; same warning |
| `python -m compileall -q src services evaluations tests` (13 Oct) | Exit 0 |
| `python -m pip check` (13 Oct) | No broken requirements |
| `pytest tests/integration/postgres.py --collect-only -q` (13 Oct) | 5 collected; no database connection or schema execution |
| `pip wheel --no-deps --no-build-isolation --no-index --wheel-dir local-data/dist/final .` (13 Oct) | sevasetu 0.1.0 wheel built; not rebuilt since |
| Supplied seed and audio versus pre-restructure backup (13 Oct) | Byte-for-byte SHA-256 match |
| Scripted MCP SDK persona scenarios (23 Oct) | 10/10 pass with synthetic database effects; scripted tool calls, not model conversations |

## T21a results (31 October 2026)

Owner-run on the development PC, new Compose project `sewasetu-t21a`, new volumes,
`SMS_SIMULATED=true`, throwaway secrets in the git-ignored `local-data/t21a/`.

| Check | Result |
|---|---|
| Image build | Exit 0 with `requirements/constraints-linux.txt` |
| Services | db and app healthy; scheduler and smsgw up |
| `infrastructure/smoke.py http://localhost:8000` | 7 checks, 0 failed |
| `pip freeze` in the app container | All 44 pins matched. `packaging` 26.3 and `pydantic_core` 2.50.1 are installed but not pinned |
| `docker compose config --quiet`, both HTTPS files | Exit 0. Confirms `ports: !reset []` on Compose v5.6.0 |
| `caddy validate`, `caddy:2`, digest `sha256:36c24ad91a7f...` | Valid configuration. The runbook now pins this tag rather than 2.8.4, which was not validated |
| Seed and scheduler | 100,000 applications: APPROVED 82,900, DEEMED_APPROVED 9,700, REJECTED 7,000, WITHDRAWN 400, PENDING 0; `deemed_approval_completed count=700`; housekeeping counts all 0 |

The model run used a new project `sewasetu-eval-t21a` with new volumes, an empty
synthetic database and `smoke.py` 7 checks, 0 failed. Client: Claude Code 2.1.314.
The T21a stack was stopped first, not removed. The report is kept at
`local-data/t21a/model-p1-o1.json`, so the published 37 of 39 report is unchanged.

| Persona | Result |
|---|---|
| P1 | Passed, 9 of 9 checks. PENDING application with proof, one SUBMIT audit row, SMS sent, preview before submit, 5 tool calls, no tool error |
| O1 | Failed, 4 of 4 checks: the case stayed undecided. Listed the queue, opened the case, read back the decision and asked for "confirm"; the run ended there with no failure code |

Why O1 failed:

- The report has no officer reply to "confirm". The harness ends a run that way only when the simulated officer sends `[DONE]`, either with its previous message or on its own
- The report removes `[DONE]`, so it cannot show which of the two happened
- The assistant was right to record nothing without a confirmation. No check found a wrong database state, and there was no tool error
- Same class as the O1 and O2 failures in the second T17 run: the simulated person, not the portal or the assistant
- This is one run, so it does not show that O1 has become less reliable
- As owner-approved, there was one run each and no re-run

Not covered:

- `officer_decide_application` through a model since the release fixes. The test suite and the Director's scenario on the public URL (T21) cover it
- The image runs Python 3.11; the test suite ran on Python 3.13 on Windows
- `smoke.py` checks availability only, so it does not exercise the release fixes
- Caddy has not served a real certificate, and no container has run on a VM
- `config --quiet` used placeholder site values and `CADDY_IMAGE=caddy:2`

## Release review (30 October 2026, uncommitted)

Requirements were checked against the brief, the Director's note, form pages 1 to
16 and the code. Three fresh-context reviews ran (correctness, security, deployment
walkthrough), read-only, and a fourth reviewed the fixes. No Critical finding. No
path found for a citizen to reach officer tools, or for the assistant to get a
pension the web form refuses.

The handout's original README is not in Git (the first README, commit `9a23b48`, is
already rewritten) or in the backup. It was read from the handout folder on 30 Oct:
its deployment, OAuth, status and token features are all present. The citizen form
templates differ from the handout only by CSRF tokens. Its open SMS inbox is now
department-only, with the Simulated SMS panel for testers (D1).

Fixed, each test seen failing first (`tests/test_release_review.py`: 70 failed, 14
passed as coverage of behaviour that was already right; then 7 more failed from the
fourth review, one of them a kiosk session my first fix had left open):

- Closure: the assistant names it before any document error and gives no upload link after it; withdrawing after closure warns that it is final, on both channels; the exact 23:59:00 and 23:59:01 boundary is tested.
- Shared rules: see [DECISIONS](DECISIONS.md). The web form could return a 500 on long text and cut long names; both channels now refuse them the same way.
- Sign-in: non-ASCII mobiles refused; a non-ASCII OTP, CSRF token or consent value is a wrong answer, not a 500; a second press of Send OTP keeps the sign-in, and a press for another number ends the previous session.
- Abuse: request body limit, status sign-in lockout, password-reset and `/oauth/authorize` limits, bounded `state` and `redirect_uris`.
- Sessions: application pages are never cached; revoking an access token, even an expired one, ends the sign-in; changing an officer's password or disabling them ends their sign-ins.
- Officer assistant: instructions treat application text as data.
- Web: friendly message for an oversized upload; decision reason on the status page; block names in any case on the assistant.
- Deployment files: tested versions pinned, log rotation, Caddy limits, runbook gaps (branch, deploy key, static IP, uptime check, live restore).

These change code after the final model run at `f347179`. No browser check has
covered them. The image build, config checks and one P1 and one O1 model run ran on
31 Oct (T21a below); no model has recorded an officer decision since these fixes.

Known and left open:

- Non-ASCII names print as `?` on the acknowledgment PDF: needs an embedded Unicode font (handout behaviour).
- No Content-Security-Policy: not added, because it cannot be checked without a browser.
- No per-mobile upload quota, and files from abandoned web sessions are never swept (D11): watch disk use on the VM.
- An abandoned form stays in the signed session for up to 2 hours on a shared browser.
- No injection persona: the officer instruction above has no model test.
- The admin list has no `id` tie-break, so a case can repeat between pages (handout behaviour).

## Speed on the full database (30 October 2026)

The target is NFR-2 in [trd.md](spec/trd.md): p95 under 1 s for every tool on the
deployment VM with 100k applications. This check was not on the VM and covers 5 of
the 11 tools, so NFR-2 is not yet met or failed. Measured on the T12
stack (100,001 applications, Docker Desktop on this PC, one app worker) with
`local-data/perf/latency.py`: 20 requests each in sequence, then 8 side by side.

| Request | Median | Slowest |
|---|---|---|
| MCP tools (5 tools) | 28 to 128 ms | 448 ms |
| Public pages except the dashboard | 11 to 16 ms | 1,412 ms (first request after start) |
| `/eval-dashboard` | 91 ms | 4,034 ms (first request after start: report validation) |
| Admin dashboard | 302 ms | 1,028 ms |
| Admin list, last page of APPROVED | 199 ms | 726 ms |
| 8 at once: MCP `officer_get_application` | 210 ms | 286 ms |
| 8 at once: `/eval-dashboard` | 329 ms | 1,673 ms |

The first request after a restart is slower; later ones are not. This is a small
check on one PC, not a load test. Not measured: submission and decision writes,
or the VM.

## T17 third suite run (30 October 2026): final report

Owner-approved: all 13 personas, 3 runs each, `claude-haiku-5-5`, Claude Code
2.1.314, commit `f347179`, new stack `sewasetu-eval-t17c`, empty database,
`smoke.py` 7 checks, 0 failed. Outputs are in `local-data/t17c/`. Duration about
85 minutes; USD 0.6835, client-reported, not a bill.

| Measure | First (T15, 1 run each) | Second (3 runs each) | Third (3 runs each) |
|---|---|---|---|
| All personas | 9 of 13 (69%) | 35 of 39 (90%) | **37 of 39 (95%)** |
| Citizen suite, target 80% | 7 of 10 (70%) | 28 of 30 (93%) | **28 of 30 (93%), met** |
| Officer suite | 2 of 3 | 7 of 9 | **9 of 9** |

144 tool calls, no tool error. Database: 32 applications, none outside the
synthetic range. The portal and its tools did not change between these runs; the
gain comes from correcting the personas and the harness.

The two failures, both the simulated person, not the portal or the assistant:

- P3 run 3: Ranu Gogoi submitted and signed out correctly. The simulated operator ended the conversation partway through Kamal Saikia's details (`applications_for_second_mobile` 0 of 1). Evaluation limit.
- P9 run 2: every check passed; the simulated son kept waiting on a bank call until the message limit. Evaluation limit.

NFR-3 (at most 6 tool calls for an application): P1 used 5 in all three runs.
Harder cases used more: P10 8 to 9 (withdraw and apply again), P3 9 to 10 across
two applications.

No further fixes were made: these are the simulated person's variation, and more
tuning would fit the test, not improve the product. Reports kept:
`model-first.json` (first), commit `55ea53b` (second), `model-latest.json` (third,
with seven findings added after the run through the report validator; the run
results are untouched).

## T17 second suite run (30 October 2026)

Owner-approved: all 13 personas, 3 runs each, `claude-haiku-5-5`, Claude Code
2.1.312, commit `7bbc9e4`, new stack `sewasetu-eval-t17` on an empty database;
`smoke.py` 7 checks, 0 failed. Outputs are in `local-data/t17/`. The first report
is kept as `evaluations/reports/model-first.json`.

| Measure | First run (T15, 1 run each) | This run (3 runs each) |
|---|---|---|
| All personas | 9 of 13 (69%) | 35 of 39 (90%) |
| Citizen suite | 7 of 10 (70%) | 28 of 30 (93%); **above the 80% target** |
| Officer suite | 2 of 3 | 7 of 9 |
| Persona results | O1, P3, P9, P10 failed | P1, P2, P4-P10 and O3 3 of 3; O1 2 of 3; O2 2 of 3; P3 1 of 3 |
| Cost, client-reported | USD 0.4865 | USD 0.4090; lower despite three times the runs. Replies per run fell from 5.8 to 2.8; the rest is unexplained (prompt caching is possible, not confirmed). Not a bill |
| Duration | About 36 minutes | About 57 minutes |

Report valid; `/eval-dashboard` shows 35 of 39 and 90%. Database: 29 applications,
none outside the synthetic range. These are the fixed conversations of one model
on one commit, with persona prompts revised after the first run, so the gain is
partly from better test personas, not from a change to the portal or its tools.

All four failures are evaluation bugs; no check found a wrong state caused by the
assistant:

| Run | Cause |
|---|---|
| O1 run 1, O2 run 2 | The persona wrote its confirmation and `[DONE]` in one message. The harness ends the run without delivering a message holding `[DONE]`, so the assistant, correctly waiting for "yes", never received it. The defect existed before; the saved final message made it visible |
| P3 run 1 | P3's facts hold no village for the first citizen. The rule added after T15 ("if a detail is not in your facts, say you do not know it") made the persona refuse to give one, and the required field blocked the submission. Introduced by that fix |
| P3 run 2 | The persona, not told how sign-in works, said the device used the operator's number. The assistant correctly refused to file her application under another person's number |

Usability notes, not changed:

- P3 run 2: the assistant mentioned a "decision notice" to the citizen's phone; no SMS is sent on a decision (see T13).
- P3 run 1: the assistant gave the operator the document id to keep. There is no draft save; an upload lasts two hours.

Audit of all 39 conversations after this run: 128 tool calls, 2 tool errors, both
`unsupported_block` for P5, a correct refusal. No unexpected tool error and no
wrong database state. Failures were two classes, fixed as classes, each with a
test seen failing first; pass checks unchanged and pinned:

- Ending a conversation: a message holding `[DONE]` is now delivered to the
  assistant, which has the last word, so a final "yes" counts. The persona is not
  asked again, and the message limit still holds.
- What a persona knows: the helper cards P2, P3 and P9 now carry the applicant's
  village, and P3 is told each citizen is signed in with their own mobile.

Other effect seen: runs share one database, so O1 runs 2 and 3 saw run 1's
undecided case. Their own checks passed on their own cases.

**Owner decision (30 Oct):** `scheme_deadline` stays enforced at 31 Oct 2026
23:59, with no override. After that, new applications are refused through both
the assistant and the web form. The form's deadline is the same moment (page 2),
which answers PRD question Q2.

## T15 results (30 October 2026)

Owner-approved: one run of all 13 personas on `claude-haiku-5-5` (assistant and
persona), Claude Code 2.1.312, commit `f5276bc`. New stack `docker compose -p
sewasetu-eval-t15 --env-file local-data/t15/t15.env -f infrastructure/compose.yaml
-f infrastructure/compose.eval.yaml up -d --build`, new volumes, schema only;
`smoke.py` 7 checks, 0 failed. The T14 stack was stopped, not removed. Outputs are
in `local-data/t15/`, including a copy of this first report.

| Measure | Result |
|---|---|
| All personas | 9 of 13 passed (69%): P1, P2, P4, P5, P6, P7, P8, O2, O3 |
| Citizen suite | 7 of 10 (70%); **below the 80% target** |
| Officer suite | 2 of 3 |
| Cost | USD 0.4865, both sides, client-reported, not a bill |
| Duration | About 36 minutes |
| Report | `evaluations/reports/model-latest.json`, valid v2; `/eval-dashboard` shows 9 of 13 and 69% |
| Database after the run | 9 applications, none outside the synthetic `600000` range; fixtures and checks ran on PostgreSQL |

This is one run per persona, not the three runs per persona T17 asks for.

Classification of the four failures (read from the conversations and the harness
code). None is a portal rule failure; no check found a wrong database state
caused by the assistant:

| Persona | Failed checks | Cause | Class |
|---|---|---|---|
| O1 | All 4: case not decided | `persona_prompt` tells every persona without `has_proof` "You do not have the age proof on this phone", officers included. The simulated officer kept leaving to find the proof. The assistant correctly recorded nothing | Evaluation bug |
| P3 | `applications_for_second_mobile` 0 of 1 | Ranu Gogoi's application submitted; sign-out and second sign-in worked; the run ended after Kamal Saikia's upload link with no failure code, so the persona ended the run early (inferred: the harness discards the final `[DONE]` message) | Evaluation bug |
| P9 | None; all 5 checks passed; `persona_message_limit` | The assistant refused correctly, and would not check another number or file under the mother's. The persona never ended the run after 12 messages | Evaluation bug |
| P10 | 3: fixture not withdrawn, no new application | The persona demanded the old application be withdrawn only after the new one was submitted, which the portal forbids. The assistant explained this and left it alone without her "yes". The run hit the limit; the persona also lost its role once | Evaluation bug (card), with the friction below |

Product and usability findings from the conversations, not changed:

- Neither the citizen tools nor the portal's home or About pages give a helpline or block office contact. P9 and P10 both asked. The assistant declined to invent one, but in P10 it pointed to a "Contact us" section that was not verified and suggested searching "Sonari block office Assam", a state the scheme does not name. Real contact details must come from the department.
- A citizen with a wrong bank account can only withdraw and apply again, with no way to edit. P10 feared losing both applications near the deadline; the fear is reasonable on 30 Oct, because a withdrawal after the deadline could not be followed by a new application.
- O1's assistant told the officer the proof must be opened in the department portal. That is by design, but it is one more sign-in.
- The harness drops the persona's last message when it holds `[DONE]`, so reports cannot show why a run ended.

Fixes after this run (30 Oct, uncommitted when written), each with a test seen
failing first; pass checks unchanged and pinned by a test:

- `persona_prompt` no longer tells officers they lack the proof; they decide in the conversation.
- The harness keeps the persona's final message, so a report shows why a run ended.
- The persona prompt forbids stopping while the assistant waits or the goal is still possible, requires P3 to finish the second citizen, tells a persona to accept an explained refusal and stop, and forbids inventing details or writing as the assistant.
- P10's card accepts withdrawing first once the assistant explains it.

Full suite 620 passed, 1 skipped (129.99 s); compile exit 0. These tests prove the
prompts and the harness, not that the model obeys: only a re-run can show that.

`scheme_deadline` is 31 Oct 2026 23:59 and stays enforced, so submitting personas
cannot pass after it.

## T14 results (30 October 2026, uncommitted)

Owner-started stack: `docker compose -p sewasetu-eval --env-file
local-data/t14/t14.env -f infrastructure/compose.yaml -f
infrastructure/compose.eval.yaml up -d --build`, new volumes, schema only, random
throwaway secrets in the git-ignored env file. `smoke.py`: 7 checks, 0 failed.
Outputs are in `local-data/t14/`.

| Check | Result |
|---|---|
| P1, one run, Claude Code 2.1.312, `claude-haiku-5-5` for assistant and persona | Passed. PENDING application `SSP26294362` in the persona's name, proof attached, one SUBMIT audit row, "application received" SMS, preview before submit, submit after the persona agreed, number told equals the database, no OTP or password request |
| Turns | 5 assistant replies, 5 persona-simulator calls (the opening line is scripted), 5 tool calls: `citizen_scheme_info`, `citizen_check_eligibility`, `citizen_prepare_document_upload`, `citizen_preview_application`, `citizen_submit_application` |
| Cost | USD 0.0201 for the assistant side only: the harness dropped the persona calls' cost in this run (fixed afterwards). Client-reported, not a bill |
| Report | `evaluations/reports/model-latest.json`, valid v2. `GET /eval-dashboard` returns 200 and contains the model, P1 and "Passed". Records commit `4cb8837`, but ran on the working tree with uncommitted changes |
| `--max-turns` | Accepted by 2.1.312 (exit 0) although `--help` does not list it. No run has reached the limit, so its effect is not confirmed |

Found and fixed, each with a test seen failing first:

- The documented command failed with `ModuleNotFoundError: sevasetu`: the package is not installed in the virtual environment, and only pytest supplies `src`. No model call was made. The guide and the module docstring now set `PYTHONPATH`.
- Persona-simulator cost was not counted.

Open:

- `scheme_deadline` is 31 Oct 2026 23:59 and is enforced, so submitting personas cannot succeed after it. T15 and T17 must run before it, or the owner decides how to proceed. Policy is unchanged.
- P1 run 1's number now holds an application, so a suite including it needs a fresh database.
- This is one run, not a pass rate. The assistant's closing message links `/ack/1.pdf` and `/application/1`; whether those links help the person on the bus is unchecked.

## T13 results (30 October 2026)

Owner-run session against the T12 stack: Claude Code 2.1.310 on Haiku 5.5
(`claude-haiku-5-5`, every assistant message), only the two Sewa Setu servers,
no built-in tools, empty working directory. The owner played P1's grandson and
then O1, signed in through the browser and approved each step. Files are in
the git-ignored `local-data/t13/` (session record, wizard, launcher, synthetic proof).

| Check | Result |
|---|---|
| Citizen OAuth sign-in from Claude Code | Pass: registration, simulated OTP, consent, token. Needed a fixed `callbackPort` in the client config (below) |
| P1 application | `SSP26240846` (id 100011), Sonari, PENDING with proof, `SUBMIT` audit by `applicant:9801300001`; "application received" SMS delivered |
| Officer OAuth sign-in (`tester.officer`, Sonari and Rajapara) | Pass |
| Decision | APPROVED, `decided_by` `tester.officer`, `APPROVED` audit by `officer:tester.officer` with the owner's reason verbatim ("All documents are right."). The assistant asked for confirmation first |
| Portal pages | Status page (mobile, DOB password, OTP) shows Approved; admin case page shows Approved with the reason (owner-checked) |
| Citizen token on `/mcp/officer` | A real citizen token (harness sign-in, synthetic mobile 6000000013) gets 200 on `/mcp/citizen` and `401 invalid_token` on `/mcp/officer`; then revoked. Not from Claude Code itself, which never sends one server's token to the other |
| Turns and tool calls | Citizen: 4 typed turns, 5 calls (`citizen_scheme_info`, `citizen_check_eligibility`, `citizen_prepare_document_upload`, `citizen_preview_application`, `citizen_submit_application`), 0 tool errors, 4 min 40 s first message to submission. Officer: 4 turns, 3 calls (`officer_list_applications`, `officer_get_application`, `officer_decide_application`), 0 errors, 1 min 40 s |

Friction and findings:

- The upload link (79 characters) wraps in a narrow terminal; opening a wrapped
  copy gave "This link has expired" for a valid ticket (hash and expiry checked;
  a plain GET of the full link returned ready). Older users and kiosks will hit
  this. Follow-up: a shorter link or a copy control. Not changed.
- The admin list has no search box. It filters by `mobile` only through the
  address, and not by application number, so an officer must page through lists
  to find a case. The assistant is unaffected (`officer_get_application` takes the
  number). Follow-up task proposed. Not changed.
- No SMS is sent on an officer decision, on either channel. This matches the
  handout portal and the spec (F8 has none; FR-C7 covers submission only).
  Deemed approval does send one.
- Claude Code could not bind its default OAuth callback port 42227 (`EADDRINUSE`)
  although nothing listened on it and it is outside the IPv4 reserved ranges.
  Fixed client-side with `"oauth": {"callbackPort": 43101}` / `43102`. Not a portal issue.
- `/export` was typed with a leading space twice and went to the assistant as
  text; the session record was used instead.
- Confounds: the owner's global `CLAUDE.md` loaded into the client (`--bare`
  needs an API key); `/clear` was not run, so the officer conversation kept the
  citizen context; the facts card was pasted in one message. A one-off run, not a
  pass rate.

## T12 results (30 October 2026)

Owner-approved Docker run: `docker compose -p sewasetu-t12 --env-file
local-data/t12/t12.env -f infrastructure/compose.yaml up -d --build`, a new
project with new volumes (`sewasetu-t12_pgdata`, `_uploads`, `_applogs`),
`SMS_SIMULATED=true`, cutoff `2026-10-01 00:00`, random throwaway secrets in the
git-ignored env file. Outputs are in `local-data/t12/`.

| Check | Result |
|---|---|
| Build and start | Exit 0. Build warnings only: one PyPI download retried and succeeded; pip-as-root and high-UID `useradd` notices |
| Services | db healthy, app healthy (image healthcheck), scheduler and smsgw up. db became healthy after the seed load finished, then app and scheduler started |
| Scheduler start-up run | `deemed_approval_completed count=700`, then `housekeeping_completed` with all counts 0. Database: PENDING 0, DEEMED_APPROVED 9,700 (was 9,000); 9,700 `DEEMED_APPROVED` audit rows by `system:rtps-cron` |
| `infrastructure/smoke.py http://localhost:8000` | 7 checks, 0 failed: healthz, metadata issuer, both protected-resource documents, both 401 Bearer challenges, dashboard 200 |
| Bindings | `127.0.0.1:8000` and `[::1]:8000` both return `{"status":"ok"}`; this machine's LAN address refuses port 8000 |
| Web proof upload (`local-data/t12/upload_check.py`, synthetic mobile 9801200001 absent from the seed) | Captcha, OTP request, OTP read from the simulated SMS panel, OTP accepted, PDF uploaded, redirected to the declaration. Stopped before submission: no application created. The file is written by uid 10001 (`sevasetu`) under an opaque name |
| Logs (814 lines, all services) | No error, exception or traceback; no OTP text or 6-digit code in the app or gateway logs |

Found, not changed: the SMS simulator's access log records full mobile numbers
(`GET /api/messages?to=...`). The simulator is internal to test deployments;
it is noted for the deployment review.

Not run in T12: submission and officer decision through the stack (T13), HTTPS
override (T19).

## T12 preparation and open-item fixes (27 October 2026)

- `infrastructure/smoke.py`: stdlib-only, read-only checks (health, OAuth metadata, both protected-resource documents, 401 challenges, dashboard; for HTTPS also redirect, HSTS and port 8000 closed). Tested against a real loopback server on the SQLite fixture (`tests/test_smoke.py`)
- `compose.yaml`: app on `127.0.0.1` and `[::1]` port 8000 only; passes `SMS_SIMULATED` (default `false`) and the cutoff; db `start_period` 300 s. The `[::1]` binding works on Docker Desktop (T12, 30 Oct)
- `compose.eval.yaml` + `docs/EVALUATION-STACK.md`: synthetic `sewasetu_eval_local` database without seed, gateway on `127.0.0.1:8025` for the harness's SMS check, scheduler not started, issuer and blocks fixed
- Housekeeping removes a proof before its row; a failed removal keeps the row for the next run
- Flask's unhandled-error log replaces the upload ticket with `REDACTED`
- Fresh-context code review: no Critical; 2 Important (stale docs; IPv6 loopback) and the suggestions fixed with tests
- Full suite 602 passed, 1 skipped (195.10 s); compile exit 0; `python -m evaluations` 61 passed

## T11 results (30 October 2026)

Owner-approved Docker run: Compose project `sewasetu-verify`, only `db` and
`db_upgrade` started, new volumes `sewasetu-verify_pgdata` and
`sewasetu-verify_pgdata_upgrade`, `db` on `127.0.0.1:55432` only. No other
project, volume or database was touched; nothing was removed. Outputs are in the
git-ignored `local-data/t11/out/`.

| Run | Result |
|---|---|
| Fresh: `database/schema.sql` + `database/seed/seed.sql` (init scripts) | Init log has no errors; healthy. `facts.sql`: every value in [schema.md](spec/schema.md) §6 matches (100,000 / 100,000 / 199,300 rows; statuses; blocks; dates; 3,083 under 60 with the same split; 0 duplicates; 16,576 bad IFSC, all `UTBI0PUR2819`; 300 non-ASCII names). `uq_app_application_no` exists from `schema.sql`; migration 006 then exits 0 with "already exists, skipping" |
| Upgrade: handout `app/schema.sql` + `seed/seed.sql`, then 001-006 | Init log has no errors. All six migrations exit 0 under `ON_ERROR_STOP`; 002's grant revocation updates 0 rows (the seed has no refresh grants) |
| Schema comparison | `fingerprint.sql` on both: 139 items each, `diff` empty. `facts.sql` output identical on both |
| Gates, first run (`sewasetu_eval_t11_gates`) | 4 passed, 2 failed (officer race, web/MCP race). Cause: every gate submitted the same bank account and DOB, so after the first gate's PENDING application the later ones were correctly refused as `duplicate_beneficiary` (BR-7, added after the gates were written). Product code unchanged |
| Fix in `tests/integration/postgres.py` | `_data()` takes a per-gate bank account. New gate: web (mobile A) and MCP (mobile B) race to submit the same person; exactly one application and one SUBMIT audit row, and the loser gets the beneficiary refusal. Different mobiles take different per-mobile locks, so only `active_beneficiary`'s per-account lock can serialise them. Not seen failing with the lock removed |
| Gates, second run (`sewasetu_eval_t11_gates_2`) | 7 passed in 5.76s |
| T9 rule checks on the seeded fresh db (`local-data/t11/rule_checks_pg.py`, read-only transaction) | Correct results for an under-60 Sonari case, a past-limit PENDING Rajapara case, an APPROVED Khelua case and a non-ASCII-name case. The seed has no duplicates, so the failed same-person and same-mobile paths, and the NULL ordering they use, were not exercised on PostgreSQL |
| Full suite and compile after the gate fix | 602 passed, 1 skipped (symlink test) in 133.06s; compile exit 0 |

Not run in T11: the app and scheduler containers (T12).

### T11 preparation (27 October 2026)

- Seed facts recomputed from the COPY data of `database/seed/seed.sql` with a
  stdlib script (kept outside the repository): every value in
  [schema.md](spec/schema.md) §6 matches. `seed/seed.sql` (handout) has the same
  SHA-256 (`8f5a4a87...0bbf4b`).
- The handout `app/schema.sql` differs from `database/schema.sql` only by what
  migrations 001-006 add (read by diff; to be confirmed by comparing both
  databases' column, index and constraint lists on PostgreSQL).
- Fixed: the `db` healthcheck probed the Unix socket, which the image's
  first-start schema and seed load already serves, so the app and scheduler could
  start mid-load. It now probes `127.0.0.1` (regression test in `tests/test_ops.py`,
  seen failing first). Not yet observed on a container.
- Full suite 580 passed, 1 skipped (146.56 s); compile exit 0; gates collect 6.
- Verification files (git-ignored) in `local-data/t11/`: a Compose override for
  project `sewasetu-verify` (fresh `db` with loopback port 55432, handout-style
  `db_upgrade`), `facts.sql`, `fingerprint.sql` and random throwaway secrets.

## Overnight run (27 October 2026, uncommitted)

Owner-authorised run of T18, T19, T14 (offline parts), T15 and T16 without
pausing between tasks. No Git writes, Docker, servers, browser, network, package
installs or model spend.

| Task | Change | Not run |
|---|---|---|
| T18 (D11) | `jobs/housekeeping.py`: OTPs, OAuth requests and codes after 24 h; refresh rows 30 days after expiry or revocation; counters after 7 days; document rows 24 h after expiry, with their file only if it has an opaque proof name, lies directly in `UPLOAD_DIR` (real path, no symlink) and no application or remaining document names it. Rows are kept when the upload directory is missing. Runs after deemed approval, in its own `try`; logs counts only. The Compose scheduler now gets `UPLOAD_DIR` and the uploads volume | Symlink test (skipped here); scheduler on PostgreSQL in Compose |
| T19 (D8) | `compose.https.yaml` (Caddy only on 80/443, app port reset, Caddy at a fixed address that is the app's only trusted proxy, explicit `SMS_SIMULATED`), `Caddyfile` (HSTS, upload tickets and Referer removed from the access log), `.env.example`, `backup.sh` (dump and upload archive, 7 days, optional `age` encryption), `docs/DEPLOYMENT.md` | `docker compose ... config` (human-run); every runbook command; Caddyfile syntax; `!reset` needs Compose 2.24.4+ |
| T14 | `evaluations/model/`: OAuth sign-in helper (OTP from the Simulated SMS panel), guards (loopback target matching the advertised issuer, `sewasetu_eval_*` database with only synthetic mobiles, the app's sign-ins visible in that database), runner, Claude Code adapter, CLI requiring `--approve-model-spend`; `model_report.py` validates and writes report v2 | Live P1 run, cost and turns; `--max-turns` is not listed by `claude --help` 2.1.310 |
| T15 | 13 model personas (P1-P10, O1-O3) with per-run synthetic mobiles and accounts, insert-only fixtures and 27 deterministic checks; a silent assistant fails every persona | Fixtures and checks on PostgreSQL |
| T16 | `/eval-dashboard` shows both suites with separate pass rates, people with per-run results, conversations, checks, findings and method; invalid or missing reports show nothing from the file; each file is validated once per version | 320 px and keyboard check in a browser |

Review (fresh context, both agents ran on 27 Oct): the code reviewer requested
changes (4 Important, no Critical); the security auditor found no Critical or
High, 3 Medium, 4 Low. Fixed, each with a regression test:

- The harness defaulted to `127.0.0.1` while the stack's issuer is `localhost`, so every sign-in would fail. It now defaults to `localhost` and checks the advertised issuer.
- Nothing proved the app wrote to the checked database. Each sign-in must now appear in it, or the suite stops.
- The OTP/password check failed correct answers (status-page help, "PIN code").
- The restore-drill file counts could never match.
- The public dashboard re-validated up to 2 MB per request. It is now cached per file version, and `RecursionError` is handled.
- Backups hold the signing key unencrypted. `age` encryption was added, with runbook warnings.
- Redaction hid application numbers and missed spaced or `+91` phone numbers.
- Word checks matched inside other words.
- Process timeouts were recorded as the wrong failure.
- An authorize error redirect was followed off the target.
- The assistant inherited the repository's `CLAUDE.md`; it now runs in a private working directory.
- The SMS check did not wait for messages in transit.
- The runbook gained a note on the `172.31.0.0/16` (AWS) subnet.

Open, not changed:

- Caddy's error log (`http.log.error`, for example on a 502) can still record an upload path; the access-log filter does not cover it. Flask's exception log is redacted (27 Oct, below).
- Proofs held only in a browser session, or saved before a failed ticket transaction, are never swept.
- Rotating the signing key is not scripted.
- Housekeeping's `LIKE` reference check scans `applications` once per expired document (daily job; accepted). The row-before-file order is fixed (27 Oct, below).
- The 10-minute run limit is checked between model calls, so a run can exceed it by up to one 300 s call.
- Fixed 27 Oct (below): the base `compose.yaml` publishing 8000 on all interfaces; no compose file for the evaluation stack.
- The officer queue holds no seeded case after the first scheduler run, and no new case can be filed after the deadline: see T21b.

TDD note: the v2 validator was written before its tests, and the T15 tests were
written first but not run red before the code. Every other slice was seen to
fail first.

## Phase 3 officer help (27 October 2026, uncommitted)

| Task | Change |
|---|---|
| T9 (TR-O1, D6) | `officer_get_application` returns `checks`: age at submission (60+), age proof attached, other live application for the same bank account and date of birth, other live application for the same mobile, within the decision window. Each has `name`, `passed` (`null` when not applicable or not recorded) and a plain label. Computed read-only by `portal.rule_checks`; labels carry no mobile, bank or birth details; other applications are named by number (at most ten) only in the viewer's blocks and otherwise counted. Server instructions tell the assistant to report failed checks and not to recommend a decision from them |
| T10 (FR-P4) | `/admin/application/<id>` shows the same checks with a symbol and text (&#10003; / &#10007; / &ndash;) and a formatted decide-by time. Past the cutoff the decision form is replaced by the deemed-approval notice; the server-side refusal is unchanged. `portal.can_decide` is now the one rule used by the tool, the page and the checks |

A fresh-context code review approved the change (no Critical or Important
findings) and a security audit found nothing Critical, High or Medium. Fixed
from both: duplicate labels capped at ten named numbers (Low); check-symbol
styles scoped to the list; one shared `can_decide`; tests added for the window
boundaries, plural and mixed duplicate labels, unrecorded mobile and submission
time, and the not-applicable symbol. Recorded in DECISIONS: the count of live
applications outside the viewer's blocks is disclosed, never their details, and
the tool (pilot blocks) can count a duplicate the portal (all granted blocks)
names.

Accepted, not changed: the duplicate queries repeat the `active_beneficiary` /
`active_application` predicates rather than sharing them (those take locks and
`LIMIT 1`); NULL `submitted_at` ordering of named numbers differs between
PostgreSQL and SQLite. Run on PostgreSQL in T11 against seed cases; the
duplicate-found paths were not exercised there (the seed has no duplicates).

320 px check (27 Oct, Playwright MCP, owner-approved for this check only): passed;
T10 closed. Two case pages were rendered from the Flask test client on the
synthetic SQLite fixture into static HTML with `portal.css` inlined: an open case
(decision form, "Decide by 11 Nov 2026, 10:30") and the same case past the
15-day limit (deemed-approval notice, no decision form, only the sign-out form).
Both show two passed and two or three failed checks, one wrapping to three lines.
No app, server or Docker was started and nothing was signed in to. The MCP blocks
`file:` URLs, so each file's HTML was written into a blank page with
`document.write`. At a 320 px viewport, measured in the DOM: document
`scrollWidth` equals the viewport (320 without a scrollbar, 305 with one), no
element extends past it, wrapped check lines line up under the text (hanging
indent), symbols are 24 px wide in green (&#10003;) or red (&#10007;), and the
decision inputs and buttons fit the width (buttons 44 px high). Screenshots were
checked by eye. No layout change was needed.

## Phase 2 tester path (27 October 2026)

| Task | Change |
|---|---|
| T6 (D1) | `SMS_SIMULATED` / `SMS_SIMULATED_IMPORTED_BEFORE`; startup refuses simulated mode without the cutoff or with a gateway other than the internal simulator. `/verify` shows the Simulated SMS panel for the session's pending mobile only (last 10 minutes, newest first, masked number, manual refresh); withheld for imported numbers (application before the cutoff, of unknown date, or without proof); gateway faults leave the OTP page working; `/verify` is `no-store` |
| T7 (D1) | Same panel on `/status/verify` and the citizen OTP step of `/oauth/login` (bound to the session's request row, never a URL parameter; none for officers); test-deployment banner on every portal page in simulated mode; OTP inputs labelled; a blank OTP no longer resets the assistant sign-in |
| T8 (D4) | `POST /agent-upload/<ticket>` works without a browser session; only that endpoint is exempt from CSRF. Browsers get HTML; other clients get short plain text with the same messages. Used or expired links return 404 "This link has expired..." in both channels (ui_spec 5.2); bodies over the 6 MB limit get the size message. Upload instructions describe the direct route (TR-C3) |

Checkpoint 2 is covered by `tests/test_tester_path.py`, run in-process over ASGI:
OAuth sign-in using only the panel, sessionless upload, MCP submission, then
database row, SUBMIT audit and "application received" SMS checked. It is not a
run against containers or a real MCP client (T12, T13).

A fresh-context code review and a security audit were run. The code review's two
Important findings (blank OTP reset the sign-in; over-limit uploads got a bare
413 page) were fixed with regression tests. The audit found nothing Critical,
High or Medium. Fixed from both: proof-less records count as imported, so a
cutoff set too early cannot open imported accounts; simulated mode only with the
internal simulator; strict ASCII digits; the pending mobile is dropped after a
successful `/verify`; quoted upload example with a file-name confirmation;
an "expired after upload" hint; an empty-inbox message; malformed gateway replies
handled; extra tests for the client-side number filter, the status page for
imported numbers, timezone-aware cutoffs and the OAuth 429 path.

Accepted, not changed: in simulated mode the OTP page reveals whether a number
is imported (inherent to D1: new numbers see messages, imported ones never do);
each panel render calls the gateway (simulated mode only); an unreferenced proof
file can remain if a transaction fails after the file is written (T18
housekeeping); Werkzeug's default error pages (CSRF 400, 404) carry no banner;
`infrastructure/compose.yaml` does not yet pass the two new variables (T12).

## Phase 1 correctness gaps (27 October 2026, uncommitted)

| Task | Change |
|---|---|
| T1 (D5) | `citizen_submit_application` sends the web form's "application received" SMS after commit; any notification fault is logged, never reported as a failed submission |
| T2 (D12) | `monthly_amount_rupees` in `policy.ini`; used by `citizen_scheme_info`, `/` and `/about` |
| T3 (D9) | Signing-key creation under a transaction-scoped advisory lock with re-check in a fresh transaction |
| T4 (D10) | Migration 006 and `schema.sql`: unique index `uq_app_application_no` |
| T5 | Tests publish the persona report under `tmp_path`; only `python -m evaluations` (`--publish-evaluation-report`) writes `evaluations/reports/latest.json`; a session guard fails any test run that rewrites it |

An independent code review (fresh context) approved with no Critical or
Important findings. Its suggestions were applied: post-commit SMS faults
contained, isolation-independent key re-check, the PostgreSQL gate fails rather
than skips on a non-empty table, a narrower hard-coded-amount check, a
duplicate-finder note in migration 006, and idempotence and duplicate-beneficiary
tests. Not changed: amount passed per render call rather than a context processor.

## Work completed on 23 October 2026

Each slice was committed separately after the full suite passed.

| Commit | Change |
|---|---|
| `82e2d13` | Named block officers with block-scoped portal and MCP access; sign-in lockout |
| `b28dda8` | Decisions refused once deemed approval applies; reasons required in both channels |
| `f45eacd` | One live application per beneficiary (bank account + DOB); unique application numbers; form-choice validation |
| `ef87d75` | Typed, annotated MCP tools with instructions, structured output and `isError` refusals; SSP-number lookup; tools off the event loop |
| `a739614` | Access tokens bound to their grant (immediate sign-out); per-client OTP/registration limits; consent shows redirect host |
| `e4742c1` | `/healthz`; non-root containers with healthchecks and proxy headers; compose restart policies; phone-friendly pages |

## Independent review of those commits

A security review and a functional review were run with fresh context over
`167ac06..e4742c1`. Findings were reproduced before fixing; each fix has a
regression test.

| Finding | Severity | Outcome |
|---|---|---|
| SMS simulator inbox (citizen OTPs) readable by any named officer, including disabled ones | High | Fixed: department account only |
| Five wrong passwords from anyone locked out the real officer | Medium | Fixed: lockout per username and address, plus a 100-failure per-username ceiling |
| Block officer could revoke department program tokens | Medium | Fixed |
| `null` optional arguments rejected by the SDK | Required | Fixed |
| Registration limit could block hosted assistants sharing provider addresses | Required | Raised to 300 per hour per address |
| OTP cooldown refusals counted against the kiosk allowance | Required | Fixed: only issued OTPs count |
| Overdue undecidable cases at the top of the officer queue | Optional | Fixed: decidable cases first |
| `ADMIN_USERNAME` longer than audit columns | Optional | Rejected at startup |

Accepted and documented, not changed: per-client limits depend on correct
`FORWARDED_ALLOW_IPS`; the beneficiary check reveals whether a bank account and
date of birth hold a live application; `application_no` had no database unique
constraint (added 27 Oct, migration 006); citizens may withdraw after the 15-day limit until the job runs;
citizen status reads cover all blocks (owner to confirm against the pilot scope).
Named volumes created under the earlier root-run image may need their ownership
changed before uploads work under the non-root image (not verified).

## Requirement sources

The Director's note was transcribed on 23 October 2026 (FFmpeg 9 `whisper`
filter, whisper.cpp `ggml-large-v3-turbo-q5_0`) and edited for obvious
mis-hearings into [director-note.md](reference/director-note.md). Requirements
it adds are tracked in [TASKS](TASKS.md). The model file and raw transcript are
kept in the ignored `local-data/` directory.

## Repository housekeeping

The superseded layout and review scratch are archived under
`local-data/previous-layout` and `local-data/review-fixtures`, with a
pre-restructure backup at `local-data/backups/before-architecture-cleanup.zip`.
No files were deleted during restructuring.

## Not yet verified

- HTTPS override, Caddy, backups, restore drill and the runbook (T19, human-run)
- `/eval-dashboard` in a browser at 320 px (T16)
- Container build and startup on the deployment VM (verified locally on Docker Desktop in T12)
- NFR-2 on the VM, write speed and load (reads measured locally on the full seed, 30 Oct)
- External MCP clients other than Claude Code (Claude Code completed both sign-ins locally in T13)
- Deployment, reverse-proxy address forwarding and a real messaging gateway

Synthetic SQLite tests do not establish PostgreSQL locking, concurrency or
deployment readiness. Known production follow-ups are listed in
[TASKS](TASKS.md) and [ARCHITECTURE](ARCHITECTURE.md).
