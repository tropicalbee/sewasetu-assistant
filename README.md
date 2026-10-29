# Seva Setu

Seva Setu is an old-age pension portal with authenticated citizen and department
assistant tools. The Flask portal and PostgreSQL database are the system of
record. Two independent MCP resources expose citizen and officer workflows over
Streamable HTTP, using the portal's OAuth authorization server.

Citizens can check eligibility, upload age proof privately, submit an application,
track it and withdraw a pending request. Officers can review their pilot queue,
inspect proof and record decisions with an audit trail. The assistant pilot
covers **Sonari and Rajapara** by default; the portal supports all supplied blocks.

## Repository

```text
src/sevasetu/        Installable backend and packaged frontend resources
  domain/           Pension policy, validation and IST clock
  database/         Connection lifecycle and application persistence
  auth/             OAuth, OTP and browser identity
  web/              Flask routes, templates and static CSS
  mcp/              Citizen/officer tools and resource authorization
  jobs/             Deemed-approval scheduler
  evaluation/       Runtime synthetic-report validation and persona definitions
services/sms_gateway/  Separate development SMS simulator
database/           Schema, additive migrations and supplied seed
infrastructure/     Container definitions and Compose configuration
tests/              Lightweight regressions and opt-in PostgreSQL gates
evaluations/        Development SDK runner and redacted synthetic reports
docs/               Architecture, decisions, tasks, status and reference material
requirements/       Windows environment snapshot
local-data/         Ignored uploads, test scratch, backups and archived layout
```

See [the architecture](docs/ARCHITECTURE.md) for module contracts, data flows and
security boundaries. Server-rendered templates are the frontend; no JavaScript
build pipeline is required. No external LLM provider is embedded in the backend.
MCP clients supply their own model and obtain authority through portal sign-in.

