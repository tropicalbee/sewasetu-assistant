<p align="center"><img src="docs/diagrams/banner.svg" alt="Sewa Setu, Old Age Pension Portal"></p>

# Sewa Setu — Old Age Pension Portal

Department of Social Welfare, Government of Purvanchal.

Any AI assistant can help a citizen apply for the pension and follow it up, and help a
block officer review and decide. The portal stays the system of record.

> **Status:** runs and is tested locally. **Not deployed yet, so there are no public links.**

## At a glance

- Two MCP servers over Streamable HTTP: `/mcp/citizen` and `/mcp/officer`
- One set of rules and one database for the web form and the assistant
- Assistant actions limited to Sonari and Rajapara; the portal serves every block
- OTPs, passwords and proof files never reach the model
- Every officer decision has a reason, recorded against a named officer
- 13 invented people played through a real client: 37 of 39 runs passed

## How it works

![One process, one set of rules, one database](docs/diagrams/system.svg)

- Both MCP servers and the Flask portal run in one Python process
- All of them use the same shared rules in `portal.py` and `pension.py`
- PostgreSQL holds every record, so an application made in one place shows in the other
- A daily job approves anything still pending after 15 days
- Only Caddy is public; the app, database and SMS gateway stay private

## How a citizen applies

![The OTP and the age proof go around the model](docs/diagrams/citizen-path.svg)

- The person signs in with an OTP in the browser
- The assistant gets a token for that mobile only
- The person uploads age proof through a one-time link
- The assistant previews the details and reads back the declaration
- It submits only after a clear yes, then gives the application number

## Citizen and officer assistants

![One server against two](docs/diagrams/two-servers.svg)

| | `/mcp/citizen` | `/mcp/officer` |
|---|---|---|
| For | A citizen, or a family member or CSC operator helping them | A block officer |
| Sign-in | Browser, OTP to the citizen's mobile | Browser, officer username and password |
| Tools | 8: scheme info, eligibility, upload link, preview, submit, list, status, withdraw | 3: list the queue, review a case, record a decision |
| Sees | Only that citizen's applications | Only granted blocks, with bank and mobile masked |

- Each server has its own token audience, scope and role
- A citizen's assistant cannot see officer tools
- A citizen token gets `401` at the officer server

## Application rules

![Who can move an application](docs/diagrams/states.svg)

- Age 60 or above, with age proof attached
- One live application per mobile, and one per person (bank account and date of birth)
- Pending after 15 days means approved by law, and officers can no longer decide it
- **Applications close on 31 October 2026 at 23:59 IST** on the portal and the assistant
- Status checks and decisions on existing applications keep working after that

## Evaluations

![How the evaluations work](docs/diagrams/eval-loop.svg)

- Each person has a name, age, village, way of talking, goal and required end state
- Claude Code on `claude-haiku-5-5` is the assistant; a second model call plays the person
- Fixed checks then read database rows, audit entries and the SMS
- Each person runs three times on a separate synthetic database
- A scripted suite of 10 scenarios also runs through the real MCP SDK

![Model suite pass rate](docs/diagrams/results.svg)

- **The portal did not change between these suites.** The rise came from fixing the test
  people and the harness
- The final run made 144 tool calls with no tool errors
- Both final failures came from the simulated person; no check found a wrong database state
- These numbers cover one model and one set of invented people
- Results and conversations are at `/eval-dashboard`

## What broke and how it was fixed

- A requirements check found the assistant promised an SMS that was never sent. It now sends one
- A model suite lost a simulated officer's final "yes". The harness now delivers it
- PostgreSQL gates failed on test data that shared one bank account. Each gate now has its own
- A review found a bank account in Devanagari digits passed the one-person rule. Both channels now refuse it

The full list is in [docs/WHAT-BROKE.md](docs/WHAT-BROKE.md).

## Quick start

You need Docker with Compose. Create `infrastructure/.env` with private values:

```text
DB_PASSWORD=<random>
ADMIN_PASSWORD=<random>
SECRET_KEY=<random, 32 or more characters>
SMS_SIMULATED=true
SMS_SIMULATED_IMPORTED_BEFORE=2026-10-01 00:00
```

Start it. The first start loads 100,000 seeded applications and takes a few minutes.

```sh
docker compose -p sewasetu-local --env-file infrastructure/.env -f infrastructure/compose.yaml up -d --build
python infrastructure/smoke.py http://localhost:8000
```

