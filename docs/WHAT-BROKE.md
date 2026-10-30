# What broke and how I fixed it

Every problem below was seen in a real run or review. Each fix has a test, unless noted.
[STATUS.md](STATUS.md) has the full record.

![When each kind of test first ran](diagrams/timeline.svg)

- SQLite tests could not show the PostgreSQL, container or real-client problems
- Those paths first ran on 30 October

## Found by checking requirements

- **The assistant promised an SMS that was never sent**
  - Cause: the web form sent it, the MCP tool did not
  - Fix: the tool now sends the same SMS after the database commit
- **Testers could not get an OTP**
  - Cause: closing the public SMS inbox left no way to read a code
  - Fix: a Simulated SMS panel showing each browser only its own number's messages
- **An automated client could not upload proof**
  - Cause: the upload needed a browser session
  - Fix: the one-time link now accepts a direct upload

## Found by the first real client

- **The upload link looked expired** (still open)
  - Cause: a long link wrapped in a narrow terminal and was copied broken
  - Next step: a shorter link or a copy button
- **Claude Code could not start its sign-in**
  - Cause: its default callback port could not be bound on my PC
  - Fix: a fixed `callbackPort` in the client config. Not a portal problem

## Found by the model suites

These were bugs in my test setup. The portal did not change.

- **A simulated officer kept leaving to find proof**
  - Cause: a line meant for citizens was shown to officers too
  - Fix: officer personas now decide in the conversation
- **A final "yes" never reached the assistant**
  - Cause: the harness dropped any message holding its stop marker
  - Fix: that message is now delivered, and the assistant has the last word
- **The kiosk persona could not finish**
  - Cause: its card had no village, and it did not know each citizen signs in separately
  - Fix: helper cards now carry those facts
- **Personas argued after a correct refusal**
  - Cause: nothing told them to accept it
  - Fix: personas now accept an explained refusal and stop

## Found by PostgreSQL and containers

- **Two concurrency gates failed**
  - Cause: every gate used the same bank account, so the one-person rule refused them
  - Fix: each gate now has its own account. This was a test-data bug, and the rule was right
- **The app could start while the seed was still loading**
  - Cause: the health check used a socket that was already open during the load
  - Fix: it now checks over TCP
- **The harness would not start**
  - Cause: the package was not installed in the virtual environment
  - Fix: the guide now sets `PYTHONPATH`
- **Port 8000 was open on all interfaces**
  - Fix: the base Compose file now binds to loopback only

## Found by reviews

- **Citizens' OTPs were readable by any officer**
  - Cause: the SMS inbox was open to every named officer, even disabled ones
  - Fix: department account only
- **A stranger could lock out a real officer**
  - Cause: five wrong passwords locked the account for everyone
  - Fix: the lock now applies per username and address
- **Every harness sign-in would have failed**
  - Cause: it used `127.0.0.1` while the app's issuer was `localhost`
  - Fix: it defaults to `localhost` and checks the issuer first
- **Nothing proved the app wrote to the checked database**
  - Fix: each sign-in must now appear in that database, or the suite stops

## Found by the release review

- **The closing date could be hidden**
  - Cause: an expired document error came first and sent citizens back to upload
  - Fix: the assistant now names the closure first and gives no upload link
- **A bank account in Devanagari digits passed the one-person rule**
  - Fix: both channels now require ASCII digits
- **A birth year of 1056 passed the age check**
  - Fix: both channels refuse an age over 120
- **Long text could crash the web form**
  - Cause: only the assistant checked field lengths
  - Fix: the limits moved into the shared rules
- **An anonymous upload could fill memory**
  - Cause: the adapter buffered the whole body before Flask's limit applied
  - Fix: a 7 MiB limit in the app and in Caddy
- **Status sign-in allowed endless date-of-birth guesses**
  - Fix: five wrong tries lock that number from that address for 15 minutes

## A bug I introduced while fixing

- A fix for double-pressing Send OTP left the previous person signed in on a kiosk
- The fourth review caught it
- Fix: a press for a different number now ends the old session

## Still open

- Non-English names print as `?` on the acknowledgment PDF
- The admin list has no search box
- No upload quota, so disk use needs watching on the VM
- No helpline exists to give citizens; only the department can supply one
- A wrong bank account cannot be edited, only withdrawn and applied for again
