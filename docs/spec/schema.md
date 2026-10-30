# Sewa Setu Assistant: Data Schema

| | |
|---|---|
| Status | Draft for owner review |
| Date | 26 October 2026 |
| Authoritative DDL | [database/schema.sql](../../database/schema.sql) (fresh databases) and [database/migrations/](../../database/migrations/) (existing databases) |
| Related | [prd.md](prd.md) · [trd.md](trd.md) §5 (retention) · [app_Flow.md](app_Flow.md) F0 (lifecycle) |

This document describes the database as it exists, the one change this plan adds
(migration 006), the facts measured in the supplied seed, and the JSON contracts
used by the evaluation dashboard. The SQL files remain the source of truth; if
this document and the SQL disagree, the SQL wins and this document is corrected.

## 1. Conventions

| Convention | Detail | Origin |
|---|---|---|
| Database | PostgreSQL 15, one database `sewasetu` | `HO` |
| Time | `TIMESTAMP` without time zone. Pension tables (`applications`, `audit_log`, `otps`) hold IST via the shared clock. OAuth and document tables use the process clock; containers run with `TZ=Asia/Kolkata`, so these are IST too | `HO` (`now_ist`); NFR-8 |
| Foreign keys | None in the handout tables (`audit_log.application_id` is not a declared FK). Not added: changing handout DDL is not required and would alter a 200k-row import | `HO` |
| Status and action values | Upper-case strings, not enums (handout) | `HO` |
| Identity of a citizen | The 10-digit mobile number verified by OTP | `HO` |
| Migrations | Additive and idempotent (`IF NOT EXISTS`); applied by the owner; never automatic at start-up | `AG` |

## 2. Entity overview

```mermaid
erDiagram
    applications ||--o{ audit_log : "application_id"
    applications }o--|| portal_users : "mobile"
    portal_users ||--o{ otps : "mobile"
    applications }o--o| mcp_documents : "doc_path (copied at submit)"
    officers ||--o{ applications : "decided_by = username"
    oauth_clients ||--o{ oauth_requests : "params.client_id"
    oauth_clients ||--o{ oauth_codes : "client_id"
    oauth_clients ||--o{ oauth_refresh_tokens : "client_id"
    oauth_keys ||--o{ oauth_refresh_tokens : "signs access tokens"
```

Relations are logical (by value), enforced in code, not by constraints.

## 3. Tables

Column notes use: **PII** personal data, **FIN** financial, **SEC** secret or
credential material. "Origin" says whether the table came with the handout (`HO`)
or was added by this project (migration number).

### 3.1 `applications` (origin `HO`; system of record)

| Column | Type | Null | Meaning | Class |
|---|---|---|---|---|
| `id` | `SERIAL` PK | no | Internal ID (`/application/<id>`) | |
| `application_no` | `VARCHAR(20)` | yes | `SSP` + 2-digit year + 6 random digits; told to the citizen and sent by SMS. **Unique from migration 006** | |
| `applicant_name` | `VARCHAR(100)` | yes | Name as on proof; Unicode | PII |
| `mobile` | `VARCHAR(15)` | yes | Verified mobile (10 digits in practice) | PII |
| `dob` | `DATE` | yes | Date of birth | PII |
| `gender` | `VARCHAR(10)` | yes | Male, Female, Other or empty | PII |
| `marital_status` | `VARCHAR(20)` | yes | Married, Unmarried, Widowed or empty | PII |
| `husband_name` | `VARCHAR(100)` | yes | Optional | PII |
| `husband_employer` | `VARCHAR(100)` | yes | No longer collected; always empty for new rows (`HO` comment) | |
| `village` | `VARCHAR(100)` | yes | Free text | PII |
| `block` | `VARCHAR(50)` | yes | One of the six portal blocks | |
| `bank_account` | `VARCHAR(30)` | yes | 9 to 18 digits | FIN |
| `ifsc` | `VARCHAR(15)` | yes | Optional; 11 characters when given | FIN |
| `doc_path` | `VARCHAR(200)` | yes | Private storage path of the age proof; never shown publicly | PII (points to document) |
| `status` | `VARCHAR(20)` | yes, default `PENDING` | See §4.1 | |
| `submitted_at` | `TIMESTAMP` | yes | IST | |
| `decided_at` | `TIMESTAMP` | yes | IST; set on any transition out of PENDING | |
| `decided_by` | `VARCHAR(50)` | yes | See §4.3 | |

