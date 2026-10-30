# Seva Setu: why it is built this way

This is the reasoning behind the design, with the options I turned down and what each
choice cost. The one-page summary is in [DESIGN-NOTE.md](DESIGN-NOTE.md). What has
actually been run is in [STATUS.md](STATUS.md).

The job had three constraints. The portal stays the system of record. The assistant
follows the same rules as the counter and never gets anyone a pension the counter
would not. It has to work for older people on shared phones and kiosks, and for a
small model with limited turns.

## 1. One process, one set of rules

![Both assistants and the web form pass through one set of rules to one database](diagrams/system.svg)

**What I chose.** Everything runs in one Python process: the Flask portal, the
portal's OAuth server, and both MCP servers. The web form and the citizen tools call
the same `validate_application` and `create_application`.

**What I turned down.**

- A separate MCP service with its own rules. Two copies of a pension rule drift apart,
  and the Director's test is exact: nothing the counter would refuse.
- An MCP service calling a new HTTP API on the portal. The brief allowed this, but it
  adds a network hop and a contract to maintain, with no gain for one small deployment.

**What it cost.** One crash takes both assistants and the portal down together. A rule
gap also hits both channels. I accepted both: the second is the point of the design,
because one fix closes the gap everywhere. The Starlette adapter that joins Flask to
the MCP servers is deprecated, so I pinned the tested version.

## 2. Two MCP servers, not one with roles

![With one server a citizen's assistant lists officer tools; with two it cannot](diagrams/two-servers.svg)

**What I chose.** `/mcp/citizen` has 8 tools and `/mcp/officer` has 3. Each has its own
scope, role and token audience, checked on every call.

**What I turned down.** One server with a role check on each tool. The brief rules it
out, and the reason holds up: a citizen's model would still read officer tool names and
descriptions, and one forgotten check would expose an officer write.

**Why the two are shaped differently.** A citizen needs guidance, so the citizen tools
walk through eligibility, upload, preview and submit, and they refuse in plain words.
An officer needs speed and accountability, so the queue shows what is due first, each
case carries rule checks, and a decision needs a confirmation and a reason.

## 3. Secrets go around the model

![The OTP and the age proof go from the person to the portal in the browser](diagrams/citizen-path.svg)

**What I chose.** Sign-in uses the portal's own OAuth flow in a browser. The upload
tool returns a one-time link, and the proof goes straight to the portal. The model only
ever holds a token for that mobile and a document ID.

**What I turned down.**

- Typing the OTP into the chat. It puts a secret in a model's context on a shared phone.
- Sending proof bytes through a tool. That places a citizen's document in the model
  context, costs tokens and runs into size limits.
- A tool that takes a file path. The server cannot read the client's files.

**What it cost.** More steps: a browser sign-in and an upload link. In my first local
test, a long link wrapped in a narrow terminal and looked expired. A shorter link is
still an open improvement.

**Testers and OTPs.** No real SMS is sent on the test site, so assessors need their
codes. A public inbox would expose everyone's codes, and handing out the department
login gives away too much. A reserved range of test numbers fails because testers
invent their own numbers. So the test site shows each browser the messages for the
number it just entered, and never for a number already in the seed.

**Shared devices.** An access token is tied to its sign-in and checked on every call,
so signing out at a kiosk takes effect at once. Waiting for tokens to expire would have
left up to 20 minutes open. The cost is one database lookup per call.

## 4. Who can move an application

![Every application moves from PENDING to one end state, and each move belongs to one actor](diagrams/states.svg)

**Officers stay in charge.** Rule checks inform a decision and never make it. I turned
down automatic rejection because it changes who decides. Testers get a named officer
for two blocks, not the department account, so a decision really is recorded against a
name.

**The law outranks the officer after 15 days.** A pending case past the limit stands
approved. Officers cannot decide it, even before the nightly job has run, so nobody can
reject what the law has already approved.

**One person, one live application.** Besides one per mobile, I added one per person,
keyed on bank account and date of birth. The account alone would block spouses who
share one. The cost is that a new mobile with a new bank account can still apply again,
as it could at a counter.

**The pilot limits actions, not answers.** Applying and withdrawing through the
assistant work in Sonari and Rajapara only, as the Director asked for a subset of
blocks. Reading your own status works everywhere, because hiding a counter application
from a citizen who asks about it helps nobody.

**The deadline stays.** Applications close on 31 October 2026 at 23:59 IST on both
channels. I did not add an override or a test setting, because a pension rule should
not bend for a demo. The cost is real: after that minute, new citizens are refused, and
officers can decide only what was already filed.

**Withdraw, then apply again.** A citizen cannot edit a submitted application. That
matches the portal. My evaluations showed people fear losing their place, so this is
recorded as an open finding. After the deadline the assistant warns that a withdrawal
is final.

## 5. Evaluations that check the database

![A model plays the person, a real client plays the assistant, and fixed checks read the database](diagrams/eval-loop.svg)

**What I chose.** Thirteen invented people, each with a name, age, village, way of
talking, goal and required end state. Ten citizens cover the Director's story and the
IT team's three worries. Three officers cover approve, reject and a case past the
limit. Each runs three times through Claude Code on a small model.

**What I turned down.**

- Scripted turns alone. I kept them as a second suite, because they can fix the clock
  and test the deadline, but they prove nothing about a model.
- A direct API simulator. It would add a dependency and skip the real client.
- A model grading the result. A conversation can sound right and leave the wrong row,
  so the checks are fixed in advance and read rows, audit entries and the SMS.

**What the results mean.** The first suite passed 9 of 13, the second 35 of 39, and the
final 37 of 39 (95%), with citizens at 28 of 30 (93%) against my 80% target. The portal
did not change between them. The failures came from my own test setup: a card told an
officer she had no proof, the harness dropped a final "yes", and a kiosk card had no
village. I kept the first report, and the dashboard marks those gains as evaluation
bugs, because a rising number that came from fixing the test is easy to misread.

**What they found in the product.** The assistant has no helpline to give, since none
exists and only the department can supply one. I left that gap visible and did not let
the assistant invent one.

## 6. Tools a small model can follow

Assessors use a small model with limited turns, so the tools do the thinking the model
might not. Every input is typed, and every refusal carries a stable code and `isError`,
so a model cannot mistake it for success. Preview comes before submit, and submit needs
an explicit `declaration_confirmed`. Plain applications took 5 tool calls in all three
final runs of P1, under my limit of 6.

## 7. Deployment

**What I chose.** One VM, Docker Compose, and Caddy for HTTPS.

**What I turned down.** A managed platform means more accounts and cost for a pilot. Nginx
with manual certificates means more steps and more ways to get renewal wrong.

**What it cost.** One VM is a single point of failure. I accepted that for a test window,
and planned for it with restart policies, a health check, nightly backups and a written
restore.

## 8. What I would do differently

I would put a real client and the public deployment first. I spent over two weeks on
green tests over SQLite. The first PostgreSQL run and the first real client both came
on 30 October. Had they come first, the path assessors will use would have had the
most testing, where it had the least.

## What is not proven

As of 30 October 2026, these have not run: the HTTPS deployment, the backups and
restore, assistant clients other than Claude Code, write speed, and any load test. The
evaluations ran at commit `f347179`, and the release fixes came after it, so those fixes
have tests but no model run.
