# Architecture

## Boundaries

Sewa Setu is one Python application with two transport adapters. Flask owns
browser flows; the MCP SDK owns citizen and officer tool transports. Both use
shared pension policy and application persistence. PostgreSQL owns authoritative
records. Source distribution uses a `src/` layout so runtime imports have the
explicit `sevasetu` namespace and cannot accidentally resolve root scripts.

```mermaid
flowchart TB
    Browser[Citizen / officer browser] --> Web[Flask routes + packaged templates/CSS]
    Client[External assistant / model client] --> MCP[Independent citizen and officer MCP resources]
    Client --> OAuth[Portal OAuth authority]
    Web --> OAuth
    MCP --> OAuth
    Web --> Services[Shared application and proof services]
    MCP --> Services
    Services --> Domain[Pure pension policy and validation]
    Services --> DB[PostgreSQL transactions and application repository]
    OAuth --> DB
    Services --> Files[Private opaque proof storage]
    Services --> SMS[Configured SMS gateway]
    Job[02:00 IST scheduler] --> DB
    Job --> SMS
    DB --> Records[(Applications, identity, audit, OAuth grants)]
    Report[Validated synthetic report] --> Web
```

| Module | Contract |
|---|---|
| `domain/` | Typed policy and normalized application validation without I/O or transport dependencies |
| `database/` | On-demand configured connections, commit/rollback/close ownership and application/audit persistence |
| `portal.py` | Narrow common service facade; no Flask app or MCP dependency |
| `documents.py` | Owner-bound proof tickets and bounded private file handling |
| `auth/` | OTP challenges, browser identity and OAuth grants; no MCP SDK imports |
| `web/` | Explicit original URL/endpoint registration, request/session handling and frontend resources |
| `mcp/` | Strict tool schemas, resource authorization and safe error envelopes |
| `asgi.py` | Composition root combining Flask and fresh SDK lifespan managers |
| `jobs/` | Pending-only statutory state transition and audit within one transaction |
| `evaluation/` | Safe runtime report schema and fixed synthetic persona definitions |
| root `evaluations/` | Development-only: scripted SDK scenarios and the model harness (`evaluations/model/`), which runs a real client on a synthetic stack |

Web and authentication modules do not import the MCP SDK. The domain and database
modules do not import HTTP adapters. Boundary regressions inspect imports;
resource and route tests verify that the reorganized package remains usable.

## Authentication and authorization

`/mcp/citizen` and `/mcp/officer` expose distinct tool sets, scopes, roles and
canonical audiences. Verification requires the exact issuer/audience, signature,
expiry, subject shape and required claims. The pilot restriction is an assistant
channel boundary; it does not change eligibility for other portal blocks.

```mermaid
sequenceDiagram
    participant C as MCP client
    participant O as Portal OAuth
    participant U as User browser
    participant M as Role-specific MCP
    C->>O: Authorization request (resource + PKCE S256)
    O->>U: Portal sign-in and bound consent
    U->>O: OTP or department login, approve displayed identity
    O-->>C: Single-use authorization code
    C->>O: Code + PKCE verifier
    O-->>C: Audience-specific JWT and rotating refresh grant
    C->>M: Bearer token + tool call
    M->>M: Verify audience, role, scope and identity
    M-->>C: Authorized result or safe error
```

OTPs are single-use, challenge-bound, capped at five attempts and throttled to one
issuance per minute per mobile and 60 issued OTPs per hour per client address
(sized for a busy CSC kiosk; cooldown refusals do not count). Client registration
is limited to 300 per hour per address, since hosted assistants share provider
addresses. Five failed officer passwords lock that username for 15 minutes from
the failing address only, with a ceiling of 100 failures per username across all
addresses. The SMS simulator inbox is restricted to the department account. Browser role changes clear prior state; POST actions require
CSRF. Private citizen status requires OTP step-up after the supplied DOB password.
Consent is HMAC-bound to the displayed request and identity, with conditional
subject consumption preventing stale browser authorization.

Access JWTs last at most 20 minutes for citizens and 30 for officers. Consent fixes
absolute session ends of two/eight hours. Refresh grants rotate within serialized
families; replay or connected-app revocation ends the family. Access JWTs carry
their grant family (`gid`) and are checked against it on every MCP request, so
ending a sign-in stops the application immediately. Program tokens check their
registered revocation state on each request. The consent screen shows the
redirect host and that client names are self-declared. Browser logout and connected-app
revocation are separate controls.

Client metadata URLs are disabled by default. Explicitly allowlisted HTTPS hosts
have bounded, timed reads with redirects refused. Secrets are environment-owned;
HTTPS requires a persistent session key and secure cookies, including mixed-case
URL schemes. Public error messages and logging exclude credentials/proof contents.

## Data and proof lifecycle

Submission uses the same pure validator through `portal.validate_application()`
and the same repository creation function for both channels. Mobile advisory
locks serialize active-application checks in PostgreSQL. Application creation and
audit share a transaction. Officer decisions affect only pending authorized rows
and require confirmation plus a reason; withdrawal/previous decisions cannot be
overwritten. The scheduler uses `UPDATE ... RETURNING` and audits exactly the
transitioned rows in that transaction, making retries idempotent for state/audit.
SMS follows commit; delivery failures are logged and are not durably retried.

The existing `timestamp without time zone` pension fields represent IST. A shared
clock maintains this convention for submission, decisions, audits and SLA checks
on any host. This preserves schema behavior without an implicit migration.

Upload tickets are opaque, stored hashed and expire after ten minutes. Completed
document IDs expire after two hours and are bound to the signed-in citizen.
JPG/PNG/PDF content is limited to 5 MB; PDFs are parsed, unencrypted and limited
to 100 pages; images are verified/decoded and limited to 25 million pixels.
Opaque storage paths are private. Officer proof download requires department
login and containment under configured storage. No MCP tool accepts proof bytes,
arbitrary external upload URLs or filesystem paths.

## Runtime and validation

`web.application.create_app()` registers Flask hooks/blueprints/routes.
`asgi.create_application()` creates new one-shot SDK managers for each lifespan.
The packaged Uvicorn target is `sevasetu.asgi:application`; the container uses one
worker. The daily Python scheduler retains environment configuration rather than
passing credentials through cron. No service starts migrations automatically.

SQLite adapters exist only in tests. Real PostgreSQL concurrency gates require
an empty dedicated synthetic database and are operator-run. The supplied seed
and original reference assets are preserved unchanged outside runtime packaging.
Scripted evaluations use SDK calls with fixed synthetic clocks and database
assertions. Model evaluations run a real client against a local synthetic stack.
Both publish through a strict redacted dashboard schema.

The local stack, PostgreSQL gates and both real-client sign-ins have run; see
[STATUS](STATUS.md). The HTTPS deployment has not. The Starlette WSGI adapter is
deprecated, so the image must keep a tested Starlette version until it is replaced.

## Package layout

```text
src/sevasetu/
  auth/                  OAuth, OTP, officers, limits
  database/              Connections and application records
  domain/                Pension rules and policy.ini
  evaluation/            Personas and report validation for the dashboard
  jobs/                  Deemed approval and housekeeping
  mcp/                   Citizen and officer MCP tools
  web/                   Flask routes, templates, CSS
```

## Where the handout files went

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
