# Why Seva Setu is built this way

This is my reasoning for the design, with the options I turned down and what each
choice cost. [DESIGN-NOTE.md](DESIGN-NOTE.md) is the one-page summary, and
[STATUS.md](STATUS.md) records what has actually run.

## What I started with

The handout was a working Flask portal with about 100,000 applications, a simulated
SMS gateway and an OAuth 2.1 server with scopes for citizens and officers. It had
one departmental login for all officers. Its SMS inbox could be read by anyone at
`/__gateway/api/messages?to=<mobile>`, which included every citizen's OTP. The brief
asked for two MCP servers, with the portal staying the system of record.

The Director added the test that shaped the rest: an assistant must never get anyone
a pension the counter or paper form would not. It also has to work for older people
on shared phones and kiosks, and for a small model with limited turns.

## One process and one set of rules

![Both assistants and the web form pass through one set of rules to one database](diagrams/system.svg)

The Flask portal, the OAuth server and both MCP servers run in one Python process.
The web form and the citizen tools call the same `validate_application` and
`create_application`, and officer decisions on both channels use the same 15-day
boundary.

I considered a separate MCP service with its own rules, and turned it down because
two copies of a pension rule drift apart. I also considered having MCP call a new
HTTP API on the portal. The brief allowed it, but it adds a network hop and a contract
to maintain, and one small deployment gains nothing from either.

One crash now takes both assistants and the portal down together, and I accepted that
for a pilot. A rule gap also reaches both channels, as a review showed when a bank
account typed in Devanagari digits passed the one-person check on each. One fix closed
both. The Starlette adapter that joins Flask to the MCP servers is deprecated, so the
image pins the tested version.

## Two MCP servers

![With one server each client sees every tool; with two, a citizen token is refused at the officer endpoint](diagrams/two-servers.svg)

`/mcp/citizen` has 8 tools and `/mcp/officer` has 3. Each has its own scope, role and
token audience, checked on every call. The brief asked for separate endpoints, and I
agree with the reason it gave: with one server, a citizen's model would read officer
tool names and descriptions, and a forgotten role check would expose an officer write.

The two servers are shaped differently because the people are. The citizen tools walk
through eligibility, upload, preview and submit, and refuse in plain words. The
officer tools show what is due first, attach rule checks to each case, and require a
confirmation and a reason for every decision.

## Secrets go around the model

![The OTP and the age proof go from the person to the portal in the browser](diagrams/citizen-path.svg)

The handout's OAuth flow already kept OTPs and passwords away from client apps, so I
built on it. The upload tool returns a one-time link, and the proof goes straight to
the portal. The model only ever holds a token for that mobile and a document ID.

Sending proof bytes through a tool would have put a citizen's document in the model's
context, at a cost in tokens and against size limits. A tool taking a file path could
not work, because the server cannot read the client's files. The price of my choice is
extra steps: a browser sign-in and an upload link. In my first local test, a long link
wrapped in a narrow terminal and looked expired, and a shorter link is still an open
improvement.

Assessors need their OTPs, because no real SMS is sent on the test site. The handout's
open inbox was a release blocker, so I restricted it to the department account. Giving
assessors that login would hand over too much, and a reserved range of test numbers
fails because they invent their own. The test site shows each browser the messages for
the number it just entered, and never for a number already in the seed.

Shared devices drove one change to the handout's tokens. Each access token is now tied
to its sign-in and checked on every call, so signing out at a kiosk takes effect at
once. Before, a token kept working for up to 20 minutes. This adds one database lookup
per call.

## Who can move an application

![An application stays pending until an officer decides, the citizen withdraws, or the scheduler approves it after 15 days](diagrams/states.svg)

The Director asked for each decision to be recorded against the officer's name, and one
shared login cannot do that. I added named officers with block grants, and assessors
get one for two blocks. Rule checks inform the decision and never make it, because
automatic rejection would change who decides.

A pending case past 15 days stands approved by law. Officers cannot decide it, even
before the nightly job has run, so nobody can reject what is already approved.

The handout allowed one live application per mobile. I added one per person, keyed on
bank account and date of birth, so a second phone cannot get a second pension. The
account alone would block spouses who share one. A new mobile with a new bank account
can still apply again, as it could at a counter.

Applying and withdrawing through the assistant work in Sonari and Rajapara only,
because the Director asked for a subset of blocks. Reading your own status works in
every block, so a citizen can ask about a counter application from anywhere.

Applications close on 31 October 2026 at 23:59 IST on both channels. I added no
override or test setting, because a pension rule should not bend for a demo. After that
minute new citizens are refused, and officers can decide only what was already filed.

A citizen cannot edit a submitted application, which matches the portal. My evaluations
showed people fear losing their place, so it stays an open finding. After the deadline
the assistant warns that a withdrawal is final.

## Evaluations that check the database

![A model plays the person, a real client plays the assistant, and fixed checks read the database](diagrams/eval-loop.svg)

I invented thirteen people, each with a name, age, village, way of talking, goal and
required end state. Ten citizens cover the Director's story and the IT team's worries.
Three officers cover approve, reject and a case past the limit. Each ran three times
through Claude Code on a small model.

Scripted turns stayed as a second suite, because they can fix the clock and test the
deadline, but they prove nothing about a model. I turned down a direct API simulator
because it skips the real client. No model grades the result, because a conversation
can sound right and leave the wrong row. The checks are fixed in advance and read rows,
audit entries and the SMS.

| Suite | All people | Citizens (target 80%) | Officers |
|---|---|---|---|
| First, 1 run each | 9 of 13 (69%) | 7 of 10 (70%) | 2 of 3 |
| Second, 3 runs each | 35 of 39 (90%) | 28 of 30 (93%) | 7 of 9 |
| Final, 3 runs each | 37 of 39 (95%) | 28 of 30 (93%) | 9 of 9 |

The portal did not change between these suites. The failures came from my own setup: a
prompt told an officer she had no proof, the harness dropped a final "yes", and a kiosk
card had no village. I kept the first report, and the dashboard marks those gains as
evaluation bugs, because a number that rose by fixing the test is easy to misread.

The product findings are smaller and real. The assistant has no helpline to give, since
none exists and only the department can supply one, and I left that gap visible.

## Tools a small model can follow

Assessors use a small model with limited turns, so the tools carry the structure. Every
input is typed, and every refusal has a stable code and `isError`, so a model cannot
mistake it for success. Preview comes before submit, and submit needs an explicit
`declaration_confirmed`. A plain application took 5 tool calls in all three final runs
of P1, under my limit of 6.

## Deployment

I chose one VM, Docker Compose and Caddy for HTTPS. A managed platform means more
accounts and cost for a pilot, and Nginx with manual certificates means more steps. One
VM is a single point of failure, which I accepted for a test window and planned for
with restart policies, a health check, nightly backups and a written restore.

## What I would do differently

I would put a real client and the public deployment first. I spent over two weeks on
green tests over SQLite. The first PostgreSQL run and the first real client both came
on 30 October. Had they come first, the path assessors will use would have had the most
testing, where it had the least.

## Not yet proven

On 30 October 2026 these had not run: the HTTPS deployment, backups and restore,
assistant clients other than Claude Code, write speed and any load test. The evaluations
ran at commit `f347179`, and the release fixes came after it, so those fixes have tests
but no model run.
