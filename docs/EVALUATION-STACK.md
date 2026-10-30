# Local evaluation stack

The model-conversation harness (`python -m evaluations.model`, trd.md §9.2) runs
only against a local stack whose database is a fresh synthetic
`sewasetu_eval_*` database. [compose.eval.yaml](../infrastructure/compose.eval.yaml)
turns the base Compose file into that stack:

| Setting | Value | Why |
|---|---|---|
| Project name | `sewasetu-eval`: `-p` in every command below, and `name:` in the file | `-p` outranks `COMPOSE_PROJECT_NAME` (which an `infrastructure/.env` may set), so its volumes are never the handout's or the deployment's |
| Database | `sewasetu_eval_local`, schema only; the seed slot loads `eval-no-seed.sql` | The harness refuses a database holding any non-synthetic application |
| Database port | `127.0.0.1:55433` | Fixtures and checks (`SEWASETU_EVAL_DATABASE_URL`) |
| SMS | `SMS_SIMULATED=true`; gateway on `127.0.0.1:8025` | Sign-in reads the OTP from the panel; the SMS check reads the gateway |
| App | `http://localhost:8000` (loopback only); `PUBLIC_BASE_URL` and `MCP_ENABLED_BLOCKS` fixed in the file | Must equal `--base-url` and the advertised issuer; personas assume Sonari and Rajapara |
| Scheduler | Not started (profile `scheduler`) | Its daily run would deem-approve fixture cases mid-suite |

Running it is owner-approved work (Docker; model spend for the harness). It
uses port 8000 like the main local stack and the handout's `docker-compose.yml`,
so stop those first; only one can run at a time.

## Start

Choose throwaway values for this stack only and keep them out of the
repository. Use hexadecimal, so the database password also fits in the
connection URL below. For example, in PowerShell:

```powershell
$env:DB_PASSWORD = "<random>"; $env:ADMIN_PASSWORD = "<random>"; $env:SECRET_KEY = "<random, 32+ characters>"
```

```sh
docker compose -p sewasetu-eval -f infrastructure/compose.yaml -f infrastructure/compose.eval.yaml config --quiet
docker compose -p sewasetu-eval -f infrastructure/compose.yaml -f infrastructure/compose.eval.yaml up -d --build
docker compose -p sewasetu-eval -f infrastructure/compose.yaml -f infrastructure/compose.eval.yaml ps
```

`app` must be `healthy`. Then run the smoke script:

```powershell
.\.venv\Scripts\python.exe infrastructure/smoke.py http://localhost:8000
```

## Officer for O1-O3

The officer personas sign in as a named officer for Sonari and Rajapara. The
command prompts for the password:

```sh
docker compose -p sewasetu-eval -f infrastructure/compose.yaml -f infrastructure/compose.eval.yaml exec app python -m sevasetu.auth.officers add eval.officer --name "Evaluation Officer" --blocks Sonari,Rajapara
```

## Run the harness

```powershell
$env:SEWASETU_EVAL_DATABASE_URL = "postgresql://sewasetu:$env:DB_PASSWORD@127.0.0.1:55433/sewasetu_eval_local"
$env:SEWASETU_EVAL_OFFICER_USERNAME = "eval.officer"; $env:SEWASETU_EVAL_OFFICER_PASSWORD = "<the password set above>"
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe -m evaluations.model --model <id> --persona P1 --runs 1 --approve-model-spend
```

Each run uses its own synthetic numbers, but the harness refuses numbers that
already hold applications: a second full suite needs a fresh database, that is,
a new project volume. Stop the stack with:

```sh
docker compose -p sewasetu-eval -f infrastructure/compose.yaml -f infrastructure/compose.eval.yaml stop
```

Removing its volumes is the owner's decision.
