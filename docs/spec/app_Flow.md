# Sewa Setu Assistant: Application Flows

| | |
|---|---|
| Status | Draft for owner review |
| Date | 26 October 2026 |
| Requirements | [prd.md](prd.md) (FR and BR identifiers below refer to it) |
| Screens | [ui_spec.md](ui_spec.md) · Contracts: [trd.md](trd.md) · Data: [schema.md](schema.md) |

Each flow states its trigger, the steps actually taken by people, the assistant and
the portal, the end state in the database, and the failure branches. Flows marked
**(new)** or **(changed)** describe behaviour the plan adds; everything else is how
the code works today.

## Flow index

| ID | Flow | Actors | Requirement |
|---|---|---|---|
| F0 | Application status lifecycle | System | BR-6, BR-8, BR-9 |
| F1 | Connect an assistant and sign in | Citizen or officer, assistant, portal | FR-C1, FR-O1 |
| F2 | Apply through the assistant | Citizen (or helper), assistant | FR-C2 to FR-C7 |
| F3 | Hand over age proof (changed) | Citizen, portal | FR-C4 |
| F4 | Follow up an application | Citizen, assistant | FR-C8, FR-C9 |
| F5 | Withdraw and apply again | Citizen, assistant | FR-C10 |
| F6 | Helper on a shared phone | Helper, applicant | FR-A1, BR-6, BR-7 |
| F7 | CSC operator, several citizens on one kiosk | Operator, citizens | FR-A2, FR-A3 |
| F8 | Officer reviews and decides through the assistant (changed) | Officer, assistant | FR-O2 to FR-O7 |
| F9 | Deemed approval at 02:00 IST | Scheduler | BR-9, FR-P5 |
| F10 | Web portal apply and status (existing channel) | Citizen | FR-P1 to FR-P3 |
| F11 | Sign out and revoke | Citizen, officer, department | FR-A2 |
| F12 | Tester obtains a citizen OTP (new) | Tester | FR-A4 |
| F13 | Model evaluation run (new) | Evaluation harness | FR-E1 to FR-E4 |

---

## F0. Application status lifecycle

```mermaid
stateDiagram-v2
    [*] --> PENDING: submit (web or assistant)
    PENDING --> APPROVED: officer, within 15 days, with reason
    PENDING --> REJECTED: officer, within 15 days, with reason
    PENDING --> WITHDRAWN: applicant, confirmed
    PENDING --> DEEMED_APPROVED: nightly job, after 15 days
    APPROVED --> [*]
    REJECTED --> [*]
    WITHDRAWN --> [*]
    DEEMED_APPROVED --> [*]
```

- **Active** statuses (block a new application for the same mobile or person):
  PENDING, APPROVED, DEEMED_APPROVED. `HO`
- REJECTED and WITHDRAWN are terminal and do not block a new application. `HO`
- Every transition writes one `audit_log` row in the same transaction. `HO`
- All transitions use a conditional `UPDATE ... WHERE status = 'PENDING'`, so a
  withdrawal, an officer decision and the job cannot overwrite each other.

---

## F1. Connect an assistant and sign in

Standard MCP authorization: OAuth 2.1 authorization code with PKCE, dynamic client
registration, resource indicators. The portal's handout already includes this
authorization server (`HO`: `app/oauth.py`).

```mermaid
sequenceDiagram
    autonumber
    participant A as Assistant (MCP client)
    participant M as /mcp/citizen or /mcp/officer
    participant P as Portal OAuth
    participant U as Person's browser
    participant S as SMS gateway
    A->>M: Request without token
    M-->>A: 401 + WWW-Authenticate (resource metadata URL)
    A->>P: GET protected-resource and authorization-server metadata
    A->>P: POST /oauth/register (redirect URI)
    A->>U: Open /oauth/authorize (role scope, resource, PKCE S256)
    U->>P: Citizen: mobile number / Officer: username + password
    P->>S: Citizen only: OTP SMS
    U->>P: Citizen enters OTP
    P-->>U: Consent page: who is signing in, which app, redirect host, session length
    U->>P: Allow
    P-->>A: Authorization code (via redirect)
    A->>P: POST /oauth/token (code + PKCE verifier)
    P-->>A: Access JWT (20 min citizen / 30 min officer) + rotating refresh token
    A->>M: Tool calls with Bearer token
```