Add an officer. The command asks for a password.

```sh
docker compose -p sewasetu-local --env-file infrastructure/.env -f infrastructure/compose.yaml exec app python -m sevasetu.auth.officers add tester.officer --name "Test Block Officer" --blocks Sonari,Rajapara
```

| Page | Address |
|---|---|
| Portal | <http://localhost:8000/> |
| Citizen status | <http://localhost:8000/status> |
| Officer sign-in | <http://localhost:8000/admin> |
| Evaluation dashboard | <http://localhost:8000/eval-dashboard> |

- `SMS_SIMULATED=true` is for test sites only: no real SMS is sent
- Each browser sees its own OTP on a panel on the OTP page
- The panel is hidden for numbers that already hold a seeded application

## Connect an assistant

Save this as `mcp.json`, then run `claude --model haiku --mcp-config mcp.json --strict-mcp-config`.

```json
{
  "mcpServers": {
    "sewasetu-citizen": {"type": "http", "url": "http://localhost:8000/mcp/citizen", "oauth": {"callbackPort": 43101}},
    "sewasetu-officer": {"type": "http", "url": "http://localhost:8000/mcp/officer", "oauth": {"callbackPort": 43102}}
  }
}
```

- The endpoints have no trailing slash
- `callbackPort` is a client setting; the default port could not be bound on the test PC

## Tests

```sh
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[test]"
.venv/Scripts/python -m pytest -q --tb=short
```

- Latest full run: 723 passed, 1 skipped
- The skip is a symlink test this Windows account cannot run
- The default suite uses SQLite fixtures and the real MCP SDK
- PostgreSQL gates need a new empty `sewasetu_eval_*` database: see `tests/integration/postgres.py`

## Project layout

```text
problem-statement/       The original handout, unchanged
src/sevasetu/            The application package
  auth/                  OAuth, OTP, officers, limits
  database/              Connections and application records
  domain/                Pension rules and policy.ini
  evaluation/            Personas and report validation for the dashboard
  jobs/                  Deemed approval and housekeeping
  mcp/                   Citizen and officer MCP tools
  web/                   Flask routes, templates, CSS
services/sms_gateway/    Simulated SMS gateway
database/                Schema, migrations, seed
infrastructure/          Docker, Compose, Caddy, backup, smoke checks
evaluations/             Scripted and model harnesses, published reports
tests/                   Test suite
docs/                    Design, architecture, deployment, status, specs
tasks/                   Plan and task list
requirements/            Pinned versions
```

### Where the handout files went

Nothing was lost. The code moved into a standard Python `src/` package.

| Handout | Now |
|---|---|
| `app/app.py` | Split across `src/sevasetu/web/`, `portal.py`, `domain/` and `database/` |
| `app/oauth.py` | `src/sevasetu/auth/oauth.py` |
| `app/templates/` | `src/sevasetu/web/templates/` |
| `app/config/app.ini` | `src/sevasetu/domain/policy.ini` |
| `app/scripts/deemed_approval.py` | `src/sevasetu/jobs/deemed_approval.py` |
| `app/schema.sql` | `database/schema.sql` |
| `seed/seed.sql` | `database/seed/seed.sql` (unchanged) |
| `smsgw/app.py` | `services/sms_gateway/app.py` (unchanged) |
| `app/Dockerfile`, `smsgw/Dockerfile` | `infrastructure/docker/` |
| `docker-compose.yml` | `infrastructure/compose.yaml` |
| `BRIEF.md`, `DIRECTOR-NOTE.mp3`, `README.md` | `problem-statement/` |

## Not verified yet

- HTTPS, the VM, backups and the restore drill. The [runbook](docs/DEPLOYMENT.md) has never been run
- Fixes made after the final model run at `f347179`: they have tests, but no model run or image build
- Assistant clients other than Claude Code
- Write speed and any load test
- `/eval-dashboard` at 320 px width in a browser

## Documents

- [Design note](docs/DESIGN-NOTE.md): the three decisions that mattered most
- [Why it is built this way](docs/DESIGN.md): the options I turned down
- [What broke](docs/WHAT-BROKE.md): problems found and how they were fixed
- [Architecture](docs/ARCHITECTURE.md) and [decisions](docs/DECISIONS.md)
- [Deployment runbook](docs/DEPLOYMENT.md)
- [Verification status](docs/STATUS.md): every check that actually ran
- [Original problem statement](problem-statement/NOTE.md)
