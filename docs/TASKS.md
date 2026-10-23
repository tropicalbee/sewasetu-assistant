# Tasks and acceptance criteria

| Priority | Workstream | Acceptance | State |
|---|---|---|---|
| P0 | Citizen/officer workflows and shared security | Original rules, isolated authority, private proof, bounded OTP/consent, atomic decisions | Implemented; synthetic regressions pass |
| P0 | Named officers with recorded reasons | Individual officer accounts and block grants; every decision records the deciding officer and a reason in both portal and MCP | Implemented; synthetic regressions pass, PostgreSQL unverified |
| P0 | Director's end-to-end test | An external assistant signs in as a citizen and applies; an officer assistant signs in and decides; the result is visible in the portal | Pending; requires deployment and a real MCP client |
| P1 | Package and architectural cleanup | Explicit imports, separate adapters/policy/persistence, resource-complete wheel, preserved assets | Complete; full suite and wheel smoke test pass |
| P1 | Documentation consolidation | Current setup, contracts and diagrams; superseded material archived | Complete |
| P1 | Independent refactor review | Functional/packaging, security and adversarial review; valid findings fixed and retested | Complete; HTTPS, scheduler configuration and report-path findings closed |
| P1 | Real PostgreSQL verification | Five opt-in gates pass, migrations reviewed, seed and scheduler behavior checked | Pending |
| P1 | Service and deployment verification | Container build/startup, HTTPS, messaging integration and both OAuth roles from an external client | Pending |
| P1 | Real-model evaluation | Detailed personas played through a real MCP client, with authoritative database assertions | Pending; current scenarios are scripted SDK calls |
| P1 | Assisted and kiosk use | Helpers, family members and CSC operators can assist several citizens on one device without identity carry-over | Pending |
| P1 | Data integrity follow-up | Unique application numbers, one live application per beneficiary, form-choice validation | Implemented; synthetic regressions pass |
| P1 | Signing-key cold start | Serialized signing-key creation when several processes start together | Pending |

The next milestone is real PostgreSQL and service integration, followed by
deployment and real-client evaluation. Database-gate, officer-account and
model-evaluation work can proceed in parallel once shared contracts are agreed.
Requirements are sourced from the [Director's note](reference/director-note.md)
and the [written brief](reference/assignment.md).
