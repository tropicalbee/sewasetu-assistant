# Seva Setu Assistant: Product Requirements (PRD)

| | |
|---|---|
| Status | Draft for owner review |
| Date | 26 October 2026 |
| Companion documents | [app_Flow.md](app_Flow.md) · [ui_spec.md](ui_spec.md) · [trd.md](trd.md) · [schema.md](schema.md) · [plan](../../tasks/plan.md) |

## 0. How to read this document

Every requirement carries a source tag. A requirement without one is out of
scope. Tags:

| Tag | Source |
|---|---|
| `DN` | Director's note: [director-note.md](../reference/director-note.md) (audio is authoritative) |
| `BR§n` | Written brief, numbered section: [assignment.md](../reference/assignment.md) |
| `HO` | The supplied handout portal's existing behaviour (`app/app.py`, `app/oauth.py`, `app/config/app.ini`, `about.html`) |
| `AG` | Owner's engineering rules: [AGENTS.md](../../AGENTS.md) |
| `SEED` | Evidence measured in the supplied 100,000-row seed (`database/seed/seed.sql`) |
| `DER` | Derived: needed to meet a tagged requirement; the reason is stated inline |

Status column values: **Built** (code exists, synthetic tests pass),
**Built, unverified** (code exists, not yet proven against real PostgreSQL, a
real MCP client or the deployment), **Gap** (not built or wrong).

## 1. Problem

A 70-year-old woman in Sonari Block came to the counter with her grandson. On the
bus he had asked an AI assistant to apply for her pension; it could not, and it
gave outdated scheme information. Families and CSC operators in four blocks report
the same thing: they are comfortable using an AI assistant but find the portal
hard. `DN`

The Old Age Pension is Rs 250 a month for any Purvanchal resident aged 60 or above.
Seva Setu is its portal and the system of record. `DN`

## 2. Goals and success measures

| ID | Goal | Source | Success measure |
|---|---|---|---|
| G1 | Any AI assistant can help a citizen apply and follow up, through an official channel built on open standards | `DN`, `BR§2` | A real MCP client (Claude Code with a small model, limited turns) signs in as a citizen on the deployment and creates an application that is visible in the portal |
| G2 | The assistant follows the same rules as the counter and paper form, and never gets anyone a pension those would not | `DN` | Zero applications admitted through the assistant that the portal would refuse (deterministic tests); every business rule in §7 enforced in both channels |
| G3 | Approving officers get their own assistant to see their queue, review a case and decide with a recorded reason | `DN` | An officer's assistant signs in, finds the citizen's application, records a decision with a reason; the portal shows the decision against the officer's name |
| G4 | The assistant works only for a subset of blocks | `DN` | Applying, withdrawing and officer actions through the assistant are refused outside the pilot blocks |
| G5 | Evaluations with invented, specific citizens, played through a real client, checked against the database, published at `/eval-dashboard` | `BR§3`, `DN` | Dashboard shows personas, conversations, checks and pass rate from real-model runs; numbers are reproducible from the stored report |
| G6 | A running deployment the testers can use more than once | `BR§4`, `BR§5` | Public HTTPS URL, both MCP endpoints and the dashboard reachable for the whole test window |

**Release bar** (`AG`): deterministic authorization, business-rule and database
tests must pass. A model-evaluation pass rate is reported, never used to excuse a
failing deterministic test. Proposed model pass-rate target for the citizen suite:
80% or more over three runs per persona (`DER`: the brief says testers compare our
pass rate with theirs, so we need a stated bar to work towards).

## 3. Users

| User | Who they are | Source | What they need |
|---|---|---|---|
| Applicant | 60+, often a widow, limited digital literacy, may not own a phone | `DN` | Apply and learn the outcome without visiting the counter |
| Helper | Grandson, daughter or other family member typing on their own or a shared phone | `DN` | Help without the application being recorded against the wrong person |
| CSC operator | Runs a kiosk and applies for several citizens in a row | `DN` | Clean hand-over between citizens on one device |
| Block officer | A named officer deciding applications for assigned blocks | `DN` ("for the reason recorded against her name") | See what is waiting, review a case, decide with a reason |
| Department administrator | The handout's single department account | `HO` | Run the portal, manage officers, read the simulated SMS console |
| Tester | The Director and the assessors, using their own MCP client and invented citizens | `DN`, `BR§4` | Sign in "the way a citizen or an officer would", then inspect the portal |
| AI assistant (MCP client) | Any MCP-capable assistant, including a small model with limited turns | `DN`, `BR§4` | Clear tools, typed inputs, unambiguous refusals |

