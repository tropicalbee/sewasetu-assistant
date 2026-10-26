# Seva Setu Assistant: UI Specification

| | |
|---|---|
| Status | Draft for owner review |
| Date | 26 October 2026 |
| Requirements | [prd.md](prd.md) · Flows: [app_Flow.md](app_Flow.md) · Contracts: [trd.md](trd.md) |

This product has two interfaces:

1. **The conversation** an AI assistant holds with a citizen or officer. We do not
   draw it, but we control it through server instructions, tool descriptions,
   result fields and error messages (§3).
2. **The portal's server-rendered pages**: sign-in and consent for assistants, the
   proof upload page, the existing citizen and department pages, and
   `/eval-dashboard` (§4 to §6).

No JavaScript build pipeline is introduced. Pages stay server-rendered Jinja
templates with one stylesheet ([portal.css](../../src/sevasetu/web/static/css/portal.css)).

## 1. Design principles (with sources)

| Principle | Means in practice | Source |
|---|---|---|
| Built for older people, not for a demo | Large text, one task per screen, plain words, no time pressure beyond what security needs | `DN` |
| Shared phones and kiosks | A visible sign-out on every signed-in page; nothing personal cached; sessions end on their own | `DN` |
| Same rules, same words | The portal and the assistant show the same rule messages, from the same validator | `DN`, `HO` |
| The portal is the system of record | Every assistant outcome is visible on an existing portal page | `DN` |
| Tell the truth about tests | The dashboard says what was run, by what, and what failed | `BR§3`, `AG` |

## 2. Visual foundation (existing, keep)

Taken from the current stylesheet; new screens use these values only.

| Token | Value | Use |
|---|---|---|
| Primary | `#0b3d6e` | Header, buttons, links |
| Accent band | `#f7931e` | Header band, focus outline |
| Page background | `#f0f2f5` | Body |
| Surface | `#ffffff` with `#d7dbe0` border | Content container |
| Text | `#222`; secondary `#444`/`#555` | Body; notes |
| Alert | `#a33` text on `#fdecea`, border `#e57373` | Flash messages |
| Base type | Arial/Helvetica, 17 px, line-height 1.5 | All text |
| Controls | Inputs 17 px, padding 10 px; buttons min-height 44 px | Touch targets |
| Focus | 3 px `#f7931e` outline, 2 px offset | Every interactive element |
| Layout | Container max 860 px; below 600 px: full width, 16 px side padding, full-width buttons, tables scroll horizontally inside their box | Phones |

New tokens needed (add to the stylesheet as named classes, not inline styles):

| Class | Purpose | Rule |
|---|---|---|
| `.ok` / `.fail` | Pass/fail labels on the dashboard and rule checks | Always text plus a symbol (✓ / ✗); colour is never the only signal |
| `.panel-sim` | Simulated SMS panel | Dashed border, labelled "Test deployment", visually distinct from real content |
| `.banner-test` | Test-deployment banner | Shown above the header only in simulated-SMS mode |

## 3. Conversation design (assistant surface)

### 3.1 Server instructions

Both MCP servers publish instructions that every client receives at start-up
(current text in [mcp/citizen.py](../../src/sevasetu/mcp/citizen.py) and
[mcp/officer.py](../../src/sevasetu/mcp/officer.py)). Requirements:

| ID | Requirement | Source |
|---|---|---|
| UI-C1 | Short sentences, one question at a time, read back every detail before acting | `DN` (older users) |
| UI-C2 | Never ask for OTPs, passwords or document contents; send people to the portal for those | `DN` (privacy) |
| UI-C3 | Do not state scheme facts from memory; use `citizen_scheme_info` | `DN` (outdated information) |
| UI-C4 | If a result has `ok: false`, say what went wrong and what to do next; never claim success | `DN` (hallucination) |
| UI-C5 | On a shared device, remind the person to sign out at the end | `DN` |
| UI-C6 | Address the applicant (not the helper) when reading the declaration | `DN` (grandson scenario) |
| UI-C7 | Officer: read back decision and reason, then ask for confirmation | `DN` |
| UI-C8 | Instructions stay under about 250 words per server so a small model keeps them in view | `BR§4` |

### 3.2 Tool wording