Requirements come from the [Director's note](docs/reference/director-note.md)
(transcript of `docs/reference/director-note.mp3`) and the
[written brief](docs/reference/assignment.md). Engineering context is maintained
in [decisions](docs/DECISIONS.md), [tasks](docs/TASKS.md) and
[verification status](docs/STATUS.md).

## Installation

Use Python 3.11 or later and a separately prepared PostgreSQL instance. These
commands create a local environment and install the package with test tools:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[test]"
```

`pyproject.toml` is the dependency and package source of truth.
`requirements/lock-windows.txt` preserves the prior Windows environment snapshot;
it is not a portable Linux lockfile. No dependency installation is performed by
application startup or test entry points.

## Configuration

Set environment variables privately before starting the service. Do not place
credentials in source or synthetic reports.

| Variable | Purpose / default |
|---|---|
| `PUBLIC_BASE_URL` | Canonical portal URL including port; `http://localhost:8000` |
| `SECRET_KEY` | Persistent private browser-session key; HTTPS requires at least 32 characters |
| `ADMIN_USERNAME` / `ADMIN_PASSWORD` | Department login; username `admin`, password unset (login disabled) |
| `DATABASE_URL` | PostgreSQL DSN, preferred when set |
| `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD` | libpq-style alternatives; localhost, 5432, sewasetu, sewasetu, no embedded password |
| `SMS_GATEWAY_URL` | Messaging gateway; `http://localhost:8025` |
| `SMS_SIMULATED` | `true` shows each browser its own OTP messages from the simulated gateway on the OTP pages, plus a test-deployment banner; `false`. Keep `false` with a real SMS provider |
| `SMS_SIMULATED_IMPORTED_BEFORE` | Required when `SMS_SIMULATED=true`: IST time such as `2026-10-01 00:00`; mobiles with an application submitted before it never get the panel |
| `UPLOAD_DIR` | Private writable storage; `local-data/uploads` relative to launch directory |
| `MCP_ENABLED_BLOCKS` | Assistant pilot; `Sonari,Rajapara` |
| `OAUTH_CLIENT_METADATA_HOSTS` | Trusted HTTPS metadata host allowlist; disabled when unset |
| `EVALUATION_REPORT_PATH` | Dashboard report; `evaluations/reports/latest.json` relative to launch directory |

An HTTP development process can generate an ephemeral session key when unset;
set a persistent private key for deployments and restarts. HTTPS enables secure
cookies. URL validation rejects embedded credentials, queries and fragments.
Scheme policy is packaged in `domain/policy.ini`, separate from credentials.

For a fresh database, review `database/schema.sql` before user-managed
initialization. Existing databases need the additive migrations in
`database/migrations/`, applied in order; migration 002 ends legacy refresh
grants without family lineage, requiring sign-in again; 003 adds officer
accounts and sign-in throttling; 004 adds the beneficiary lookup index; 005
adds per-client request counters for OTP and registration limits. The
supplied seed is preserved under
`database/seed/` and must be treated as private data. Schema and migration
execution require operator review; application startup does not run migrations.

## Development

With the package installed and database configured, start the public listener:

```powershell
.\.venv\Scripts\python.exe -m uvicorn sevasetu.asgi:application --host 127.0.0.1 --port 8000 --no-access-log
```

For an existing environment without an editable installation, add `--app-dir src`.
The portal, `/mcp/citizen`, `/mcp/officer` and `/eval-dashboard` share that listener.
The MCP endpoints have no trailing slash. Discovery is available at
`/.well-known/oauth-authorization-server` and
`/.well-known/oauth-protected-resource/mcp/{citizen,officer}`.

The separate simulator can be started with
`.\.venv\Scripts\python.exe services/sms_gateway/app.py`. It does not deliver SMS
to real phones. Its portal console at `/__gateway/` requires department login.
Deployments need an appropriate messaging gateway and private network access.

Citizens authenticate on the portal with OTP; private status access also requires
OTP after the supplied DOB password. Assistants never collect OTPs, passwords or
proof bytes. Citizen upload links return opaque document references for tool use.
Both MCP servers publish usage instructions, annotated tools and typed input
and output schemas; refusals are returned as MCP errors carrying a stable
`error.code`. Citizens and officers can look applications up by SSP number.
Applying and withdrawing through the assistant are limited to the pilot blocks,
while citizens can read their own status in any block.
Officer tools require a separate officer token and explicit confirmed decisions.

The environment-configured department account (`ADMIN_USERNAME`) keeps access to
every block and alone issues program tokens. Named block officers sign in with
their own accounts and see, review and decide only their granted blocks, in
both the portal and the officer MCP; decisions record their username. Five
failed sign-ins lock an account for 15 minutes. Manage officers with:

```powershell
$env:OFFICER_PASSWORD = "<private passphrase, 12+ characters>"
.\.venv\Scripts\python.exe -m sevasetu.auth.officers add sonari.bdo --name "Full Name" --blocks Sonari
.\.venv\Scripts\python.exe -m sevasetu.auth.officers list
.\.venv\Scripts\python.exe -m sevasetu.auth.officers disable sonari.bdo
```

Without `OFFICER_PASSWORD` the command prompts for the password.

The original scheme rules remain: age at least 60, required applicant/village/
block/bank details and proof, supplied bank/IFSC validation, one active application
per mobile, and a window ending **31 October 2026 at 23:59 IST**. Deemed approval
applies to pending applications older than 15 days. Both channels additionally
apply checks the form implies: one active application per beneficiary (bank
account and date of birth, whichever mobile applies), gender and marital status
limited to the form's choices, and unique application numbers. Officers cannot
decide an application once deemed approval applies. The scheduler runs once with
`python -m sevasetu.jobs.deemed_approval`; `--schedule` runs immediately then daily
at 02:00 IST. Application and audit timestamps preserve the existing IST schema
convention independently of the host timezone.

## Validation

The default suite uses fresh workspace-local synthetic SQLite fixtures and the
real MCP SDK. It covers portal/authentication, ownership, strict tool inputs,
proof handling, transactional effects, evaluation privacy, module boundaries,
scheduler idempotency and a temporary loopback HTTP listener:

```powershell
.\.venv\Scripts\python.exe -m pytest -q --tb=short
.\.venv\Scripts\python.exe -m evaluations
```

See [evaluation scope](evaluations/README.md). Ten scripted personas exercise
SDK calls and database expectations; actual model conversations remain pending.
The dashboard validates reports before rendering and publishes only synthetic,
redacted projections. Scripted outcomes do not establish language comprehension.

Real PostgreSQL gates are deliberately excluded from default discovery. They
require a **new empty** dedicated database named `sewasetu_eval_*`, a private
`SEWASETU_TEST_DATABASE_URL`, and a new unused workspace scratch path:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/integration/postgres.py -q --basetemp=local-data/pg-UNIQUE --tb=short
```

Replace `UNIQUE` for every run. The preflight refuses existing scratch paths and
databases containing user tables; gates retain their synthetic records. They do
not load the private seed. SQLite tests cannot verify PostgreSQL advisory locks,
concurrent transaction semantics or seed-scale performance.

Build the wheel without fetching dependencies when the build backend is installed:

```powershell
.\.venv\Scripts\python.exe -m pip wheel --no-deps --no-build-isolation --no-index --wheel-dir local-data/dist .
```

Templates, CSS, policy and runtime report definitions are packaged with the app.
Development runners, tests, database snapshots and the SMS simulator are excluded.

## Deployment gates

The VM deployment (HTTPS through Caddy, secrets, first start, backups, restore
drill, updates, rollback) is in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md); it has
not been executed yet.

`infrastructure/compose.yaml` uses repository-root build contexts and packaged
entry points. It requires private `DB_PASSWORD`, `ADMIN_PASSWORD`, `SECRET_KEY`
and the canonical `PUBLIC_BASE_URL`. Its default Compose project name preserves
the original named-volume prefix. It publishes the portal on `127.0.0.1:8000`
only; `SMS_SIMULATED` defaults to `false`. `infrastructure/smoke.py <base URL>`
runs read-only checks against a running stack (standard library only), and
[docs/EVALUATION-STACK.md](docs/EVALUATION-STACK.md) describes the separate
synthetic stack for model evaluations. Logs go to standard output; disable proxy access
logging for OAuth codes and upload-ticket URLs. Containers run as unprivileged
users and restart unless stopped; the portal starts after PostgreSQL reports
ready, and `/healthz` reports `ok` or `unavailable` (HTTP 503) without details.
Terminate TLS at a reverse proxy and set `FORWARDED_ALLOW_IPS` to its address so
per-client OTP limits see the citizen's address; Uvicorn runs with
`--proxy-headers`. Use one ASGI worker until shared
signing-key cold-start behavior is verified.

Container builds and startup, PostgreSQL gates, migrations, full seed
compatibility, external OAuth clients, real-model evaluations and deployment have
**not yet been verified**. Starlette's WSGI adapter currently emits a deprecation
warning; replacing it is a separate compatibility change. Application-number
uniqueness and concurrent signing-key creation also require follow-up before
production sign-off. See [verification status](docs/STATUS.md) and
[tasks](docs/TASKS.md).
