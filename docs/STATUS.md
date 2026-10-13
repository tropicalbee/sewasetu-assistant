# Verification status

Updated 13 October 2026. The repository cleanup and local functionality milestone
are complete. Runtime source is `src/sevasetu`; database assets, infrastructure,
development services and evaluations are separate. The original portal URLs,
OAuth/MCP contracts and pension policy remain intact.

## Verified results

| Check | Actual result |
|---|---|
| `.venv/Scripts/python.exe -m pytest -q --tb=short` | 190 passed in 36.75s; one existing Starlette WSGI deprecation warning |
| `python -m compileall -q src services evaluations tests` | Exit 0 |
| `python -m pip check` | No broken requirements found |
| `pytest tests/integration/postgres.py --collect-only -q` | 5 collected; no database connection or fixture/schema execution |
| `pip wheel --no-deps --no-build-isolation --no-index --wheel-dir local-data/dist/final .` | Built sevasetu 0.1.0 wheel successfully |
| Extracted wheel in isolated Python process | Source matches final package; 25 templates, CSS, policy/personas; portal, OAuth discovery and both MCP challenges/metadata pass |
| Supplied seed/audio versus backup | Byte-for-byte SHA-256 equality confirmed |
| Scripted SDK personas in full suite | 10/10 with synthetic database effects; actual model evaluations pending |

Final wheel: `local-data/dist/final/sevasetu-0.1.0-py3-none-any.whl`.
SHA-256: `67fc913cb540f6b2b02a3dfcfb03ae4dac8a7e12953795f25710438344ab82fa`.
Only the explicitly approved project-local setuptools build dependency was added.

## Review and corrections

The package reviewer independently accepted the IST correction (15 focused tests).
The security reviewer passed 130 shared/citizen/officer/architecture tests.
The adversarial reviewer passed 62 architecture/scheduler/evaluation tests after
corrections. Mixed-case HTTPS now requires a persistent secret and secure cookies;
OAuth shares its canonical issuer. Invalid scheduler configuration is rejected
before mutation. Report publication creates its configured destination parent.

Backend, infrastructure and documentation workers partially executed during
restructuring; interruption/usage limits prevented completed worker handoffs.
The manager finished and validated their work. Three independent refactor
reviewers actually executed. Earlier citizen/officer/evaluation implementation
and review evidence is covered by the current regressions.

## Preservation and pending gates

Superseded notes/layout and scratch are archived under `local-data/previous-layout`
and `local-data/review-fixtures`. No files were deleted. A pre-restructure backup
is retained at `local-data/backups/before-architecture-cleanup.zip`. Useful
technical content is consolidated in README and docs/ARCHITECTURE. Architecture,
decisions, tasks and status are maintained together under `docs/`; root AGENTS
references their explicit paths. The redundant root architecture pointer is
preserved in the ignored archive. Documentation links and paths were checked
after rearrangement; the application suite was not rerun for this documentation change.

Read-only Git inspection before this documentation rearrangement confirmed a
clean `refactor/package-boundaries` working tree with user-created commits,
including `2a8d794` (reference assets). No Git write was performed by Codex.
Git recommendations belong in chat only; no recommendation is assumed executed.

Docker, WSL, PostgreSQL gates, migrations, seed-scale checks, external clients,
real models and deployment remain pending. The user owns these operations.
Known production follow-ups are listed in [TASKS](TASKS.md) and
[ARCHITECTURE](ARCHITECTURE.md). Synthetic
SQLite tests do not establish PostgreSQL concurrency or deployment readiness.