| Rule | Example |
|---|---|
| Tool titles are plain verbs a person would say | "Check eligibility", "Get age-proof upload link", "Record decision" |
| Descriptions say when to use the tool and what must happen first | "Submit after showing the preview and the citizen explicitly agrees to its declaration." |
| Every input field has a description with format and an example | `dob`: "Date of birth as DD/MM/YYYY, e.g. 05/03/1956. Required." |
| Error messages: what happened + what to do, no codes or jargon in `message` | "Upload your age proof on the portal using a current upload link." |
| Legal terms are explained once | "stands approved by law" rather than only "DEEMED_APPROVED" |

### 3.3 Messages that change in this release

| Where | Current | Change |
|---|---|---|
| `citizen_submit_application.next_steps` | "An SMS confirms it." (no SMS is sent) | Keep the sentence; make it true by sending the SMS (FR-C7) |
| `citizen_scheme_info.monthly_pension_rupees` | Hard-coded `250` | Read from policy so the page and the assistant cannot diverge |
| `citizen_prepare_document_upload.instructions` | Browser only | Add: a client that can attach a file the citizen names may upload it to the same link (decision D4) |
| `officer_get_application` | No rule checks | Add `checks` list (FR-O4), each with a plain-language label |

## 4. Screen inventory

Status: **Keep** (no change), **Change**, **New**. Routes as registered today.

### 4.1 Assistant sign-in and proof

| Screen | Route | Status | Purpose and requirements |
|---|---|---|---|
| Assistant sign-in | `/oauth/login` | Change | Citizen: mobile, then OTP. Officer: username, password. Shows which application is asking. **Add** the Simulated SMS panel (§5.1) under the OTP field in simulated mode |
| Consent | `/oauth/consent` | Keep | Shows who is signing in, the app's self-declared name, its redirect host, what it may do, session length; Allow / Deny |
| Sign-in error | `/oauth/...` errors | Keep | Plain explanation and "start again from your assistant" |
| Proof upload | `/agent-upload/<ticket>` | Change | See §5.2 |

### 4.2 Citizen web portal (existing channel)

| Screen | Route | Status | Notes |
|---|---|---|---|
| Home | `/` | Change | Hours left in the application window (exists). **Add** one line: "You can also apply with an AI assistant in Sonari and Rajapara" with a link to `/about` (`DER`: families must learn the official channel exists, `DN`) |
| About the scheme | `/about` | Change | Scheme facts (exists). **Add** a short "Using an AI assistant" section: the citizen MCP address, what the assistant can and cannot do, how to revoke it (`DER`: same reason; revocation serves shared phones, `DN`). Amount read from policy (TR-C2) |
| Mobile verification | `/apply` | Keep | Mobile + arithmetic check |
| Enter OTP | `/verify` | Change | **Add** Simulated SMS panel |
| Form steps 1-3 | `/form/1..3` | Keep | Personal; address; bank |
| Upload proof | `/upload` | Keep | |
| Declaration | `/declaration` | Keep | Preview with errors before submit |
| Confirmation | (rendered after submit) | Keep | Application number |
| Status sign-in | `/status`, `/status/verify` | Change | **Add** Simulated SMS panel on the OTP step |
| Application status | `/application/<id>` | Keep | Status, decision, withdraw button for PENDING |
| Connected assistants | `/status/connections` | Keep | List and revoke assistant access |
| Reset password | `/status/reset` | Keep | |

### 4.3 Department and officers

| Screen | Route | Status | Notes |
|---|---|---|---|
| Department login | `/admin` | Keep | Department account or named officer |
| Dashboard | `/admin/dashboard` | Keep | Counts by status and block; overdue count |
| Application list | `/admin/applications` | Keep | Filter by status or mobile |
| Case view | `/admin/application/<id>` | Change | **Add** rule-check list (§5.3); show "decide by" date; when past the limit, replace the decision form with the deemed-approval notice |
| Age proof | `/admin/application/<id>/proof` | Keep | Authenticated download |
| Program tokens | `/admin/tokens` | Keep | |
| SMS console | `/__gateway/` | Keep | Department account only |

### 4.4 Evaluation

| Screen | Route | Status | Notes |
|---|---|---|---|
| Evaluation dashboard | `/eval-dashboard` | Change | See §6 |

## 5. New and changed components

### 5.1 Simulated SMS panel (decision D1)

Shown only when the deployment runs the simulated gateway.

- Placement: directly below the OTP input, after the submit button.
- Heading: "Simulated SMS (test deployment)". One sentence: "Real SMS is not sent on
  this test site. Messages to the number you entered appear here."
- Content: messages for the mobile this browser requested an OTP for, last 10
  minutes, newest first: time and full text. Mobile shown masked
  (`******4321`).