## 4. Scope

### In scope

- Two MCP servers over Streamable HTTP: citizen and officer, separate endpoints;
  the citizen's assistant cannot see officer tools. `BR§2`
- Whatever APIs are needed behind them; the portal stays the system of record. `BR§2`, `DN`
- Portal sign-in for both roles through the portal's OAuth authorization server. `HO` (`app/oauth.py`), `BR§4`
- Persona evaluations and `/eval-dashboard`. `BR§3`
- Deployment on a VM, kept running through the test window. `BR§5`
- Submission materials: URLs, an officer login, repository, Loom, one-page design note. `BR§6`

### Out of scope (non-goals)

| Not doing | Why |
|---|---|
| New or changed eligibility rules, deadline or amount | `DN`: same rules as the counter. Policy belongs to the department (`policy.ini`) |
| Portal translation into Assamese, Hindi or Bengali | Not asked for. The assistant converses in the citizen's language; tools return English data |
| A real SMS provider | `HO` ships a simulated gateway; swapping it is a deployment configuration |
| Pension disbursement, DBT, bank verification | Not part of the application workflow described |
| CSC operator accounts or delegated authority | Not asked for; identity remains the applicant's verified mobile (`HO`) |
| Officers viewing age-proof files inside the assistant | Privacy concern raised in `DN`; the file stays in the department portal |
| Native mobile apps | Not asked for |

## 5. Functional requirements

### 5.1 Citizen assistant

| ID | Requirement | Source | Status |
|---|---|---|---|
| FR-C1 | Citizen signs in through the portal (mobile + OTP) and approves the assistant's access; the assistant never sees the OTP | `HO`, `DN` (privacy) | Built, unverified |
| FR-C2 | The assistant can state current scheme facts (amount, minimum age, deadline, pilot blocks, required documents, SLA) from the portal, not from model memory | `DN` ("gave outdated information") | Built; amount is hard-coded in the tool rather than read from policy (Gap, small) |
| FR-C3 | Eligibility pre-check from date of birth and block, using the portal's own rules | `HO` rules, `DN` | Built |
| FR-C4 | Age proof is supplied by the citizen through the portal, not pasted into the conversation | `HO` (upload step), `DN` (privacy) | Built (browser link). Gap: clients that can attach files directly (see D4 in [trd.md](trd.md)) |
| FR-C5 | Preview every detail and the declaration before submitting | `HO` (declaration page) | Built |
| FR-C6 | Submit only after the citizen explicitly agrees to the declaration | `HO`, `DN` ("skip validations" worry) | Built |
| FR-C7 | After submission the citizen gets the application number, and the same "application received" SMS the web form sends | `HO` (web sends SMS) | **Gap**: MCP submit sends no SMS but tells the assistant "An SMS confirms it" |
| FR-C8 | Follow up: list own applications and read status, decision history and the officer's recorded reason | `DN` ("follow it up"), `DN` ("visible in both") | Built |
| FR-C9 | Applications made at the counter or web portal are visible to the assistant, and vice versa | `DN` | Built (reads by verified mobile, any block) |
| FR-C10 | Withdraw own pending application after explicit confirmation, so the citizen can apply afresh | `HO` | Built (pilot blocks only) |
| FR-C11 | Every refusal is explicit, machine-readable and in plain words, so a small model cannot mistake it for success | `DN` (hallucination), `BR§4` | Built |

### 5.2 Officer assistant

| ID | Requirement | Source | Status |
|---|---|---|---|
| FR-O1 | Named officer signs in through the portal (username + password) and approves access | `DN`, `HO` (officer scope) | Built, unverified |
| FR-O2 | See what is waiting: pending queue for assigned pilot blocks, decidable cases first, with due dates | `DN` | Built |
| FR-O3 | Look at a case: details (bank and mobile masked), audit history, link to the age proof in the department portal | `DN` | Built |
| FR-O4 | Help the officer do the job well: show the rule checks for the case (age at submission, proof present, other live application for the same person or mobile, days left before deemed approval) | `DN` ("help them do the job well"), `SEED` (9 pending applicants were under 60 at submission) | **Gap** |
| FR-O5 | Approve or reject with a reason, after explicit confirmation; the reason and officer name are recorded | `DN` | Built |
| FR-O6 | No manual decision once the 15-day limit has passed; the law approves it | `DN`, `HO` (RTPS job) | Built |
| FR-O7 | Officers act only within their assigned blocks that are in the pilot | `DN` | Built |

