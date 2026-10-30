# Task list

Plan, schedule and rationale: [plan.md](plan.md). Requirements referenced as
FR-/BR-/TR-/D- identifiers are defined in [docs/spec/](../docs/spec/).

Standard checks for every code task (run from the repository root):

- Tests: `.\.venv\Scripts\python.exe -m pytest -q --tb=short`
- Compile: `.\.venv\Scripts\python.exe -m compileall -q src services evaluations tests`
- Scripted scenarios (MCP changes): `.\.venv\Scripts\python.exe -m evaluations`

**Human-run** marks steps the owner executes (Docker, VM, model spend, Git). The
agent supplies exact commands and reviews the output. Approval covers only the
named command.

---

## Phase 1: Correctness gaps

## T1: Assistant submission sends the "application received" SMS

**Description:** The web channel sends "Sewa Setu: application SSP... received..."
after submission; `citizen_submit_application` sends nothing but tells the
assistant "An SMS confirms it." Send the same text after the transaction commits,
through the shared `portal.send_sms` (FR-C7, TR-C1, D5).

**Acceptance criteria:**
- [x] A successful assistant submission sends exactly one SMS with the web channel's text to the signed-in mobile, after commit
- [x] A refused submission sends no SMS
- [x] An SMS gateway failure does not fail the submission (logged, as on the web)

**Verification:**
- [x] New tests in `tests/test_citizen.py` (sent once; not sent on refusal; gateway failure tolerated); full suite passes

**Dependencies:** None
**Files:** `src/sevasetu/mcp/citizen.py`, `tests/test_citizen.py`
**Scope:** XS

## T2: Pension amount read from policy by assistant and portal

**Description:** Rs 250 is hard-coded in `citizen_scheme_info` and in `about.html`.
Add `monthly_amount_rupees = 250` to `policy.ini`, load it into `PensionPolicy`,
and use it in both places (FR-C2, TR-C2, D12).

**Acceptance criteria:**
- [x] `policy.ini` holds the amount; `citizen_scheme_info` and `/about` show the loaded value
- [x] No other literal `250` remains for the pension amount in `src/`

**Verification:**
- [x] Test that both outputs follow a changed policy value; full suite passes

**Dependencies:** None
**Files:** `src/sevasetu/domain/policy.ini`, `src/sevasetu/domain/pension.py`, `src/sevasetu/mcp/citizen.py`, `src/sevasetu/web/templates/about.html`, `tests/test_shared.py`
**Scope:** S

## T3: Signing-key creation serialised

**Description:** `signing_key()` can leave two processes caching different keys
when both start with an empty `oauth_keys` table, because `created_at` is set
before commit. Take a transaction-scoped advisory lock, re-check, insert, commit,
then read the oldest row (D9).

**Acceptance criteria:**
- [x] Concurrent first calls produce one row and the same `kid` in every caller
- [x] Existing-key path unchanged (no lock taken when a key exists)

**Verification:**
- [x] Regression test with concurrent callers on the SQLite fixture (lock call asserted); an extra gate in `tests/integration/postgres.py` for real concurrency (run in T11)

**Dependencies:** None
**Files:** `src/sevasetu/auth/oauth.py`, `tests/test_shared.py`, `tests/integration/postgres.py`
**Scope:** S

## T4: Migration 006, unique application number

**Description:** Add `database/migrations/006_application_no_unique.sql` and the
same index to `database/schema.sql` (D10). The seed has no duplicates
([schema.md](../docs/spec/schema.md) §6).

**Acceptance criteria:**
- [x] Migration is idempotent (`IF NOT EXISTS`) and changes no data
- [x] `schema.sql` and the migration define the same index name

**Verification:**
- [x] Test asserting the index statement exists in both files; full suite passes. Applied on PostgreSQL in T11

**Dependencies:** None
**Files:** `database/migrations/006_application_no_unique.sql` (new), `database/schema.sql`, `tests/test_integrity.py`
**Scope:** XS

## T5: Test suite no longer rewrites the committed evaluation report

**Description:** Running the default test suite rewrites
`evaluations/reports/latest.json` (observed 26 Oct: the timestamp changed). Tests
must write to a temporary path; only `python -m evaluations` publishes.

**Acceptance criteria:**
- [x] `git status` shows no change to `evaluations/reports/latest.json` after a full test run
- [x] `python -m evaluations` still writes the report

