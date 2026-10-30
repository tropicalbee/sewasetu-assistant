# Sewa Setu design note

The Director wants any AI assistant to be able to help a citizen apply for the pension.
Her IT team expected made-up answers, privacy problems and skipped validations. Three
decisions carry most of my answer.

<img src="diagrams/system.svg" alt="One process, one set of rules, one database" width="560">

## 1. The assistant is a second door to the same portal

- The MCP tools run in the portal's process and call the same validator and create function
- I turned down a separate service, because two copies of a rule drift apart
- The test is that the assistant never gets anyone a pension the counter would not
- Cost: a rule gap hits both channels, but one fix closes both
- I kept the scheme deadline enforced with no test override

## 2. Two MCP servers for two different people

- The handout's OAuth already kept OTPs and passwords away from client apps, so I built on it
- A citizen's identity comes only from sign-in, and proof goes through a one-time link
- The model holds a token and a document ID, nothing more
- An officer gets a named account, granted blocks and masked numbers
- Every decision has a reason recorded against that name
- I turned down one server with roles, because a citizen's model would read officer tools
- I turned down automatic rejection, because that changes who decides

## 3. I judged the work by the database, through a real client

- Thirteen invented people talked to Claude Code on a small model
- Fixed checks then read the database, audit trail and SMS
- No model grades the result: a conversation can sound right and leave the wrong row
- The first suite passed 9 of 13, and the final one 37 of 39 (95%)
- The portal did not change between them: the failures were in my test setup
- Open product findings: no helpline to give, and a wrong bank account cannot be edited

## What I would do differently

- I would put a real client and the public deployment first
- I spent over two weeks on green tests over SQLite
- The first PostgreSQL run and real client both came on 30 October
- So the path assessors will use was the last thing I proved

Full reasoning: [DESIGN.md](DESIGN.md). Problems found: [WHAT-BROKE.md](WHAT-BROKE.md).