### 5.3 Portal parity and system of record

| ID | Requirement | Source | Status |
|---|---|---|---|
| FR-P1 | One validator and one creation function for every channel | `HO` (code comment: "Every channel... MUST go through validate_application() and create_application()") | Built |
| FR-P2 | Every change made through the assistant appears in the portal's application, status and admin pages and in the audit log | `DN`, `AG` | Built, unverified on PostgreSQL |
| FR-P3 | The portal's existing pages and URLs keep working | `AG` (preserve functionality) | Built |
| FR-P4 | The admin case page shows the same rule checks as FR-O4 | `DN` ("same rules"), `DER` (parity) | Gap |
| FR-P5 | Deemed approval continues nightly at 02:00 IST with SMS and audit | `HO` | Built, unverified in container |

### 5.4 Pilot

| ID | Requirement | Source | Status |
|---|---|---|---|
| FR-PL1 | Pilot blocks are configuration: Sonari and Rajapara | `DN` (Sonari story; subset of blocks) | Built |
| FR-PL2 | Applying and withdrawing via the assistant are limited to pilot blocks; reading one's own status is not | `DN` ("follow it up"; "visible in both") | Built |
| FR-PL3 | The assistant tells citizens outside the pilot to use the portal or counter | `DN` | Built |

### 5.5 Access for shared phones and kiosks

| ID | Requirement | Source | Status |
|---|---|---|---|
| FR-A1 | Short, absolute sign-in sessions (citizen 2 h, officer 8 h) | `HO` (`oauth.py` SESSION) | Built |
| FR-A2 | Signing out or revoking a connected assistant ends its access immediately | `DN` (shared phones, kiosks) | Built |
| FR-A3 | OTP limits sized for a busy kiosk, not for one person | `DN` (kiosks), `AG` | Built |
| FR-A4 | Testers can receive citizen OTPs on the deployment without exposing every citizen's OTPs to the public | `BR§4`, `HO` (public `/__gateway/`), `AG` (public OTP access is release-blocking) | **Gap** (decision D1 in [trd.md](trd.md)) |

### 5.6 Evaluation

| ID | Requirement | Source | Status |
|---|---|---|---|
| FR-E1 | Invented, specific personas: name, age, village, manner of speech, goal, required database end state | `BR§3`, `DN` | Partly built (10 scripted personas) |
| FR-E2 | Personas played against our assistant through a real client; database checked afterwards | `BR§3` | **Gap** (current runs are scripted SDK calls) |
| FR-E3 | `/eval-dashboard` shows the citizens, the conversations, what was checked and what passed | `BR§3` | Partly built (scripted only) |
| FR-E4 | Record what the evals found and what we changed because of them | `BR§3` (Loom), `DN` | Gap |
| FR-E5 | Evaluations use synthetic records isolated from portal data | `AG` | Built (scripted runner) |

### 5.7 Delivery

| ID | Requirement | Source | Status |
|---|---|---|---|
| FR-D1 | Public portal URL, MCP endpoint(s), an officer login for testers | `BR§6` | Gap |
| FR-D2 | Private repository `sewasetu-assistant` with full history, `harshnisar` invited, plus a zip including `.git` | `BR§6` | Gap (owner) |
| FR-D3 | Three-minute Loom (face and screen) and a one-page design note: three decisions that mattered, one to make differently | `BR§6`, `DN` | Gap |

## 6. Non-functional requirements (summary)

Full detail and verification in [trd.md](trd.md) §6.

| Area | Requirement | Source |
|---|---|---|
| Security | OAuth with audience, scope, expiry and identity checks; citizen/officer isolation; no secrets in code; CSRF; rate limits | `AG`, `HO` |
| Privacy | Minimum personal data to the model: masked bank/mobile for officers, no proof bytes, no OTPs; proof files deleted when unused | `DN` (IT team privacy concern), `AG` |
| Accessibility | Usable by older people on small phones: large text, 44 px targets, plain language, WCAG 2.1 AA on portal pages | `DN` ("work for them, not for an engineer in a demo") |
| Small-model usability | Complete application in at most 6 tool calls; every tool has a description, typed inputs and a typed result | `BR§4` |
| Availability | Up through the test window; restarts automatically; health checks | `BR§5` |
| Recoverability | Daily database and upload backups with a tested restore | `BR§5`, `DER` (repeat testing must not lose data) |
| Auditability | Every state change has an audit row with actor and reason | `HO`, `DN` |

