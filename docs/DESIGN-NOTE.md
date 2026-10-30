# Seva Setu design note

The Director wants any AI assistant to be able to help a citizen apply for the
pension. Her IT team expected made-up answers, privacy problems and skipped
validations. Three decisions carry most of my answer.

<img src="diagrams/system.svg" alt="One process, one set of rules, one database" width="560">

## The assistant is a second door to the same portal

The MCP tools run in the portal's process and call the same validator and create
function as the web form. A separate service would have needed its own copy of the
rules, and two copies drift. The Director's test is that the assistant never gets
anyone a pension the counter would not, so I kept one copy. A rule gap now hits both
channels, and one fix closes both. I kept the scheme deadline enforced with no test
override, because a pension rule should not bend for a demo.

## Two MCP servers for two different people

The handout's OAuth already kept OTPs and passwords away from client apps, and I
built on it. A citizen's identity comes only from sign-in, and the age proof goes
through a one-time link, so the model holds a token and a document ID. An officer
gets a named account, which the handout lacked, sees only granted blocks and masked
numbers, and decides with a reason recorded against their name. One server with
roles would still show a citizen's model the officer tools. I also turned down
automatic rejection on failed checks, because that changes who decides.

## I judged the work by the database, through a real client

Thirteen invented people talked to Claude Code on a small model, and fixed checks
then read the database, audit trail and SMS. I did not let a model grade the result,
because a conversation can sound right and leave the wrong row. The first suite
passed 9 of 13 and the final one 37 of 39 (95%). The portal did not change between
them. The failures were in my test people and harness, and the dashboard marks them
as evaluation bugs. Two findings about the product stay open: the assistant has no
helpline to give, and a wrong bank account cannot be edited.

## What I would do differently

I would put a real client and the public deployment first. I spent over two weeks on
green tests over SQLite. The first PostgreSQL run and the first real client both came
on 30 October, so the path assessors will use was the last thing I proved.

The full reasoning and diagrams are in [DESIGN.md](DESIGN.md).