**Verification:**
- [ ] Full suite run followed by `git status --short` (read-only) — suite verified by file hash (unchanged); `git status` stays `M` until the owner restores the file once

**Dependencies:** None
**Files:** `tests/test_evals.py`, `evaluations/runner.py` (only if the path is hard-coded there)
**Scope:** XS

### Checkpoint 1
- [x] Full suite and scripted scenarios pass; compile check clean
- [ ] Owner reviews the diff

---

## Phase 2: Testers can complete the citizen path

## T6: Simulated SMS panel on the web apply OTP page

**Description:** Implement D1 for `/verify`: when `SMS_SIMULATED=true`, fetch
messages for the session's pending mobile from the internal gateway
(`/api/messages?to=`), keep the last 10 minutes, and render the panel
([ui_spec.md](../docs/spec/ui_spec.md) §5.1). No panel for mobiles holding an
application submitted before `SMS_SIMULATED_IMPORTED_BEFORE`. Startup fails if
`SMS_SIMULATED=true` without that setting.

**Acceptance criteria:**
- [x] Panel shows only the session mobile's messages; nothing when the flag is off
- [x] No panel for an imported number; message says the code goes by SMS only
- [x] Another browser session cannot see the messages (no session, different mobile)
- [x] Gateway unavailable: OTP page still works; panel says messages are unavailable

**Verification:**
- [x] New `tests/test_simulated_sms.py` covering each criterion with a stub gateway; full suite passes

**Dependencies:** None
**Files:** `src/sevasetu/config.py`, `src/sevasetu/auth/simulated_sms.py` (new), `src/sevasetu/web/citizen.py`, `src/sevasetu/web/templates/_simulated_sms.html` (new) and `verify.html`, `tests/test_simulated_sms.py` (new)
**Scope:** M

## T7: Panel on OAuth and status OTP pages, test-deployment banner

**Description:** Reuse T6's component on `/oauth/login` (citizen OTP step, keyed
to the OAuth request's pending mobile) and `/status/verify`. Add the banner to
`base.html` in simulated mode ([ui_spec.md](../docs/spec/ui_spec.md) §5.4).

**Acceptance criteria:**
- [x] A tester completes assistant sign-in using only the panel
- [x] The panel is bound to the OAuth request in this browser's session, never to a URL parameter
- [x] Banner appears on every page only in simulated mode

**Verification:**
- [x] Tests: OAuth login renders the right messages; other request IDs rejected; banner on/off; full suite passes

**Dependencies:** T6
**Files:** `src/sevasetu/auth/oauth.py`, `src/sevasetu/web/citizen.py`, `src/sevasetu/web/templates/oauth_login.html`, `src/sevasetu/web/templates/base.html`, `src/sevasetu/web/static/css/portal.css`, `tests/test_simulated_sms.py`
**Scope:** M

## T8: Direct proof upload through the ticket link

**Description:** Implement D4: `POST /agent-upload/<ticket>` accepts a multipart
upload without a browser session; the ticket is the credential. Exempt only this
path from CSRF. Browser responses unchanged; non-browser responses are short plain
text with the same messages. Update the upload page states
([ui_spec.md](../docs/spec/ui_spec.md) §5.2) and the tool's instructions (TR-C3).

**Acceptance criteria:**
- [x] `curl -F document=@proof.png <upload_url>` attaches the proof; preview then succeeds
- [x] Ticket single use, 10-minute expiry, size and content checks unchanged
- [x] CSRF still enforced on every other POST route

**Verification:**
- [x] Tests: sessionless upload succeeds; reuse refused; expired refused; bad file refused; CSRF on another route still enforced; full suite passes

**Dependencies:** None (no file shared with T6 or T7)
**Files:** `src/sevasetu/web/security.py`, `src/sevasetu/web/documents.py`, `src/sevasetu/documents.py`, `src/sevasetu/web/templates/agent_upload.html`, `tests/test_agent_upload.py` (new)
**Scope:** M

### Checkpoint 2
- [x] Scripted end-to-end test: OAuth sign-in via the panel, sessionless proof upload, submission, SMS present
- [x] Full suite and scripted scenarios pass
- [ ] Owner review

---

## Phase 3: Officer help

## T9: Rule checks in `officer_get_application`