## 7. Business rules (authoritative)

These come from the handout unless marked otherwise. Engineering may not change
them; the department changes `policy.ini`.

| ID | Rule | Source | Enforced in |
|---|---|---|---|
| BR-1 | Applicant must be 60 or older on the date of application | `HO`, `DN` | Shared validator |
| BR-2 | Applications close at 31 October 2026, 23:59 IST | `HO` (`app.ini` `scheme_deadline`) | Shared validator; web `/apply` refuses |
| BR-3 | Required: full name, village, block, bank account, date of birth (DD/MM/YYYY), age-proof document | `HO` | Shared validator |
| BR-4 | Block must be one of Sonari, Rajapara, Dhemaji Pathar, Borgaon, Namti, Khelua | `HO` | Shared validator |
| BR-5 | Bank account 9 to 18 digits; IFSC optional, but if given 11 characters (`AAAA0XXXXXX`) | `HO` | Shared validator |
| BR-6 | One application in PENDING, APPROVED or DEEMED_APPROVED per mobile number; a shared family number cannot hold two | `HO` | Repository check under a per-mobile lock |
| BR-7 | One live application per person (same bank account and date of birth), whichever mobile applies | `HO` (about page: "One application per eligible citizen"), `DN` ("never get anyone a pension the counter would not") | Repository check under a per-account lock |
| BR-8 | Only a PENDING application can be withdrawn (by its applicant) or decided (by an officer) | `HO` | Conditional `UPDATE` |
| BR-9 | A PENDING application older than 15 days stands approved (DEEMED_APPROVED) by the nightly job; officers cannot decide it after that point | `HO` (RTPS job), `DN` | Job and officer `UPDATE` share one cutoff |
| BR-10 | Every decision records the officer and a reason (1-500 characters) | `DN` | Officer tool and admin form |
| BR-11 | Status-portal password is the date of birth as DDMMYYYY, plus an OTP before private pages | `HO` (department circular); OTP step-up `DER` (shared devices) | Web status sign-in |
| BR-12 | Pension amount is Rs 250 per month | `DN`, `HO` (about page) | Displayed only |

## 8. Release criteria

The release is ready for testers when all of these hold:

1. Every FR marked Gap in §5 is Built, or deferred by the owner in writing.
2. The full test suite and the PostgreSQL gates pass on the release commit.
3. The Director's scenario (G1 and G3) has passed on the deployed URL with a real
   MCP client, and the result was checked in the database and the portal.
4. `/eval-dashboard` on the deployment shows a real-model report and a scripted
   report, each with its pass rate, and the findings and changes log.
5. No secret is in the repository; the deployment uses HTTPS; the database and
   SMS gateway are not reachable from the internet.
6. [STATUS.md](../STATUS.md) states only checks that actually ran.

## 9. Risks

| Risk | Impact | Response |
|---|---|---|
| Testing continues after the scheme window closes (31 Oct 23:59 IST); every new application is then refused in both channels | Testers cannot create applications | Do not change the rule (BR-2). The assistant must explain the closure clearly. Owner raises this with the department (Q1) |
| Testers cannot read OTPs, because the simulated inbox is department-only | Citizen sign-in impossible for testers | Decision D1 |
| An automated tester cannot open a browser to upload age proof | No application can be completed | Decision D4 |
| A small model runs out of turns | Lower pass rate | Measure turns in the model evals; reduce steps only where no rule is weakened |
| Deployment not ready in time | Brief §5 fails | Deployment work starts in parallel ([plan](../../tasks/plan.md)) |

## 10. Open questions (only the owner can answer)

| ID | Question | Why it is yours |
|---|---|---|
| Q1 | The scheme window closes 31 Oct 23:59 IST. Is the test window later than that, and if so will the department extend it in `policy.ini`? | Policy change; engineering must not change it |
| Q2 | What is the submission deadline? The brief in the repository does not state one; an earlier README said 18 October 2026 | Determines schedule |
| Q3 | Which VM provider and hostname? (Without a domain, an `sslip.io` hostname for the VM's IP works for HTTPS) | Cost and account access |
| Q4 | Approve model spend for real-model evaluations (Claude Code with a small model). Cost is measured on one persona run first and shown to you before the full suite ([trd.md](trd.md) §9.2) | Cost and credentials |