Checks on every MCP request: signature, issuer, audience equal to that endpoint,
role and scope match, subject shape, session end, grant not revoked; officers must
still be active.

| Failure | What the person sees | Data effect |
|---|---|---|
| Wrong OTP | "Invalid, expired or used OTP. After five attempts, request a new OTP." | Attempt counted |
| OTP requested again within a minute, or kiosk limit reached | "Wait one minute..." | None |
| Officer password wrong five times from one address | Locked for 15 minutes from that address | Throttle row |
| Citizen token used on `/mcp/officer` | 401; the officer tools are never listed | None |
| Session reaches its absolute end (2 h citizen, 8 h officer) | Assistant must sign in again | None |

---

## F2. Apply through the assistant

Precondition: F1 completed as a citizen. Identity (the mobile number) comes from
sign-in and is never typed into a tool.

| Step | Citizen / helper | Assistant tool | Portal behaviour |
|---|---|---|---|
| 1 | Asks to apply | `citizen_scheme_info` (optional) | Returns amount, minimum age, deadline, window open/closed, pilot blocks, required fields, proof rules |
| 2 | Gives date of birth and block | `citizen_check_eligibility` | Runs the shared validator on those fields, checks the pilot, the deadline and an existing active application |
| 3 | Agrees to upload proof | `citizen_prepare_document_upload` | Issues a 10-minute single-use upload link and a document ID bound to this citizen |
| 4 | Uploads proof (F3) | — | Stores the file privately; links it to the document ID |
| 5 | Gives name, village, bank account, optional IFSC, gender, marital status, husband's name | — | — |
| 6 | Hears every detail and the declaration read back | `citizen_preview_application` | Full validation including per-mobile and per-person checks; nothing saved |
| 7 | Says clearly that the declaration is true | `citizen_submit_application` with `declaration_confirmed=true` | Validates again, takes per-mobile and per-person locks, creates the application and a SUBMIT audit row in one transaction |
| 8 | Hears the application number | — | **(changed)** Sends the same "application received" SMS as the web form (FR-C7) |

End state: one `applications` row (PENDING, `submitted_at` in IST, `doc_path` set),
one `audit_log` SUBMIT row with actor `applicant:<mobile>`, and a `portal_users`
row for the mobile if none existed. The application is visible on the citizen's
status page, in the admin list and in the officer's assistant queue.

Tool calls for a complete application: 4 minimum (steps 2, 3, 6, 7), 5 with
scheme information.

| Branch | Error code | Assistant should say |
|---|---|---|
| Under 60 on today's date | `eligible: false` with reason | Not eligible yet; the rule is 60 or older |
| Block outside the pilot | `unsupported_block` | The assistant can help only in Sonari and Rajapara; use the portal or counter |
| Window closed (after 31 Oct 2026 23:59 IST) | `validation_failed` ("the application window has closed") | Applications are closed; no workaround |
| Proof missing or link expired | `invalid_document` | Ask for a new upload link |
| Mobile already has an active application | `active_application_exists` | Offer to check its status |
| Same bank account and date of birth already live | `duplicate_beneficiary` | One person can hold only one application |
| Declaration not confirmed | `confirmation_required` | Ask the citizen to confirm the declaration |
| Portal fault | `unavailable` | Try again later; never claim success |

---

## F3. Hand over age proof (changed)

The proof file never passes through the model. `DN` (privacy), `HO` (upload step)

**Route A, browser (exists).** The assistant shows the upload link. The citizen or
helper opens it on the phone, chooses a JPG, PNG or PDF up to 5 MB, and taps
Attach. The page confirms and says to return to the assistant.

**Route B, direct upload by a client that can attach files (new, decision D4).**
Some assistants (for example Claude Code) can send a file the user points to. The
same link accepts a single multipart `POST` authenticated by the link's ticket
alone, without a browser session. The citizen must still name the file; the
assistant must not search for one.

