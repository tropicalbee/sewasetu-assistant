# Verification status

Updated 23 October 2026. Runtime source is `src/sevasetu`; database assets,
infrastructure, development services and evaluations are kept separate. The
original portal URLs, OAuth/MCP contracts and pension policy are unchanged.
Local functionality is verified against synthetic SQLite fixtures; PostgreSQL,
container, real-client and deployment checks are still outstanding (see below).

## Verified results

| Check | Result |
|---|---|
| `python -m pytest -q --tb=short` (23 Oct 2026) | 190 passed in 45.56s; one Starlette WSGI deprecation warning |
| `python -m pytest -q --tb=short` (13 Oct 2026) | 190 passed in 36.75s; same warning |
| `python -m compileall -q src services evaluations tests` | Exit 0 |
| `python -m pip check` | No broken requirements |
| `pytest tests/integration/postgres.py --collect-only -q` | 5 collected; no database connection or schema execution |
| `pip wheel --no-deps --no-build-isolation --no-index --wheel-dir local-data/dist/final .` | sevasetu 0.1.0 wheel built |
| Extracted wheel in an isolated Python process | Matches source; 25 templates, CSS, policy and personas packaged; portal, OAuth discovery and both MCP challenges/metadata respond |
| Supplied seed and audio versus pre-restructure backup | Byte-for-byte SHA-256 match |
| Scripted MCP SDK persona scenarios | 10/10 pass with synthetic database effects; these are scripted tool calls, not model conversations |

Wheel: `local-data/dist/final/sevasetu-0.1.0-py3-none-any.whl`
(SHA-256 `67fc913cb540f6b2b02a3dfcfb03ae4dac8a7e12953795f25710438344ab82fa`).
setuptools is the only build dependency added.

## Review findings addressed

Independent functional/packaging, security and adversarial reviews of the
restructured package led to these fixes; the reviewed test sets passed afterwards:

- IST timestamps are applied consistently for submission, decisions, audit and SLA checks.
- HTTPS deployments, including mixed-case URL schemes, require a persistent secret key and secure cookies.
- OAuth uses one canonical issuer shared with the MCP resources.
- Invalid scheduler configuration is rejected before any database change.
- Evaluation report publication creates its configured destination directory.

## Requirement sources

The Director's note was transcribed on 23 October 2026 (FFmpeg 9 `whisper`
filter, whisper.cpp `ggml-large-v3-turbo-q5_0`) and edited for obvious
mis-hearings into [director-note.md](reference/director-note.md). Requirements
it adds are tracked in [TASKS](TASKS.md). The model file and raw transcript are
kept in the ignored `local-data/` directory.

## Repository housekeeping

The superseded layout and review scratch are archived under
`local-data/previous-layout` and `local-data/review-fixtures`, with a
pre-restructure backup at `local-data/backups/before-architecture-cleanup.zip`.
No files were deleted during restructuring.

## Not yet verified

- Container build and startup
- PostgreSQL integration gates, migrations and seed-scale behavior
- External MCP clients completing the OAuth sign-in for both roles
- Real-model persona evaluations
- Deployment, HTTPS and messaging-gateway integration

Synthetic SQLite tests do not establish PostgreSQL locking, concurrency or
deployment readiness. Known production follow-ups are listed in
[TASKS](TASKS.md) and [ARCHITECTURE](ARCHITECTURE.md).
