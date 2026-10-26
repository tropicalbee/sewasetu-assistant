# Engineering decisions

- **One source of pension rules.** Pure typed validation and packaged policy are
  shared by portal and MCP submissions. Age, deadline, required fields, bank
  checks and one-active-application-per-mobile behavior remain unchanged.
- **A small installable package.** Explicit `sevasetu` imports replace root-script
  coupling. HTTP/authentication adapters do not depend on MCP transport. Templates,
  CSS, policy and safe runtime evaluation definitions ship in the wheel; dev
  clients, the SMS simulator, tests and database assets remain separate.
- **A tool surface a small model can follow.** Each server publishes usage
  instructions; tools carry titles, read-only/destructive annotations, typed
  input and structured output schemas. Application data is a named-field model
  with descriptions and allowed values instead of a free dictionary. Portal
  failures return `isError` with their structured code, so a client cannot
  mistake a refusal for success. Applications can be found by the SSP number
  citizens receive by SMS.
- **The pilot limits actions, not a citizen's own status.** Applying and
  withdrawing through the assistant are limited to pilot blocks; a signed-in
  citizen can read their own application in any block.
- **Tools run off the event loop.** The SDK calls synchronous tools inline, so
  each tool runs in a worker thread; one slow query cannot stall both MCP
  endpoints and the portal.
- **Lockouts throttle attackers, not officers.** Failed passwords lock a
  username only from the failing address, so a stranger cannot deny service to
  the real officer (which would let applications pass to deemed approval).
- **Open policy points.** A citizen may still withdraw a pending application
  after the 15-day limit until the job records deemed approval; withdrawal is
  the applicant's own choice. The department account ends a named officer's
  access by disabling the officer rather than revoking individual sign-ins.
- **Two independent authorities.** Citizen/officer MCP resources have separate
  scopes, roles and audiences. The assistant pilot restricts channel access;
  individual officer block grants require a real account model.
- **One person, one live application.** Besides one per mobile, both channels
  refuse a second active application for the same bank account and date of
  birth, so a shared or second phone cannot obtain a duplicate pension. The pair
  rather than the account alone avoids blocking spouses who share an account.
- **Decisions close when deemed approval applies.** Manual approve/reject is
  refused once a pending application is older than the 15-day SLA, using the
  same boundary as the deemed-approval job, so an officer can never reject an
  application the law already approves while the nightly job has not yet run.
  Both channels require a 1-500 character reason recorded against the officer.
- **Private portal proof handoff.** Owner-bound opaque references keep documents,
  arbitrary URLs, filesystem paths and OTPs out of assistant tool arguments.
  Format parsing and contained authenticated downloads preserve privacy.
- **Bound browser identity and grant lineage.** Single-use throttled OTPs,
  consent binding, CSRF and serialized refresh families address shared-device
  risks. Access tokens are bound to their grant family and checked on each MCP
  request, so revoking a sign-in on a shared phone or kiosk takes effect at
  once; the cost is one indexed lookup per call. Per-client OTP and
  registration limits are database-backed so they hold across processes.
- **Preserve the existing timestamp schema.** A shared IST clock maintains pension
  submission, decision, audit and SLA behavior across host timezones without a
  data migration. The scheduler transitions and audits the exact returned rows
  atomically; the daily Python loop retains configured environment variables.
- **Evidence has explicit limits.** Synthetic SDK/SQLite tests support local
  development; real PostgreSQL, model conversations and deployment have separate
  gates. Reports publish fixed redacted projections and never infer model quality.
- **Archive rather than delete.** Superseded layout, duplicate notes and generated
  scratch remain under ignored `local-data/`; useful technical content is
  consolidated into README and docs/ARCHITECTURE. The supplied seed/audio were
  verified byte-for-byte against the pre-restructure backup.
- **Officer rule checks inform, never decide (D6, TR-O1).** One read-only
  function, `portal.rule_checks`, serves `officer_get_application` and the admin
  case page; no code acts on its results. A check's `passed` is `null` when it
  does not apply (no decision due) or cannot be made (field not recorded). The
  duplicate checks name other live applications by number only, at most ten,
  and only in blocks the viewer can open. Applications in other blocks are
  counted ("1 in another block") but their number, block, status and details
  stay hidden. This is a deliberate, narrow exception to block isolation,
  because hiding a duplicate pension from the reviewing officer would defeat
  the check. The assistant tool scopes to the officer's pilot blocks and the
  portal to all granted blocks. An officer holding a non-pilot block can
  therefore see a number on the page that the tool only counts. The `passed`
  values always agree.
