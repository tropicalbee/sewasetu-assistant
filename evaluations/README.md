# Synthetic MCP evaluations

Run `.\.venv\Scripts\python.exe -m evaluations` from the repository root using
already installed test dependencies. This invokes `tests/test_evals.py` with fresh
synthetic SQLite fixtures, fixed in-window clocks and the real MCP SDK over HTTPX
ASGI transport. It does not contact a model provider or a live database.

Runtime persona definitions and report validation live in
`src/sevasetu/evaluation/`; the development client lives here. Ten scenarios verify
ownership, statuses, account creation and audit effects. The runner refuses
external targets and unmarked/nonempty fixture databases. Proof uploads are
synthetic preconditions.

Runs publish `reports/latest.json`, including failures. `/eval-dashboard` accepts
only the complete validated synthetic shape and shows unrun otherwise. Arguments,
results and checks are bounded redacted projections; no phones, tokens, bank
values, proof paths or raw database rows are published. `EVALUATION_REPORT_PATH`
can select another report destination for deployment.

Results are **deterministic scripted MCP-client scenarios**, not LLM conversations.
Language/manner fields define future model coverage; scripts do not establish
language understanding. The assisted/shared-phone scenario verifies ownership
and applicant-name preservation. Conversational assistance, real PostgreSQL,
seed-scale concurrency and external client/model checks remain pending.

## Model conversations (`evaluations/model/`, T14-T15)

Thirteen personas (P1-P10, O1-O3 in `personas.json`, `"suites": ["model"]`) are
played by a model against a small-model Claude Code assistant. Offline tests
cover everything except the model calls (`tests/test_model_eval.py`). A live
run spends model credit and needs the owner's approval:

```powershell
$env:SEWASETU_EVAL_DATABASE_URL = "postgresql://...@127.0.0.1:5432/sewasetu_eval_<run>"
$env:SEWASETU_EVAL_OFFICER_USERNAME = "<tester officer>"; $env:SEWASETU_EVAL_OFFICER_PASSWORD = "<password>"
.\.venv\Scripts\python.exe -m evaluations.model --model <id> --persona P1 --runs 1 --approve-model-spend
```

The stack under test must (not yet set up or run; no Compose file for it exists):

- run with `PUBLIC_BASE_URL` equal to `--base-url` (default `http://localhost:8000`);
  the harness compares it with the advertised OAuth issuer and refuses otherwise;
- use a fresh, empty `sewasetu_eval_*` PostgreSQL database built from
  `database/schema.sql` without the seed, reachable from the host on loopback for
  the checks and fixtures. The harness refuses other names, databases holding
  non-synthetic mobiles, planned numbers already in use, and a stack whose
  sign-ins do not appear in that database;
- run with `SMS_SIMULATED=true` and the gateway reachable on loopback
  (`--sms-gateway-url`, default `http://127.0.0.1:8025`) for the SMS check;
- have the tester officer (blocks Sonari and Rajapara) for O1-O3.

Each run uses its own synthetic mobiles (`600000` + persona, run and slot digits)
and bank accounts, so three runs share one database without colliding. The report
(`reports/model-latest.json`, report version 2) is validated before it is written
and again by `/eval-dashboard`.
