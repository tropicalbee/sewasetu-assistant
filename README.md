<p align="center">
  <img src="docs/diagrams/banner.png" alt="Poster: on a village bus, a grandmother and her grandson read a phone that asks, 'Dadi, your form is ready. Shall I submit it?' A trail of light carries the application to a block officer at her desk. The caption reads: She shouldn't have to understand the portal. An AI assistant applies with her. An officer decides, with a reason. The portal keeps the record.">
</p>

<p align="center">
  <b>Any AI assistant can help a citizen apply for the pension and a block officer decide it.</b><br>
  The portal stays the system of record.<br>
  <sub>Take-home submission, Build for Bharat Fellowship 2027, AI track</sub>
</p>

<p align="center">
  <a href="docs/STATUS.md"><img src="https://img.shields.io/badge/tests-723%20passed%2C%201%20skipped-2e7d32" alt="Tests: 723 passed, 1 skipped"></a>
  <a href="#evaluations"><img src="https://img.shields.io/badge/model%20evals-37%20of%2039-2e7d32" alt="Model evaluations: 37 of 39 passed"></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/python-3.11%2B-0B3D6E" alt="Python 3.11 or later"></a>
  <a href="infrastructure/compose.yaml"><img src="https://img.shields.io/badge/PostgreSQL-15-0B3D6E" alt="PostgreSQL 15"></a>
  <a href="#how-it-works"><img src="https://img.shields.io/badge/MCP-Streamable%20HTTP-0B3D6E" alt="MCP over Streamable HTTP"></a>
  <a href="#status"><img src="https://img.shields.io/badge/status-not%20deployed-b45309" alt="Status: not deployed"></a>
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> &middot;
  <a href="#connect-an-assistant">Connect an assistant</a> &middot;
  <a href="#evaluations">Evaluations</a> &middot;
  <a href="#documentation">Documentation</a> &middot;
  <a href="#about-this-submission">About this submission</a>
</p>

---

## Why this exists