**Description:** Add `checks[]` (TR-O1): age at submission 60+, proof attached,
other live application for the same bank account and DOB, other live application
for the same mobile, within the decision window. One shared function used by the
tool and (T10) the admin page. Read-only (D6).

**Acceptance criteria:**
- [x] Each check has `name`, `passed`, plain `label`; values correct for fixtures covering pass and fail of every check
- [x] No masked field is unmasked by a label (other applications shown by application number only)

**Verification:**
- [x] Tests in `tests/test_officer.py`; MCP output schema test still passes; full suite passes

**Dependencies:** None
**Files:** `src/sevasetu/portal.py`, `src/sevasetu/mcp/officer.py`, `tests/test_officer.py`
**Scope:** S

## T10: Rule checks and deemed-approval notice on the admin case page

**Description:** Render the same checks on `/admin/application/<id>`; show the
decide-by date; past the cutoff, show the deemed-approval notice instead of the
decision form (FR-P4).

**Acceptance criteria:**
- [x] Same check results as the officer tool for the same case
- [x] No decision form past the cutoff; server-side refusal unchanged
- [x] Text plus symbol; readable at 320 px

**Verification:**
- [x] Template tests; full suite passes; manual 320 px check with browser approval (Playwright MCP, 27 Oct, static renders of an open and a past-limit case; see STATUS)

**Dependencies:** T9
**Files:** `src/sevasetu/web/admin.py`, `src/sevasetu/web/templates/admin_view.html`, `src/sevasetu/web/static/css/portal.css`, `tests/test_officers.py`
**Scope:** S

---

## Phase 4: Runtime verification (Lane B)

## T11: PostgreSQL: fresh init with seed, upgrade path, gates

**Description:** Prove the system of record on PostgreSQL 15. Three runs, each on
its own new volume or database so nothing existing is touched.

**Acceptance criteria:**
- [x] Fresh: `schema.sql` + seed load; counts match [schema.md](../docs/spec/schema.md) §6; migration 006 applies
- [x] Upgrade: handout `app/schema.sql` + seed, then 001 to 006 in order, without error
- [x] Gates: `tests/integration/postgres.py` passes on an empty `sewasetu_eval_*` database, including the T3 gate

**Verification:**
- [x] **Human-run** commands supplied at task start (Compose project name `sewasetu-verify`, new volumes, no `down -v`); outputs recorded in STATUS.md

**Dependencies:** T3, T4; Docker approval
**Files:** `docs/STATUS.md`; schema fixes only if a run fails
**Scope:** S (agent)

## T12: Local Compose stack with smoke script

**Description:** Start the full stack with fresh volumes and `SMS_SIMULATED=true`,
then run a new stdlib-only smoke script: `/healthz`, OAuth metadata, both
protected-resource documents, 401 with `WWW-Authenticate` on both MCP endpoints,
`/eval-dashboard` 200, scheduler start-up run logged, a proof upload works under
the non-root user.

**Acceptance criteria:**
- [x] All services healthy; smoke script passes against `http://localhost:8000`
- [x] Scheduler log shows the start-up run (700 seed PENDING become DEEMED_APPROVED)

**Verification:**
- [x] **Human-run** `docker compose ... up -d --build`, `ps`, `logs`; smoke script output recorded

**Dependencies:** T11, Checkpoint 2
**Files:** `infrastructure/smoke.py` (new), `infrastructure/compose.yaml` (environment entries only), `docs/STATUS.md`
**Scope:** S

## T13: Director's scenario with a real MCP client, locally

**Description:** Claude Code with a small model connects to `/mcp/citizen`, signs
in through the browser using the panel, applies for P1 (widow, 70, Sonari), uploads
proof; then connects to `/mcp/officer` as the tester officer and approves with a
reason (F2, F8).

**Acceptance criteria:**
- [x] Application PENDING then APPROVED, `decided_by` the officer, reason in audit, SMS sent; visible on the status and admin pages
- [x] Citizen token refused on `/mcp/officer` from the same client
- [x] Tool calls and turns per step recorded; friction points listed

**Verification:**
- [x] **Human-run** client session (browser sign-in by the owner); SQL checks; STATUS.md updated

**Dependencies:** T12
**Files:** `docs/STATUS.md`; server fixes get their own task
**Scope:** S (agent)

