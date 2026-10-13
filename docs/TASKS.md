# Tasks and acceptance criteria

| Priority | Workstream | Acceptance | State |
|---|---|---|---|
| P0 | Citizen/officer workflows and shared security | Original rules, isolated authority, private proof, bounded OTP/consent, atomic decisions | Implemented; synthetic regressions pass |
| P1 | Package and architectural cleanup | Explicit imports, separate adapters/policy/persistence, resource-complete wheel, preserved assets | Implemented; full suite and artifact smoke pass |
| P1 | Documentation consolidation | Current setup/contracts/diagrams; redundant material archived; no Git recommendations in tracked files | Complete; latest user AGENTS retained |
| P1 | Independent refactor evaluation | Functional/package, security and adversarial review; valid findings corrected and retested | Complete; HTTPS, scheduler config and report-path findings closed |
| P1 | Real PostgreSQL verification | Five opt-in gates, migrations reviewed, private seed and scheduler behavior checked | Pending; user owns database operations |
| P1 | Service and deployment verification | Container build/startup, HTTPS, messaging integration and both external OAuth roles | Pending; Docker/WSL remain disabled |
| P1 | Actual model evaluation | Redacted multilingual client conversations plus authoritative database outcomes | Pending; scripted scenarios do not establish model quality |
| P1 | Production account/data integrity follow-up | Individual officer/block grants, unique application identifiers and signing-key startup serialization | Pending; preserve supplied rules and data |

Current executable work is verified locally. The next acceptance milestone is
real PostgreSQL and service integration when the user supplies the environment.
Independent database-gate, officer-account and model-evaluation sessions can use
separate ownership once shared contracts are agreed. Git writes, installations,
migrations, containers and deployment remain user-owned.
