# Seva Setu: design note

The Director wants any AI assistant to help a citizen apply for the pension. Her IT
team expected made-up answers, privacy problems and skipped validations. Three
decisions carry most of my answer.

![One process, one set of rules, one database](diagrams/system.svg)

**1. The assistant is a second door to the same portal.** The MCP tools run in the
portal's process and call the same validator and create function as the web form. I
rejected a separate service with its own rules, because two copies drift, and the
test is that the assistant never gets anyone a pension the counter would not. The
cost is that a rule gap hits both channels, but one fix then closes both. I kept the
scheme deadline enforced with no test override: a pension rule should not bend for a
demo.

**2. Two MCP servers, built for two different people.** A citizen's identity comes
only from sign-in. The OTP and age proof go through the browser, so the model holds a
token and a document ID and nothing more. An officer has a named account, sees only
granted blocks and masked numbers, and decides with a reason recorded against their
name. I rejected one server with roles, because a citizen's model would still read
officer tools. I rejected automatic rejection on failed checks, because that changes
who decides.

**3. I judged the work by the database, through a real client.** Thirteen invented
people talked to Claude Code on a small model, and fixed checks then read the
database, audit trail and SMS. I did not let a model grade the result, because a
conversation can sound right and leave the wrong row. The first suite passed 9 of 13
and the final one 37 of 39 (95%). The portal did not change between them: the failures
were in my test people and harness, and the dashboard marks them as evaluation bugs.
The open findings are real: the assistant has no helpline to give, and a wrong bank
account cannot be edited.

**What I would do differently.** I would put a real client and the public deployment
first. I spent over two weeks on green tests over SQLite. The first PostgreSQL run and
the first real client both came on 30 October, so the path assessors will use was the
last thing I proved.

Full reasoning and diagrams: [DESIGN.md](DESIGN.md).