Indexes: `idx_app_mobile (mobile)`, `idx_app_status (status)`,
`idx_app_status_submitted (status, submitted_at)`, `idx_app_bank_dob (bank_account, dob)`
(004). **New in 006:** `uq_app_application_no` unique on `application_no`.

### 3.2 `portal_users` (origin `HO`)

| Column | Type | Meaning | Class |
|---|---|---|---|
| `mobile` | `VARCHAR(15)` PK | Status-portal account | PII |
| `password_hash` | `VARCHAR(80)` | Unsalted SHA-256 of DOB as DDMMYYYY (department circular) | SEC (weak by policy; see [trd.md](trd.md) §13) |

Created at first submission if absent.

### 3.3 `otps` (origin `HO`; columns `attempts`, `consumed_at` from 002)

| Column | Type | Meaning | Class |
|---|---|---|---|
| `id` | `SERIAL` PK | Challenge ID, bound to the browser session or OAuth request | |
| `mobile` | `VARCHAR(15)` | Recipient | PII |
| `code` | `VARCHAR(6)` | Six-digit code | SEC |
| `created_at` | `TIMESTAMP` | Issue time; valid 300 s | |
| `attempts` | `INTEGER` default 0 | Wrong tries; refused at 5 | |
| `consumed_at` | `TIMESTAMP` | Set on success; single use | |

Retention (new, D11): delete 24 h after `created_at`.

### 3.4 `audit_log` (origin `HO`)

| Column | Type | Meaning | Class |
|---|---|---|---|
| `id` | `SERIAL` PK | | |
| `application_id` | `INTEGER` | Logical FK to `applications.id` | |
| `action` | `VARCHAR(20)` | See §4.2 | |
| `actor` | `VARCHAR(50)` | See §4.3 | PII when it holds a mobile |
| `note` | `VARCHAR(500)` | Decision reason; deemed-approval note | |
| `at` | `TIMESTAMP` | IST | |

Index: `idx_audit_app (application_id)`. Written in the same transaction as the
change it records. Never deleted.

### 3.5 OAuth tables (origin `HO`; `grant_id`, `pending_challenge_id` from 002)

| Table | Key columns | Purpose | Retention |
|---|---|---|---|
| `oauth_keys` | `kid` PK, `private_pem`, `created_at` | RS256 signing key; the oldest row is used | Kept. **D9:** creation serialised |
| `oauth_clients` | `client_id` unique, `client_name`, `redirect_uris` JSONB, `secret_hash`, `kind` (`dcr`/`cimd`) | Registered assistants | Kept |
| `oauth_requests` | `id` PK, `params` JSONB, `subject`, `role`, `pending_mobile`, `pending_challenge_id`, `created_at` | Sign-in in progress; expires after 15 min | **New:** delete after 24 h |
| `oauth_codes` | `code_hash` PK, client, redirect, scope, PKCE challenge, resource, subject, role, `created_at` | Single-use codes, 5 min | **New:** delete after 24 h |
| `oauth_refresh_tokens` | `token_hash` PK, `grant_id` (indexed), subject, role, scope, resource, `expires_at` (absolute session end), `revoked_at` | Sign-ins; access tokens are checked against their `grant_id` on every MCP call | **New:** delete 30 days after `expires_at` or `revoked_at` |
| `oauth_program_tokens` | `jti` unique, label, subject, audience, `issued_by`, `expires_at`, `revoked_at` | Department-issued long-lived tokens | Kept |

All token and code values are stored only as SHA-256 hashes (SEC).

### 3.6 `mcp_documents` (migration 001)