### Checkpoint 3
- [ ] PostgreSQL gates pass; stack healthy; Director's scenario passes locally
- [ ] Owner approves model spend before Phase 5

---

## Phase 5: Model evaluations and dashboard

## T14: Harness with real OAuth sign-in and one persona

**Description:** Build `evaluations/model/` per [trd.md](../docs/spec/trd.md) §9.2:
HTTP sign-in helper, Claude Code assistant and persona-simulator invocation,
sessionless proof upload, database checks, report v2 writer and validator
([schema.md](../docs/spec/schema.md) §8.2). Run P1 once to measure cost and turns.

**Acceptance criteria:**
- [x] One command runs P1 end to end against the local stack and writes a valid v2 report (30 Oct 2026, see STATUS; needs `PYTHONPATH=src`)
- [x] Refuses non-loopback targets and unmarked databases (offline tests; marker = `sewasetu_eval_*` name and no application outside the `600000xxxx` range)
- [x] Validator rejects tokens, tickets, OTP texts, document paths and non-synthetic mobiles (offline tests)

**Verification:**
- [x] Offline tests (sign-in helper against the real Flask OAuth server over `httpx.WSGITransport` and with `httpx.MockTransport`; validator accept and reject cases; runner with scripted fakes); full suite passes (27 Oct 2026)
- [x] **Human-approved** live run; turns reported to the owner (30 Oct 2026). `--max-turns` accepted by 2.1.312 although `--help` does not list it
- [ ] Full cost reported: **assistant side only** (USD 0.0201). The persona side was not counted in that run; fixed, and measured on the next approved run

**Dependencies:** Checkpoint 3 (offline parts built ahead of it)
**Files:** `evaluations/model/{__init__,safety,signin,checks,runner,claude_code,__main__}.py` (new), `src/sevasetu/evaluation/model_report.py` (new: v2 validator and writer, packaged for the dashboard), `src/sevasetu/evaluation/report.py` (`load_personas(suite)`), `src/sevasetu/evaluation/personas.json` (P1), `tests/test_model_eval.py` (new)
**Scope:** M

## T15: Persona suite P1-P10, O1-O3

**Description:** Write persona cards with facts, opening lines and fixtures
([trd.md](../docs/spec/trd.md) §9.3, [schema.md](../docs/spec/schema.md) §8.1),
and their database and transcript checks.

**Acceptance criteria:**
- [x] Every persona has name, age, village, block, manner, goal and required end state (13 cards, schema test)
- [x] Fixtures create only synthetic rows in the eval database (fixture tests on the SQLite fixture; per-run mobiles `600000` + persona, run and slot digits, accounts, `SSP269...` numbers)
- [x] Each persona's checks are deterministic SQL or transcript assertions (registry in `checks.py`; a silent assistant fails every persona). Word checks (`required_words`) are case-insensitive substring tests: deterministic, but a heuristic for "explained the rule"

**Verification:**
- [x] Persona schema test; fixture tests; full suite passes (27 Oct 2026)
- [x] Fixtures and checks on PostgreSQL in a `sewasetu_eval_*` database (30 Oct 2026, T15 run, see STATUS)

**Dependencies:** T14
**Files:** `src/sevasetu/evaluation/personas.json`, `evaluations/model/checks.py` (new), `evaluations/model/fixtures.py` (new), `evaluations/model/runner.py`, `evaluations/model/claude_code.py`, `evaluations/model/__main__.py`, `tests/test_model_eval.py`
**Scope:** M

## T16: `/eval-dashboard` v2

**Description:** Render both reports as specified in
[ui_spec.md](../docs/spec/ui_spec.md) §6, including findings and method.

