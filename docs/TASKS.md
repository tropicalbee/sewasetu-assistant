# Tasks and acceptance criteria

| Priority | Workstream | Acceptance | State |
|---|---|---|---|
| P0 | Citizen/officer workflows and shared security | Original rules, isolated authority, private proof, bounded OTP/consent, atomic decisions | Implemented; synthetic regressions pass |
| P0 | Named officers with recorded reasons | Individual officer accounts and block grants; every decision records the deciding officer and a reason in both portal and MCP | Implemented; synthetic regressions pass, PostgreSQL unverified |
| P0 | Decisions respect deemed approval | No manual decision once the 15-day limit passes, matching the job's boundary | Implemented; synthetic regressions pass |
| P0 | Director's end-to-end test | An external assistant signs in as a citizen and applies; an officer assistant signs in and decides; the result is visible in the portal | Pending; requires deployment and a real MCP client |
| P0 | Deployment | Running VM with HTTPS before the 31 October 2026 application deadline; MCP endpoints reachable | Pending |
| P1 | Small-model tool surface | Instructions, typed schemas, annotations, structured errors, SSP-number lookup | Implemented; not yet exercised by a real model |
| P1 | Assisted and kiosk use | Immediate sign-out of assistant access; per-client OTP limits sized for kiosks | Implemented; multi-citizen CSC flow not yet evaluated |
| P1 | Data integrity | Unique application numbers, one live application per beneficiary, form-choice validation | Implemented; synthetic regressions pass |
| P1 | Real PostgreSQL verification | Five opt-in gates pass, migrations 001-005 reviewed and applied, seed and scheduler behavior checked | Pending |
| P1 | Service and deployment verification | Container build/startup, HTTPS, proxy address forwarding, messaging integration and both OAuth roles from an external client | Pending |
| P1 | Real-model evaluation | Detailed personas (including grandson and CSC operator) played through a real MCP client, with authoritative database assertions | Pending; current scenarios are scripted SDK calls |
| P1 | Evaluator OTP access | Decide how testers receive citizen OTPs on the deployment now that the simulator inbox is department-only | Pending owner decision |
| P1 | Signing-key cold start | Serialized signing-key creation when several processes start together | Pending |
| P2 | Unique index on `application_no` | Database-level uniqueness once production data is confirmed free of duplicates | Pending |
| P2 | Package and architectural cleanup | Explicit imports, separate adapters/policy/persistence, resource-complete wheel, preserved assets | Complete |
| P2 | Documentation consolidation | Current setup, contracts and diagrams; superseded material archived | Complete |

The next milestone is deployment and real PostgreSQL integration, followed by
real-client evaluation of the Director's scenario. Requirements are sourced from
the [Director's note](reference/director-note.md) and the
[written brief](reference/assignment.md).
