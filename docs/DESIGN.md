# Why Sewa Setu is built this way

The options I turned down, and what each choice cost. See
[DESIGN-NOTE.md](DESIGN-NOTE.md) for the one-page summary and
[STATUS.md](STATUS.md) for what has actually run.

## What I started with

- A working Flask portal with about 100,000 applications
- A simulated SMS gateway, and an OAuth 2.1 server with citizen and officer scopes
- One departmental login shared by all officers
- An SMS inbox anyone could read at `/__gateway/api/messages?to=<mobile>`, OTPs included
- The brief: two MCP servers, with the portal as the system of record
- The Director's test: an assistant must never get anyone a pension the counter would not
- The users: older people on shared phones and kiosks, and a small model with limited turns

## One process and one set of rules

![Both assistants and the web form pass through one set of rules to one database](diagrams/system.svg)

- Chose: Flask, OAuth and both MCP servers in one Python process
- Chose: the web form and citizen tools share `validate_application` and `create_application`
- Turned down: a separate MCP service, because two copies of a rule drift apart
- Turned down: MCP calling a new HTTP API, because it adds a hop and a contract for no gain here
- Cost: one crash takes everything down, which I accepted for a pilot
- Cost: a rule gap reaches both channels, but one fix closes both
- Cost: the Flask adapter is deprecated, so the image pins the tested version

## Two MCP servers

![With one server each client sees every tool; with two, a citizen token is refused at the officer endpoint](diagrams/two-servers.svg)

- Chose: `/mcp/citizen` with 8 tools and `/mcp/officer` with 3
- Chose: separate scope, role and token audience, checked on every call
- Turned down: one server with roles, because a citizen's model would read officer tools
- Turned down the same option because one forgotten check would expose an officer write
- Citizen tools walk through eligibility, upload, preview and submit
- Officer tools show what is due first, with rule checks on each case

## Secrets go around the model

![The OTP and the age proof go from the person to the portal in the browser](diagrams/citizen-path.svg)

- Chose: the handout's OAuth flow, which keeps OTPs and passwords away from client apps
- Chose: a one-time upload link, so proof goes straight to the portal
- Turned down: proof bytes through a tool, which puts a document in the model's context
- Turned down: a file-path tool, because the server cannot read the client's files
- Cost: extra steps, a browser sign-in and an upload link
- Cost: a long link wrapped in a terminal in my first test, and is still open

Testers and OTPs:

- I closed the open inbox to the department account
- Sharing that login gives assessors too much
- A reserved test-number range fails, because they invent their own numbers
- Chose: each browser sees messages for the number it just entered, never a seeded number

Shared devices:

- Each access token is now tied to its sign-in and checked on every call
- Signing out at a kiosk takes effect at once, where a token used to last up to 20 minutes
- Cost: one database lookup per call

## Who can move an application

![An application stays pending until an officer decides, the citizen withdraws, or the scheduler approves it after 15 days](diagrams/states.svg)

- Named officers: one shared login cannot record a decision against a name
- Rule checks inform and never decide: automatic rejection changes who decides
- The law outranks the officer after 15 days, even before the nightly job runs
- One person, one live application, keyed on bank account and date of birth
- The account alone would block spouses who share one
- Cost: a new mobile with a new account can still apply again, as at a counter
- The pilot limits actions to Sonari and Rajapara; reading your own status works everywhere
- The deadline stays at 31 October 2026, 23:59 IST, with no override
- Cost: after it, new citizens are refused and officers decide only what was filed
- No edit after submitting, matching the portal; my evaluations show people fear this

## Evaluations that check the database

![A model plays the person, a real client plays the assistant, and fixed checks read the database](diagrams/eval-loop.svg)

- Chose: thirteen invented people, each run three times through Claude Code on a small model
- Ten citizens cover the Director's story and the IT team's worries
- Three officers cover approve, reject and a case past the limit
- Kept scripted turns as a second suite, because they can fix the clock and test the deadline
- Turned down: scripted turns alone, which prove nothing about a model
- Turned down: a direct API simulator, which skips the real client
- Turned down: a model grading the result, because a conversation can sound right and leave the wrong row

![Model suite pass rate](diagrams/results.svg)

- The portal did not change between these suites
- The gains came from fixing my test setup, and the dashboard marks them as evaluation bugs
- I kept the first report, because a number that rose by fixing the test is easy to misread
- Details are in [WHAT-BROKE.md](WHAT-BROKE.md)

## Tools a small model can follow

- Every input is typed
- Every refusal has a stable code and `isError`, so a model cannot mistake it for success
- Preview comes before submit, and submit needs `declaration_confirmed`
- A plain application took 5 tool calls in all three final runs of P1, under my limit of 6

## Deployment

- Chose: one VM, Docker Compose and Caddy for HTTPS
- Turned down: a managed platform, for its extra accounts and cost
- Turned down: Nginx with manual certificates, for its extra steps
- Cost: one VM is a single point of failure, which I accepted for a test window
- Planned for it with restart policies, a health check, nightly backups and a written restore

## What I would do differently

- I would put a real client and the public deployment first
- I spent over two weeks on green tests over SQLite
- The first PostgreSQL run and real client both came on 30 October

## Not yet proven

As of 30 October 2026:

- The HTTPS deployment, backups and restore
- Assistant clients other than Claude Code
- Write speed and any load test
- The release fixes: they came after commit `f347179`, so they have tests but no model run