Both routes: file signature and content are checked (PDF parsed, unencrypted, at
most 100 pages; images decoded, at most 25 megapixels); stored under an opaque
name; ticket single-use, expires after 10 minutes; document ID expires after 2
hours and works only for the citizen who requested it.

| Failure | Response |
|---|---|
| Link expired or already used | 404 page; the assistant requests a new link |
| Wrong type, too large, unreadable or encrypted PDF | Plain message on the page (Route A) or 400 with the same message (Route B) |
| Document ID belongs to another citizen | `invalid_document` |

---

## F4. Follow up an application

Precondition: citizen signed in (F1).

1. Citizen asks "what happened to my application?" Assistant calls
   `citizen_list_applications` (newest first, all blocks, paged) or
   `citizen_application_status` with the SSP number from the SMS.
2. The portal returns status, dates, and the history with each action's note,
   which includes the officer's reason for a decision.
3. Assistant explains in plain words. For PENDING it says a decision is due
   within 15 days of submission, after which it stands approved by law.

No data changes. An application made at the counter or on the web is visible here
because both are keyed to the verified mobile number (FR-C9).

---

## F5. Withdraw and apply again

Used when details were wrong (for example a mistyped bank account) and the
application is still PENDING. `HO`

1. Assistant reads the application (F4) and sees `assistant_can_withdraw`.
2. Assistant explains that withdrawal cannot be undone and asks for explicit
   confirmation.
3. `citizen_withdraw_application` with `confirmed=true`. The portal sets
   WITHDRAWN, `decided_by = 'APPLICANT'`, writes a WITHDRAW audit row.
4. The citizen applies again (F2).

Refused (`not_withdrawable`) when the application is not PENDING, belongs to
someone else, or is outside the pilot blocks (the portal's status page can still
withdraw those).

---

## F6. Helper on a shared phone

The grandson in the Director's story. `DN`

- The **applicant** is whoever is named on the form and the proof. The **mobile**
  that receives the OTP becomes the application's contact and sign-in identity.
- If the grandson uses his own number, the application is recorded against his
  number. Under BR-6 that number then cannot hold a second active application, so
  he cannot also apply for his grandfather from it. The assistant explains this
  when `active_application_exists` is returned.
- BR-7 stops a second application for the same person from a different phone.
- The declaration must be confirmed by the applicant. The assistant addresses
  the applicant when reading it back, even if the helper is typing.
- At the end, the assistant reminds the helper to sign out (F11) on a shared phone.

---

## F7. CSC operator, several citizens on one kiosk

1. Citizen 1 signs in (F1) with her own mobile and OTP; the operator types.
2. Application made (F2).
3. Operator signs out of the assistant connection (F11). Access ends immediately.
4. Citizen 2 signs in with her own mobile; repeat.

There is no operator account; each application is tied to the citizen who
verified the OTP. The kiosk allowance is 60 issued OTPs per hour per address,
and 1 per minute per mobile.

---

## F8. Officer reviews and decides through the assistant (changed)

Precondition: F1 as a named officer whose blocks overlap the pilot.

1. "What is waiting for me?" → `officer_list_applications`: pending cases in the
   officer's pilot blocks, decidable ones first, oldest first, each with
   `decision_due_by`, `days_pending`, `can_decide`, `has_age_proof`.
2. "Show me SSP26..." → `officer_get_application`: details with mobile and bank
   masked, audit history, a link to the case in the department portal.
   **(changed, FR-O4)** The result also lists rule checks: age at submission,
   proof attached, other live application for this person or mobile, days left.
3. The officer opens the proof in the department portal (separate sign-in). The
   file is never sent to the assistant.
4. Officer states the decision and reason in their own words. The assistant
   reads both back and asks for confirmation.
5. `officer_decide_application(decision, reason, confirmed=true)`. The portal
   sets the status, `decided_at`, `decided_by = <officer username>`, and writes an
   audit row with the reason and actor `officer:<username>`.

| Branch | Error code |
|---|---|
| Past the 15-day limit | `deemed_approval_due` |
| Already decided, withdrawn or deemed approved | `not_pending` |
| Outside the officer's pilot blocks | `not_found` (no information leaked) |
| No pilot blocks assigned | `forbidden` |
| Missing or overlong reason | `invalid_input` |
| Not confirmed | `confirmation_required` |

