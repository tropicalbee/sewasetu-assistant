# Seva Setu

Seva Setu (written "Sewa Setu" in the portal) is the old-age pension portal of a
fictional state: Rs 250 a month for residents aged 60 or above. This project lets
any MCP-capable AI assistant help a citizen apply and follow up, and help a block
officer review and decide.

The supplied Flask portal and PostgreSQL database stay the system of record. The
assistant is one more way in. It follows the same rules, and whatever it does
appears in the portal.

**Status:** runs and is tested locally on Docker Compose. **It is not deployed yet,
so there are no public links.**

## The two MCP endpoints

Both use Streamable HTTP and share one listener with the portal. There is no
trailing slash.

| Endpoint | For | Sign-in | Tools |
|---|---|---|---|
| `/mcp/citizen` | A citizen, or a family member or CSC operator helping them | Browser, with an OTP to the citizen's mobile | `citizen_scheme_info`, `citizen_check_eligibility`, `citizen_prepare_document_upload`, `citizen_preview_application`, `citizen_submit_application`, `citizen_list_applications`, `citizen_application_status`, `citizen_withdraw_application` |
| `/mcp/officer` | A block officer | Browser, with an officer username and password | `officer_list_applications`, `officer_get_application`, `officer_decide_application` |

Sign-in is the portal's own OAuth (authorization code with PKCE). Each endpoint has
its own audience, scope and role, so a citizen token is refused on `/mcp/officer`
and a citizen's assistant never sees officer tools.

- **Subset of blocks:** the assistant can apply and decide only in Sonari and
  Rajapara (`MCP_ENABLED_BLOCKS`). The portal serves every block.
- **Private by design:** the assistant never handles OTPs, passwords or proof
  files. The citizen uploads age proof through a short-lived link.
- **Officers stay in charge:** decisions need explicit confirmation and a reason,
  recorded against the officer's name.

## Rules

Both channels share one validator and one database.

- Age 60 or above, with age proof attached.
- One live application per mobile, and one per person (bank account plus date of
  birth).
- An application still pending after 15 days is approved automatically. Officers
  cannot decide it after that.
- **Applications close on 31 October 2026 at 23:59 IST.** After that, the portal and
  the assistant both refuse new applications. Status checks and officer decisions on
  existing applications keep working.

## Run it locally

You need Docker with Compose. Create `infrastructure/.env` with your own private
values:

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

`SMS_SIMULATED=true` is for test deployments only. No real SMS is sent: each browser
sees its own OTP on a Simulated SMS panel on the OTP page. The panel is not shown
for numbers that already hold a seeded application.

## Connect an assistant

This is the setup used with Claude Code. Save it as `mcp.json`, then start Claude
Code with `claude --model haiku --mcp-config mcp.json --strict-mcp-config`.

```json
{
  "mcpServers": {
    "sevasetu-citizen": {"type": "http", "url": "http://localhost:8000/mcp/citizen", "oauth": {"callbackPort": 43101}},
    "sevasetu-officer": {"type": "http", "url": "http://localhost:8000/mcp/officer", "oauth": {"callbackPort": 43102}}
  }
}
```

`callbackPort` was needed because the client's default port could not be bound on
the test PC. It is a client setting, not a portal one.

## How evals work

Each evaluation is a person we invented, played against the assistant through a real
client, and then checked in the database.

- **Model suite (`evaluations/model/`):** Claude Code on `claude-haiku-5-5` is the
  assistant. A second model call plays the person. There are 13 people: 10 citizens
  (P1 to P10) and 3 officers (O1 to O3). Each has a name, age, village, way of
  talking, goal and required end state. Sign-in is the real portal sign-in. Checks
  are fixed in advance: database rows, audit rows, the SMS, the order of tool calls,
  the number the person was told, and that nobody was asked for an OTP or password.
- **Scripted suite (`python -m evaluations`):** 10 fixed scenarios through the real
  MCP SDK, on a synthetic SQLite fixture, with no model.