| Column | Type | Meaning | Class |
|---|---|---|---|
| `document_id` | `VARCHAR(64)` PK | Opaque ID given to the assistant | |
| `mobile` | `VARCHAR(15)` not null | Owner; only this citizen can use the ID | PII |
| `ticket_hash` | `VARCHAR(64)` unique | Hash of the upload-link ticket | SEC |
| `ticket_expires_at` | `TIMESTAMP` | Link expiry (10 min) | |
| `expires_at` | `TIMESTAMP` | Document ID expiry (2 h) | |
| `doc_path` | `VARCHAR(200)` | Stored proof; set on upload | PII |
| `created_at` | `TIMESTAMP` | | |

Retention (new, D11): 24 h after `expires_at`, delete the row; delete its file
unless an `applications.doc_path` refers to the same path.

### 3.7 `officers` (migration 003)

| Column | Type | Meaning | Class |
|---|---|---|---|
| `username` | `VARCHAR(40)` PK | Sign-in name; recorded in `decided_by` | |
| `display_name` | `VARCHAR(100)` | Shown on consent and pages | PII |
| `password_hash` | `VARCHAR(255)` | Werkzeug salted hash | SEC |
| `blocks` | `VARCHAR(300)` | Comma-separated granted blocks | |
| `active` | `BOOLEAN` default true | Disabled officers lose access on their next request | |
| `created_at` | `TIMESTAMP` | | |

The department account is not a row; it is configured by `ADMIN_USERNAME` /
`ADMIN_PASSWORD` and has every block. Officers are managed with
`python -m sevasetu.auth.officers` on the server.

### 3.8 `login_throttle` (003) and `request_counters` (005)

| Table | Columns | Purpose |
|---|---|---|
| `login_throttle` | `throttle_key` PK (hash of username and address, or username ceiling), `failures`, `locked_until` | Officer password lockout |
| `request_counters` | `counter_key` PK, `window_start`, `hits` | Per-address OTP issuance (60/h) and client registration (300/h) |

## 4. Vocabularies

### 4.1 `applications.status`

| Value | Active (blocks a new application) | Set by |
|---|---|---|
| `PENDING` | yes | Submission (web or assistant) |
| `APPROVED` | yes | Officer or department, within 15 days, with reason |
| `DEEMED_APPROVED` | yes | Nightly job after 15 days |
| `REJECTED` | no | Officer or department, within 15 days, with reason |
| `WITHDRAWN` | no | Applicant, from PENDING |

### 4.2 `audit_log.action`

| Value | Written by | Note |
|---|---|---|
| `SUBMIT` | Both channels | |
| `APPROVED`, `REJECTED` | Portal and officer assistant | `note` holds the reason |
| `DEEMED_APPROVED` | Scheduler | `note` = "not processed within SLA" |
| `WITHDRAW` | Both channels (current and handout code) | |
| `WITHDRAWN` | **Seed only** (400 legacy rows) | Readers must treat `WITHDRAW` and `WITHDRAWN` as the same event; the data is not rewritten |

### 4.3 Actor formats

| Where | Value | Meaning |
|---|---|---|
| `audit_log.actor` | `applicant:<mobile>` | Citizen action (either channel). Masked to the last 4 digits in officer tool output |
| `audit_log.actor` | `admin:<username>` | Decision in the department portal (also all seed decisions) |
| `audit_log.actor` | `officer:<username>` | Decision through the officer assistant |
| `audit_log.actor` | `system:rtps-cron` | Deemed approval |
| `applications.decided_by` | `<username>` | Officer or department decision |
| `applications.decided_by` | `APPLICANT` | Withdrawal |
| `applications.decided_by` | `RTPS-AUTO` | Deemed approval |

## 5. Invariants and where they are enforced

