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