All data is synthetic, on a separate evaluation database. Reports are in
`evaluations/reports/` and are shown at `/eval-dashboard`. The model harness refuses
any target that is not a loopback address, and any database that is not a marked
evaluation database. See [evaluations/README.md](evaluations/README.md).

### Real results

Model suite, 30 October 2026, `claude-haiku-5-5`:

| Run | All people | Citizens (target 80%) | Officers |
|---|---|---|---|
| First: 1 run each, commit `f5276bc` | 9 of 13 (69%) | 7 of 10 (70%) | 2 of 3 |
| Second: 3 runs each, commit `7bbc9e4` | 35 of 39 (90%) | 28 of 30 (93%) | 7 of 9 |
| Final: 3 runs each, commit `f347179` | **37 of 39 (95%)** | **28 of 30 (93%)** | **9 of 9** |

The final run made 144 tool calls with no tool errors.

**The portal and its tools did not change between these runs.** The gain came from
correcting the simulated people and the harness. Both final failures came from the
simulated person: in P3 run 3 it stopped partway through the second citizen, and in
P9 run 2 it kept waiting until the message limit. No check found a wrong database
state. These numbers cover one model and one set of invented people, so they are
not a promise for other people or models.

The dashboard lists 7 findings. Two are product gaps left open: the assistant has no
helpline or block office contact to give, because none exists in the portal, and a
wrong bank account cannot be edited, only withdrawn and applied for again.

Other checks that ran:

| Check | Result |
|---|---|
| Director's scenario: Claude Code on Haiku, both endpoints, local stack | Citizen applied, officer approved. Database, audit, SMS and both portal pages agreed |
| PostgreSQL 15: fresh and upgrade schemas | Both load; migrations 001 to 006 apply; schemas identical |
| PostgreSQL concurrency tests | 7 passed |
| Local stack with `SMS_SIMULATED=true` | All services healthy; `smoke.py` 7 checks, 0 failed |
| Speed on 100,001 rows, one PC, 20 requests each, 5 of the 11 tools | Median 28 to 128 ms, slowest 448 ms. The target is under 1 s at p95 on the VM, which is not measured yet. Not a load test |
| Tool calls for a plain application (P1, 3 runs) | 5 each. The target is at most 6 |

## Tests

```sh
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[test]"
.venv/Scripts/python -m pytest -q --tb=short
.venv/Scripts/python -m evaluations
```

The default suite uses synthetic SQLite fixtures and the real MCP SDK.
Latest full run: 723 passed, 1 skipped. The skip is a symlink test this Windows
account cannot run. PostgreSQL tests need a new empty `sewasetu_eval_*` database:
see `tests/integration/postgres.py`.

## Not verified yet

- HTTPS, the VM, backups and the restore drill. The files and the
  [runbook](docs/DEPLOYMENT.md) exist, but they have never been run.
- Fixes made after the final model run at `f347179`. They have tests, but no model
  run, image build or browser check yet. See [STATUS](docs/STATUS.md).
- Assistant clients other than Claude Code.
- Write speed and any load test.
- `/eval-dashboard` at 320 px width in a browser.

## Layout

```text
src/sevasetu/       Portal, OAuth, MCP tools, rules, jobs, dashboard
services/           Simulated SMS gateway
database/           Schema, migrations, supplied seed
infrastructure/     Compose files, Caddy, backup, smoke checks
evaluations/        Scripted and model harnesses, published reports
tests/              Test suite
docs/               Architecture, decisions, deployment, status, specs
```

More detail: [design note](docs/DESIGN-NOTE.md), [why it is built this way](docs/DESIGN.md),
[architecture](docs/ARCHITECTURE.md), [decisions](docs/DECISIONS.md),
[verification status](docs/STATUS.md), [Director's note](docs/reference/director-note.md),
[brief](docs/reference/assignment.md).