> A woman of 70 came to the Sonari block counter with her grandson. On the bus, he had asked an
> AI assistant to apply for her pension. It could not. It had no way to talk to the portal.
>
> <sub>Retold from the [Director's note](docs/reference/director-note.md)</sub>

Sewa Setu is the old age pension portal of the Department of Social Welfare, Government of
Purvanchal. *Setu* means bridge. This project adds two MCP servers to it, so a grandson, a
daughter or a CSC operator can use it through an assistant, under the same rules as the web form.

> [!IMPORTANT]
> Runs and is tested locally. **Not deployed yet, so there are no public links.**
> See [Status](#status).

## Highlights

- **Two MCP servers:** `/mcp/citizen` and `/mcp/officer` over Streamable HTTP
- **One source of truth:** the web form and the assistant share one set of rules and one database
- **Private details stay private:** OTPs, passwords and proof files never reach the model
- **Accountable decisions:** every officer decision has a reason, recorded against a named officer
- **Limited pilot:** assistant actions cover Sonari and Rajapara; the portal serves every block
- **Tested with invented people:** 13 people played through a real client, 37 of 39 runs passed

## How it works

![One process, one set of rules, one database](docs/diagrams/system.svg)

- Both MCP servers and the Flask portal run in one Python process
- All of them use the same shared rules in `portal.py` and `pension.py`
- PostgreSQL holds every record, so an application made in one place shows in the other
- A daily job approves anything still pending after 15 days
- Only Caddy is public; the app, database and SMS gateway stay private

### Two servers, two kinds of user

| | `/mcp/citizen` | `/mcp/officer` |
|---|---|---|
| **For** | A citizen, or a family member or CSC operator helping them | A block officer |
| **Sign-in** | Browser, OTP to the citizen's mobile | Browser, officer username and password |
| **Tools** | 8 | 3 |
| **Sees** | Only that citizen's applications | Only granted blocks, with bank and mobile masked |

- Each server has its own token audience, scope and role
- A citizen's assistant cannot see officer tools
- A citizen token gets `401` at the officer server

<details>
<summary><b>All 11 tools</b></summary>

| Tool | What it does |
|---|---|
| `citizen_scheme_info` | Explains the scheme |
| `citizen_check_eligibility` | Checks age and block |
| `citizen_prepare_document_upload` | Gives a one-time link for the age proof |
| `citizen_preview_application` | Shows the details before submission |
| `citizen_submit_application` | Submits after the citizen confirms the declaration |
| `citizen_list_applications` | Lists the citizen's applications |
| `citizen_application_status` | Shows the status of one application |
| `citizen_withdraw_application` | Withdraws an application after confirmation |
| `officer_list_applications` | Lists the officer's queue |
| `officer_get_application` | Opens a case with its rule checks |
| `officer_decide_application` | Records a decision with a reason |

</details>

### How a citizen applies

![The OTP and the age proof go around the model](docs/diagrams/citizen-path.svg)

1. The person signs in with an OTP in the browser
2. The assistant gets a token for that mobile only
3. The person uploads age proof through a one-time link
4. The assistant previews the details and reads back the declaration
5. It submits only after a clear yes, then gives the application number

### Application rules

- Age 60 or above, with age proof attached
- One live application per mobile, and one per person (bank account and date of birth)
- Pending after 15 days means approved by law, and officers can no longer decide it
- **Applications close on 31 October 2026 at 23:59 IST** on the portal and the assistant
- Status checks and decisions on existing applications keep working after that

## Quick start

**You need:** Docker with Compose, and Python 3.11 or later for the smoke check.

1. Create `infrastructure/.env` with private values:

   ```text
   DB_PASSWORD=<random>
   ADMIN_PASSWORD=<random>
   SECRET_KEY=<random, 32 or more characters>
   SMS_SIMULATED=true
   SMS_SIMULATED_IMPORTED_BEFORE=2026-10-01 00:00
   ```

2. Start the stack and check it. The first start loads 100,000 seeded applications and takes a
   few minutes.

   ```sh
   docker compose -p sewasetu-local --env-file infrastructure/.env -f infrastructure/compose.yaml up -d --build
   python infrastructure/smoke.py http://localhost:8000
   ```

3. Add an officer. The command asks for a password.

   ```sh
   docker compose -p sewasetu-local --env-file infrastructure/.env -f infrastructure/compose.yaml exec app python -m sevasetu.auth.officers add tester.officer --name "Test Block Officer" --blocks Sonari,Rajapara
   ```

4. Open the portal:

   | Page | Address |
   |---|---|
   | Portal | <http://localhost:8000/> |
   | Citizen status | <http://localhost:8000/status> |
   | Officer sign-in | <http://localhost:8000/admin> |
   | Evaluation dashboard | <http://localhost:8000/eval-dashboard> |

With `SMS_SIMULATED=true`:

- No real SMS is sent, so use it on test sites only
- Each browser sees its own OTP on a panel on the OTP page
- The panel is hidden for numbers that already hold a seeded application

## Connect an assistant

Save this as `mcp.json`:

```json
{
  "mcpServers": {
    "sewasetu-citizen": {"type": "http", "url": "http://localhost:8000/mcp/citizen", "oauth": {"callbackPort": 43101}},
    "sewasetu-officer": {"type": "http", "url": "http://localhost:8000/mcp/officer", "oauth": {"callbackPort": 43102}}
  }
}
```

Then start Claude Code:

```sh
claude --model haiku --mcp-config mcp.json --strict-mcp-config
```

- The endpoints have no trailing slash
- `callbackPort` is a client setting; the default port could not be bound on the test PC

## Configuration

Set these in `infrastructure/.env`. [`.env.example`](infrastructure/.env.example) lists every
variable, and the [deployment runbook](docs/DEPLOYMENT.md) explains the HTTPS ones.

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `DB_PASSWORD` | Yes | | PostgreSQL password |
| `ADMIN_PASSWORD` | Yes | | Department account password |
| `SECRET_KEY` | Yes | | Session and signing secret, 32 or more characters |
| `SMS_SIMULATED` | No | `false` | Shows OTPs on screen on test sites |
| `SMS_SIMULATED_IMPORTED_BEFORE` | With simulated SMS | | IST time; mobiles with older applications never see the panel |
| `PUBLIC_BASE_URL` | When deployed | `http://localhost:8000` | Address stamped into sign-in tokens |
| `MCP_ENABLED_BLOCKS` | No | `Sonari,Rajapara` | Blocks the assistant can act on |
| `ADMIN_USERNAME` | No | `admin` | Department account name |

## Evaluations

![Model suite pass rate](docs/diagrams/results.svg)

- Each invented person has a name, age, village, way of talking, goal and required end state
- Claude Code on `claude-haiku-5-5` is the assistant; a second model call plays the person
- Fixed checks then read database rows, audit entries and the SMS
- Each person runs three times on a separate synthetic database
- A scripted suite of 10 scenarios also runs through the real MCP SDK

What the numbers mean:

- **The portal did not change between these suites.** The rise came from fixing the test people
  and the harness
- The final run made 144 tool calls with no tool errors
- Both final failures came from the simulated person; no check found a wrong database state
- These numbers cover one model and one set of invented people

Results and conversations are at `/eval-dashboard`. The method is in the
[design reasoning](docs/DESIGN.md).

## Tests

```sh
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[test]"
.venv/Scripts/python -m pytest -q --tb=short
```

On Linux or macOS, use `.venv/bin/python`.

- Latest full run: 723 passed, 1 skipped
- The skip is a symlink test this Windows account cannot run
- The default suite uses SQLite fixtures and the real MCP SDK
- PostgreSQL gates need a new empty `sewasetu_eval_*` database: see `tests/integration/postgres.py`

## Project layout

```text
problem-statement/       The original handout, unchanged
src/sevasetu/            The application package
database/                Schema, migrations, seed
services/sms_gateway/    Simulated SMS gateway
infrastructure/          Docker, Compose, Caddy, backup, smoke checks
evaluations/             Scripted and model harnesses, published reports
tests/                   Test suite
docs/                    Design, architecture, deployment, status, specs
tasks/                   Plan and task list
requirements/            Pinned versions
```

The [architecture guide](docs/ARCHITECTURE.md) covers each module and
[where the handout files went](docs/ARCHITECTURE.md#where-the-handout-files-went).

## Status

Not verified yet:

- HTTPS, the VM, backups and the restore drill. The [runbook](docs/DEPLOYMENT.md) has never been run
- Fixes made after the final model run at `f347179`: they have tests, a local image build and one citizen model run, but no model has recorded an officer decision since
- Assistant clients other than Claude Code
- Write speed and any load test
- `/eval-dashboard` at 320 px width in a browser

Every check that actually ran is listed in [docs/STATUS.md](docs/STATUS.md).

## Documentation

| Document | What is in it |
|---|---|
| [Design note](docs/DESIGN-NOTE.md) | The three decisions that mattered most |
| [Why it is built this way](docs/DESIGN.md) | The options I turned down |
| [What broke](docs/WHAT-BROKE.md) | Problems found and how they were fixed |
| [Architecture](docs/ARCHITECTURE.md) | Modules, sign-in and data flow |
| [Decisions](docs/DECISIONS.md) | The decision log |
| [Deployment runbook](docs/DEPLOYMENT.md) | How to run it on a VM with HTTPS |
| [Verification status](docs/STATUS.md) | Every check that actually ran |
| [Problem statement](problem-statement/NOTE.md) | The original handout |

## About this submission

| | |
|---|---|
| **Programme** | Build for Bharat Fellowship 2027, AI track |
| **Assignment** | Take-home: Seva Setu, agent-ready |
| **Built by** | [@tropicalbee](https://github.com/tropicalbee) |
| **Start here** | [Design note](docs/DESIGN-NOTE.md), then [What broke](docs/WHAT-BROKE.md) |
| **Live links** | To be added here after deployment |

The fictional state, the portal and all 100,000 seeded applications came with the handout. The
people in the evaluations are invented.

## License

This repository has no license file, so all rights are reserved.

---

<p align="center">
  <sub>Built for the woman at the Sonari counter, and everyone who helps her.</sub>
</p>