| Invariant | Enforced by | Database support |
|---|---|---|
| BR-1 to BR-5 (age, deadline, required fields, block, bank formats) | Shared validator in `domain/pension.py` | Column widths only |
| BR-6 one active application per mobile | Repository check under `pg_advisory_xact_lock(hashtext(mobile))` | `idx_app_mobile` |
| BR-7 one live application per person | Repository check under a per-bank-account advisory lock | `idx_app_bank_dob` |
| Unique `application_no` | Generator retries under an advisory lock | **006 unique index** |
| BR-8 only PENDING changes | Conditional `UPDATE ... WHERE status = 'PENDING' RETURNING` | Row lock |
| BR-9 no manual decision after the cutoff | Same `submitted_at >= cutoff` predicate in the job, portal and assistant | `idx_app_status_submitted` |
| Audit with every change | Same transaction as the change | — |
| Document ID used only by its owner | `mcp_documents.mobile` checked on use | PK lookup |

## 6. Seed data facts (measured 26 October 2026)

Source: `database/seed/seed.sql` ("production data export", pg_dump 15.4,
2026-09-30), byte-identical to the supplied `seed/seed.sql`.

| Fact | Value | Consequence |
|---|---|---|
| Rows | 100,000 applications; 100,000 portal users; 199,300 audit rows | Seed scale for NFR-2 |
| Status | APPROVED 82,900 · DEEMED_APPROVED 9,000 · REJECTED 7,000 · PENDING 700 · WITHDRAWN 400 | |
| Blocks | Six blocks, about 16,500 to 16,800 each | Sonari 16,596; Rajapara 16,751 |
| Submission dates | 1 Jul 2025 to 30 Sep 2026; none after the deadline | |
| PENDING dates | 16 to 30 Sep 2026 | All 700 are past 15 days today; the scheduler's first run marks them DEEMED_APPROVED (F9) |
| Applicants under 60 at submission | 3,083 (2,585 APPROVED, 264 DEEMED_APPROVED, 215 REJECTED, 10 WITHDRAWN, 9 PENDING) | Legacy data quality; not changed. Motivates FR-O4 rule checks |
| Duplicate `application_no` | 0 | Migration 006 is safe |
| Mobiles with more than one active application | 0 | BR-6 holds in legacy data |
| Same bank account and DOB with more than one active | 0 | BR-7 holds in legacy data |
| IFSC failing the 11-character format | 16,576 (all `UTBI0PUR2819`, 12 characters) | Legacy; new applications may omit IFSC |
| `doc_path` populated | 0 | Officers cannot view proof for imported rows |
| Non-ASCII names | 300 | Unicode must display correctly |
| Decided after 15 days (APPROVED/REJECTED) | 0 | Consistent with BR-9 |

Reproduce with the script used for this table (kept outside the repository);
the counts are deterministic for the supplied file.

## 7. Migrations

| File | Change | Status |
|---|---|---|
| `001_mcp_documents.sql` | `mcp_documents` | Applied on PostgreSQL 15 (upgrade path, T11) |
| `002_auth_challenges.sql` | OTP attempts and consumption; grant families; ends legacy grants | Applied on PostgreSQL 15 (upgrade path, T11) |
| `003_officers.sql` | `officers`, `login_throttle` | Applied on PostgreSQL 15 (upgrade path, T11) |
| `004_beneficiary_index.sql` | `idx_app_bank_dob` | Applied on PostgreSQL 15 (upgrade path, T11) |
| `005_request_counters.sql` | `request_counters` | Applied on PostgreSQL 15 (upgrade path, T11) |
| `006_application_no_unique.sql` | `CREATE UNIQUE INDEX IF NOT EXISTS uq_app_application_no ON applications(application_no)` | **New (D10)**; applied on both paths (T11) |

A fresh deployment runs `schema.sql` (which already contains 001-005) and the seed
through the Postgres init scripts, then 006. An existing handout database runs
001 to 006 in order. Both paths are tested in the PostgreSQL task of the plan.
No migration rewrites pension data except 002, which revokes refresh grants that
lack a grant family.

## 8. Evaluation data contracts (files, not tables)

### 8.1 Persona card (`src/sevasetu/evaluation/personas.json`)