- Delivery delay: the simulator takes 1 to 4 seconds. Show "Message on its way.
  Refresh in a few seconds." with a **Refresh messages** link (plain GET reload).
  No automatic refresh, which would disturb someone typing.
- Not shown when the number holds an imported (pre-pilot) record. Instead:
  "For this number, the code is sent by SMS only."
- Accessibility: the panel is a `<section>` with an `aria-labelledby` heading; the
  refresh link is a real link.

### 5.2 Proof upload page

| State | Content |
|---|---|
| Ready | Heading "Attach age proof for your assistant". Accepted documents (birth certificate, school leaving certificate, Voter ID). Types and size (JPG, PNG or PDF, up to 5 MB). Time remaining on the link. One large file button and one Attach button |
| Error | The validator's message at the top, file input kept, focus moved to the message |
| Done | "Your document is attached. Go back to your assistant to check and submit your application." No document contents echoed |
| Expired or used | "This link has expired. Ask your assistant for a new one." (HTTP 404) |

The file input uses `accept=".jpg,.jpeg,.png,.pdf"` so phones offer camera and
gallery. No preview of the uploaded document is shown (shared screens).

### 5.3 Rule checks on the officer case (admin page and assistant)

A list, each item with a symbol and text:

- Age at submission: "68 years: meets the 60-year rule" or "57 years: below 60"
- Age proof: "Attached" or "Missing"
- Same person: "No other live application for this bank account and date of
  birth" or "Another live application exists: SSP26xxxxxx"
- Same mobile: as above for the mobile number
- Time: "Decide by 14 Nov 2026 (6 days left)" or "Past the 15-day limit: stands
  approved by law"

The list informs the officer; it does not decide. The decision and reason stay
the officer's.

### 5.4 Test-deployment banner

In simulated mode only, above the header on every page: "Test deployment. SMS
messages are simulated; use made-up details." Height at most two lines on a
320 px screen.

## 6. Evaluation dashboard (`/eval-dashboard`)

Public, read-only, synthetic data only, server-rendered from validated report
files. Reports are described in [schema.md](schema.md) §8.

### 6.1 Layout, top to bottom

1. **Header**: "Assistant evaluation dashboard". One paragraph: what was tested,
   that every person is invented, that the database was checked after each
   conversation.
2. **Run summary**: one row per suite.
   - Real-model conversations: client, model, turn cap, runs per persona, date,
     commit, pass rate as "31 of 36 runs passed (86%)".
   - Scripted MCP scenarios: date, commit, "10 of 10 passed".
3. **People we invented**: table with name, age, village, block, how they talk,
   what they want, what must be true in the database at the end, and result per
   run (✓ Passed / ✗ Failed). Each name links to its conversations.
4. **Conversation view** (one section per run, collapsed with `<details>`):
   persona and assistant turns in order; tool calls shown as tool name plus
   redacted arguments; tool results summarised (status, error code); then a
   checks table: check, expected, observed, result.
5. **What the evaluations found and what we changed**: finding, evidence (run
   link), change made, pass rate before and after.
6. **Method and limits**: how sign-in was done, how proof upload was simulated,
   what is not covered.

### 6.2 States

| State | Display |
|---|---|
| No model report | "No real-model run published yet." Scripted section still shown |
| Report fails validation | Treated as absent; nothing from it is shown |
| A run failed to execute | Shown as failed with reason "run did not complete"; counted in the denominator |

### 6.3 Content rules

- No phone numbers, OTPs, tokens, bank numbers, document paths or database IDs
  of real records. Only checked-in synthetic personas appear.
- Pass/fail always as text with a symbol.
- Works at 320 px: tables scroll inside their box; conversation turns stack.

## 7. Accessibility acceptance (all changed and new screens)

| Check | Target |
|---|---|
| Text size | Body at least 17 px; nothing below 14 px |
| Touch targets | At least 44 × 44 px |
| Contrast | 4.5:1 for text, 3:1 for large text and focus outline |
| Labels | Every input has a `<label for>`; errors name the field and the fix |
| Keyboard | All actions reachable by Tab; visible focus |
| Headings | One `h1` per page; no skipped levels |
| Zoom | Usable at 200% and at 320 px width without horizontal page scroll |
| Language | `lang="en"` on every page; Unicode names (Assamese, Bengali) display correctly (300 seed names are non-ASCII) |
| No colour-only meaning | Status, pass/fail and checks carry text |

Verification: template tests assert structure (labels, headings, absence of
personal data); a manual pass on a 320 px viewport and keyboard-only, with the
owner's approval for browser use (`AG`).