**Acceptance criteria:**
- [x] Shows model and scripted suites with separate pass rates; per-run conversations and checks (rendering tests)
- [x] Missing or invalid report shown as not run; nothing from an invalid file appears (missing, malformed JSON, wrong shape, oversized and five tampering cases)
- [ ] Usable at 320 px: **not run** in a browser (no browser overnight). Static only: tables scroll inside `.table-scroll`, turns stack, long text wraps, smallest font 15 px, 44 px summaries and links
- [x] Pass/fail in text (&#10003; Passed / &#10007; Failed, never colour alone)

**Verification:**
- [x] Rendering tests (valid, missing, tampered); full suite passes (27 Oct 2026)
- [ ] Manual 320 px and keyboard check with browser approval: **not run**

**Dependencies:** T14 (report shape)
**Files:** `src/sevasetu/web/evaluations.py`, `src/sevasetu/web/templates/eval_dashboard.html`, `src/sevasetu/web/static/css/portal.css`, `src/sevasetu/evaluation/personas.json` (officer goals without case placeholders), `tests/test_evals.py`
**Scope:** M

## T17: Run, fix, re-run, record

**Description:** Run every persona three times. Classify each failure (product
bug, usability, correct refusal, evaluation bug). Fix product and usability
problems without weakening rules, then re-run. Record findings and before/after
pass rates in the report and STATUS.md.

**Acceptance criteria:**
- [x] Both the first and final reports kept; numbers quoted exactly (see STATUS)
- [x] Each fix has a deterministic regression test
- [x] Citizen-suite pass rate reported against the 80% target, met or not (final run: 28 of 30, 93%, met; see STATUS)

**Verification:**
- [x] **Human-approved** suite runs; full suite passes after fixes (628 passed, 1 skipped)

**Dependencies:** T15, T16
**Files:** `src/sevasetu/mcp/citizen.py`, `src/sevasetu/mcp/officer.py`, `evaluations/reports/`, `docs/STATUS.md`
**Scope:** M

### Checkpoint 4
- [ ] Reports valid and shown; findings truthful; full suite passes; owner review

---

## Phase 6: Production hardening and deployment

## T18: Daily housekeeping

**Description:** Implement D11 retention ([trd.md](../docs/spec/trd.md) §5) as a
function the scheduler calls after the deemed-approval run. Unsubmitted proof
files are removed only when no application references the same path and the path
resolves inside `UPLOAD_DIR`.

**Acceptance criteria:**
- [x] Expired OTPs, OAuth requests and codes, old refresh rows, old counters and expired document rows removed per the retention table
- [x] A proof file referenced by an application is never removed; paths outside `UPLOAD_DIR` never touched
- [x] Audit log and applications untouched

**Verification:**
- [x] Tests for each retention rule and both file guards; full suite passes (27 Oct 2026). The symlink guard test is skipped on the development machine (Windows account cannot create symlinks); not run until a Linux or privileged run
- [x] Scheduler run on PostgreSQL in Compose: `housekeeping_completed` with all counts 0 (T12, 30 Oct 2026)

**Dependencies:** None
**Files:** `src/sevasetu/jobs/housekeeping.py` (new), `src/sevasetu/jobs/deemed_approval.py`, `infrastructure/compose.yaml` (scheduler gets `UPLOAD_DIR` and the uploads volume), `tests/test_jobs.py`
**Scope:** M

## T19: Deployment files and runbook

**Description:** Caddy override for Compose (TLS, HSTS, redirect, access log with
`/agent-upload/` paths redacted, app port no longer published), `.env.example`,
host backup script, and `docs/DEPLOYMENT.md`: provisioning, firewall, secrets,
first start, migration 006, tester officer creation, backups and restore drill,
updates, rollback, reboot check (D8, NFR-1, NFR-4).

**Acceptance criteria:**
- [x] Only 80 and 443 published; database and gateway internal (static test `tests/test_deployment.py`, 27 Oct 2026; not yet confirmed by Compose itself)
- [x] `.env.example` lists every required variable with no values (static test against every `${VAR}` in both Compose files)
- [x] Runbook commands match the Compose files exactly (static test: every `docker compose` line uses both files, names a defined service, never removes volumes; referenced files exist)

**Verification:**
- [x] **Human-run** `docker compose -f infrastructure/compose.yaml -f infrastructure/compose.https.yaml config --quiet` exit 0, and `caddy validate` on the Caddyfile passed (31 Oct 2026, T21a)
- [x] Review against the TRD §8 and NFR-1/NFR-4 (static, by the agent)

**Dependencies:** None (start early)
**Files:** `infrastructure/compose.https.yaml`, `infrastructure/Caddyfile`, `infrastructure/.env.example`, `infrastructure/backup.sh`, `docs/DEPLOYMENT.md`, `tests/test_deployment.py` (all new)
**Scope:** M

## T20: Locked Linux requirements for the image

**Description:** Produce `requirements/lock-linux.txt` with hashes inside a
throwaway Python 3.11 container and install from it in the Dockerfile (D14).
Stopgap in place, 30 Oct 2026: `requirements/constraints-linux.txt` pins the tested
versions without hashes; the image build with it has not run.

**Acceptance criteria:**
- [ ] Image installs only from the lock file; two builds give identical `pip freeze`

**Verification:**
- [ ] **Human-run** build twice and compare; full suite still passes locally

**Dependencies:** Docker approval
**Files:** `requirements/lock-linux.txt` (new), `infrastructure/docker/portal.Dockerfile`
**Scope:** S

## T21: VM deployment and public verification

**Description:** Owner deploys with the runbook. Then: smoke script against the
public URL, tester officer created, reports published, Director's scenario
repeated on the public URL with a real client, reboot check, first backup and
restore drill.

**Acceptance criteria:**
- [ ] [prd.md](../docs/spec/prd.md) §8 release criteria hold
- [ ] HTTPS valid; both MCP endpoints and the dashboard reachable from outside
- [ ] Restore drill row counts match

**Verification:**
- [ ] **Human-run**; outputs recorded in STATUS.md

**Dependencies:** T19, T20, Checkpoint 4
**Files:** `docs/STATUS.md`
**Scope:** S (agent)

## T21a: Rebuild and re-check after the release review

**Description:** The release review changed code and images after the final model
run. Rebuild the local stack with the constraints file, run `smoke.py` and
`docker compose ... config`, and repeat P1 and O1 once if the owner approves.

**Acceptance criteria:**
- [x] Image builds with `requirements/constraints-linux.txt`; smoke passes (31 Oct 2026)
- [x] `docker compose -f infrastructure/compose.yaml -f infrastructure/compose.https.yaml config --quiet` exits 0 (31 Oct 2026)

**Verification:**
- [x] **Human-run**; outputs recorded in STATUS.md (31 Oct 2026). P1 and O1 run once: P1 passed; O1 failed when the simulated officer ended the run before confirming (see STATUS)

**Dependencies:** None; before T21
**Files:** `docs/STATUS.md`
**Scope:** S

## T21b: Open cases for the officer test

**Description:** All seeded PENDING cases are deemed approved on first start, and
no application can be filed after 31 Oct 23:59 IST. Before then, the owner files a
few clearly synthetic applications in Sonari and Rajapara on the deployment, so an
assessor's officer assistant has cases to decide. They stand approved 15 days later.

**Acceptance criteria:**
- [ ] Pending cases exist on the deployment before the deadline, in both pilot blocks

**Dependencies:** T21
**Files:** none
**Scope:** XS

### Checkpoint 5
- [ ] Release criteria met on the deployment; owner review

---

## Phase 7: Submission

## T22: Documentation truth pass

**Description:** Make the docs match reality: STATUS (only checks that ran),
ARCHITECTURE (as built), README (configuration incl. new variables), DECISIONS
(append accepted D1 to D14), `docs/TASKS.md` replaced by a pointer to this plan
(D13).

**Acceptance criteria:**
- [ ] Every claim in STATUS cites a command and date
- [ ] No document lists tasks except this plan

**Verification:**
- [ ] Cross-check against STATUS evidence

**Dependencies:** T21
**Files:** `docs/STATUS.md`, `docs/ARCHITECTURE.md`, `docs/DECISIONS.md`, `docs/TASKS.md`, `README.md`
**Scope:** S

## T23: Submission pack

**Description:** One-page design note (three decisions that mattered, one to
change), Loom outline (3 minutes: achievement, two-MCP design, personas and evals,
lessons), tester guide (connecting a client, OTP panel, officer login delivered in
the form only), and submission checklist per `BR§6`. The form has no design-note
field: keep it at `docs/DESIGN-NOTE.md` and name it in the free-text question on
form page 15.

**Acceptance criteria:**
- [ ] Design note fits one page and matches the code
- [ ] Checklist covers every `BR§6` item with value or owner
- [ ] No credentials in any file

**Verification:**
- [ ] Owner read-through

**Dependencies:** T22
**Files:** `docs/DESIGN-NOTE.md`, `docs/DESIGN.md`, `docs/diagrams/`, `local-data/submission-checklist.md` (new, git-ignored: it holds the owner's Loom points, so it stays out of the repo)
**Scope:** S

### Checkpoint 6
- [ ] Owner submits