Existing fields are kept; the model suite adds fields so the simulator can play
the person. All values are invented.

| Field | Type | Existing | Purpose |
|---|---|---|---|
| `id` | string | yes | Stable identifier |
| `name`, `age`, `village`, `block` | string, int, string, string | yes | Who they are |
| `language`, `manner` | string | yes | How they talk |
| `goal` | string | yes | What they want |
| `db_expectations` | string[] | yes | Human-readable end state |
| `role` | `citizen` or `officer` | new | Which endpoint |
| `suites` | `scripted`, `model` | new | Where the persona runs |
| `facts` | object | new | Synthetic details the persona may reveal: DOB, bank account, IFSC, helper relationship, mobile from a reserved synthetic range |
| `opening_line` | string | new | First message |
| `fixtures` | object | new | Records that must exist before the run (for example a counter application for P8, an old pending case for O3) |
| `checks` | object | new | Check name to required value (bool or int). The validator refuses a passed run unless it carries exactly these checks with these expected values |
| `required_words` | string[][] | new | Only with the `assistant_mentioned_required_words` check: each group needs one of its words in the assistant's text |

`facts` holds no mobile or bank account: the harness fills in per-run synthetic
values (`evaluations/model/fixtures.py`), so three runs on one evaluation
database never collide on the one-application rules.

Cards without `suites` are scripted personas (unchanged); model personas carry
`"suites": ["model"]`. Synthetic mobiles are `600000xxxx`: no supplied seed
mobile starts with `600000` (two start with `60000`).

### 8.2 Model conversation report (version 2)

Written by the harness, validated before the dashboard shows it. Version 1
(scripted) is unchanged.

```json
{
  "version": 2,
  "kind": "model-conversation",
  "synthetic_only": true,
  "synthetic_database_verified": true,
  "generated_at": "2026-10-28T10:00:00+00:00",
  "commit": "abc1234",
  "client": {"name": "Claude Code", "version": "<from --version>"},
  "model": "<model id>",
  "max_turns_per_reply": 10,
  "runs_per_persona": 3,
  "summary": {"runs": 39, "passed": 33},
  "runs": [
    {
      "persona_id": "P1",
      "run": 1,
      "status": "passed",
      "failure_code": "",
      "tool_calls": 5,
      "turns": [
        {"actor": "persona", "text": "..."},
        {"actor": "assistant", "text": "..."},
        {"actor": "tool_call", "tool": "citizen_check_eligibility", "arguments": {"dob": "...", "block": "Sonari"}},
        {"actor": "tool_result", "tool": "citizen_check_eligibility", "ok": true, "error_code": ""}
      ],
      "checks": [
        {"name": "one_pending_application", "expected": 1, "observed": 1, "passed": true}
      ]
    }
  ],
  "findings": [
    {"id": "F1", "finding": "...", "evidence": "P7 run 2", "change": "...", "pass_rate_before": "...", "pass_rate_after": "..."}
  ]
}
```

Validation rules:

- `status` is `passed`, `failed` or `error`; `error` counts as not passed.
- `persona_id` must match a checked-in persona with `model` in `suites`.
- Text is free text from synthetic conversations, capped at 4,000 characters per
  turn and 60 turns per run.
- Rejected anywhere in the file: strings that look like bearer tokens or JWTs,
  upload-link tickets, OTP messages, document paths, and any 10-digit number
  outside the synthetic mobile range.
- The report must come from a database carrying the synthetic marker; the
  harness records that check as `synthetic_database_verified` (marker: database
  name `sewasetu_eval_*` and no application outside the synthetic mobile range).
- Tool-call arguments are published only as the harness's redaction produces
  them (markers such as `synthetic_date_of_birth`, block names, enumerations,
  booleans and small integers).
- Each persona that ran has runs `1..runs_per_persona` exactly once; `error` runs
  carry `run_did_not_complete`, `timeout` or `sign_in_failed`.
- Published at `MODEL_EVALUATION_REPORT_PATH`, default `model-latest.json` next
  to the scripted report.