The citizen sees the outcome and reason in F4.

---

## F9. Deemed approval at 02:00 IST

`HO`: Purvanchal Right to Public Services Act.

1. The scheduler runs once at start-up, then daily at 02:00 IST.
2. One transaction: PENDING applications with `submitted_at` older than 15 days
   become DEEMED_APPROVED, `decided_by = 'RTPS-AUTO'`; one audit row each
   (`system:rtps-cron`, "not processed within SLA").
3. After commit, each applicant receives an SMS. Delivery failures are logged.

Data note (`SEED`): all 700 PENDING applications in the seed were submitted
between 16 and 30 September 2026, so the first run on a fresh deployment marks
all of them DEEMED_APPROVED, including 9 whose applicants were under 60 at
submission. This is the law as the handout implements it; see
[schema.md](schema.md) §6.

---

## F10. Web portal apply and status (existing channel)

Unchanged URLs from the handout; hardened since. `HO`

- Apply: `/apply` (mobile + arithmetic check) → `/verify` (OTP) → `/form/1`
  personal → `/form/2` address → `/form/3` bank → `/upload` → `/declaration`
  (preview and errors) → submit → confirmation page (rendered by the submit
  request) and SMS. All 6 blocks.
- Status: `/status` (mobile + date-of-birth password) → `/status/verify` (OTP) →
  `/application/<id>` → withdraw, acknowledgement PDF `/ack/<id>.pdf`,
  connected assistants `/status/connections`.
- Department: `/admin` → dashboard, list, case view with proof, approve or
  reject with reason.

The web channel and the assistant call the same validator and creation function
(FR-P1), so the same input gets the same answer in both.

---

## F11. Sign out and revoke

| Who | How | Effect |
|---|---|---|
| Citizen in the browser | "Sign out of this device" button | Browser session cleared |
| Citizen | `/status/connections` → revoke an assistant | Its grant family ends; the next MCP call fails |
| Officer | Department account disables the officer | Every officer token fails on the next call |
| Department | `/admin/tokens` | Revoke program tokens or a person's assistant sign-ins |
| Assistant | `POST /oauth/revoke` | Grant ends |

---

## F12. Tester obtains a citizen OTP (new, decision D1)

Context: testers sign in "the way a citizen would" on our deployment (`BR§4`).
The handout made every OTP public at `/__gateway/` (`HO`). The owner's rules treat
public OTP access as release-blocking (`AG`). Today only the department account
can read the inbox, so testers cannot sign in as citizens.

Behaviour when the deployment is configured with the simulated gateway:

1. Tester requests an OTP on any OTP page (web apply, web status, assistant
   sign-in) for a new mobile number.
2. The OTP page shows a **Simulated SMS** panel listing only messages sent to the
   mobile number this browser just requested an OTP for, during the last 10
   minutes.
3. The panel is not shown for a mobile that already holds an application submitted
   before the pilot start time (the imported records), so imported citizens'
   accounts cannot be entered this way.
4. With a real SMS provider configured the panel does not exist.
5. The full console at `/__gateway/` stays department-only.

---

## F13. Model evaluation run (new)

Runs only against a local stack with a fresh synthetic database (`AG`). Detail in
[trd.md](trd.md) §9.

```mermaid
sequenceDiagram
    autonumber
    participant H as Harness
    participant P as Portal (synthetic DB)
    participant C as Assistant under test (small model, turn cap)
    participant S as Persona simulator (model, no tools)
    H->>P: Sign in through the real OAuth flow (F1), reading the OTP as the department
    H->>C: Start with MCP config: one role endpoint + Bearer token
    loop Until the persona says it is finished, or the exchange cap
        S->>H: Next thing the persona says
        H->>C: Persona message
        C->>P: MCP tool calls
        C-->>H: Assistant reply + tool-call trace
        H->>H: If an upload link appears, upload the persona's synthetic proof (F3)
        H->>S: Assistant reply
    end
    H->>P: Query the database for the persona's required end state
    H->>H: Write redacted report: transcript, tool calls, checks, outcome
```

Each persona runs three times. The dashboard reports pass rate per persona and
overall, separately from the scripted suite.
