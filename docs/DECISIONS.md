# Engineering decisions

- **The scheme deadline stays enforced (owner, 30 Oct 2026).** 31 October 2026
  at 23:59 IST, with no override or test setting. The form closes at the same
  moment. After it, the assistant names the closure before any other refusal, no
  longer issues upload links, and warns that a withdrawal cannot be followed by a
  new application. Officers can still decide what was filed before it.
- **A form's natural checks live in the shared rules (30 Oct 2026).** The
  Director asks for the rules of the portal "or that such a form naturally should
  have", and no counter would accept these. Both channels now refuse a birth year
  that gives an age over 120 (`max_plausible_age`, not a scheme rule), a name with
  no letters, an all-zero bank account, digits outside ASCII in the bank account
  or date of birth, text over its column width, and control characters. These only
  tighten what is accepted; the web form gained a server check of the declaration
  the assistant already required.
- **Requests are limited before they reach Flask (30 Oct 2026).** Starlette's
  WSGI adapter buffers a whole body before Flask's limit applies, so `asgi.py` and
  Caddy cut requests at 7 MiB, above Flask's friendly 6 MB message. Status sign-in
  locks after five wrong passwords per mobile and address, because the password is
  a date of birth.
- **The image uses the tested versions (30 Oct 2026).**
  `requirements/constraints-linux.txt` holds the versions the suite passes on, as
  plain pip constraints. This stands in for the hash-locked file of D14, which needs
  Docker to produce. It matters most for Starlette, whose WSGI module is deprecated.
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
- **Housekeeping removes only what a record names (D11, 27 Oct 2026).** Proof
  files are deleted only through an expired `mcp_documents` row, and only if
  the file has save_proof's opaque name, sits directly in `UPLOAD_DIR` after
  resolving its real path, is not a symlink, and no application or remaining
  document names it by path or file name. A directory sweep would also catch
  files abandoned in browser sessions, but deletes on weaker ownership evidence.
  It is left open. If the upload directory is missing, the rows are kept
  rather than orphaning files. Housekeeping runs after deemed approval and
  fails on its own: a housekeeping fault never repeats or blocks deemed
  approval.
- **One trusted proxy address (D8).** The HTTPS override pins the Compose
  network and gives Caddy a fixed address outside the dynamic range. The app
  then trusts `X-Forwarded-For` from that address only, rather than from a
  range other containers could also hold. The cost is a subnet that must not
  overlap the VM's network; AWS default VPCs do. `SMS_SIMULATED` must be set
  explicitly, so a deployment cannot fall into or out of the tester panel by
  default.
- **Backups are encrypted with the owner's key when one is set.** A dump holds
  the token-signing key, so a leaked copy could mint assistant tokens. The
  script encrypts with `age` if `BACKUP_AGE_RECIPIENT` is set; the private key
  never reaches the VM. Encryption is opt-in only because the tool must be
  installed on the VM first. The runbook forbids copying unencrypted files off
  the VM.
- **The model harness signs in the way testers do (D1, D7).** The harness reads
  citizen OTPs from the Simulated SMS panel instead of the department's
  gateway console, so it never holds the department password. trd.md §9.2 is
  updated to match. The harness refuses to start unless all of these hold:
  - the target is loopback and equals the stack's advertised OAuth issuer;
  - the database is a `sewasetu_eval_*` database holding only `600000xxxx`
    mobiles (no supplied seed mobile has that prefix);
  - the planned numbers are unused;
  - each sign-in is visible in that database, which proves the app under test
    writes there.
- **Each run gets its own synthetic identities.** Three runs per persona on one
  database would otherwise trip the one-application rules and fail for the
  wrong reason. Mobiles, bank accounts and fixture numbers are therefore
  derived from the persona, run and slot. Persona cards hold machine-readable
  `checks` with the values they require, and the packaged validator refuses a
  pass that lacks any of them. Word checks (`required_words`) are
  deterministic whole-word matches, but they remain a heuristic for "explained
  the rule". The OTP/password check counts only requests aimed at the
  assistant, not explanations of where to type a code on the portal.
- **The report validator lives in the package, not in the harness.** The public
  dashboard re-validates both reports, so `model_report.py` ships in `src`. It
  rejects bearer tokens, signed tokens, upload tickets, OTP texts, document
  paths and non-synthetic phone numbers (including spaced and `+91` forms).
  Tool arguments are published only in the harness's redacted form. Each file
  is validated once per version (path, modification time, size), because the
  page is public and unthrottled.
