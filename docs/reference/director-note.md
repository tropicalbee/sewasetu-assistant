# Director's note (transcript)

Source: `docs/reference/director-note.mp3` (identical to the supplied
`DIRECTOR-NOTE.mp3`). Machine-transcribed locally on 23 October 2026 with the
FFmpeg 9 `whisper` filter and the whisper.cpp `ggml-large-v3-turbo-q5_0` model,
then cleaned by hand for obvious mis-hearings and line breaks. The audio remains
the authoritative source; see the editorial notes at the end for every change
and for passages that are uncertain.

---

Welcome. You are the new Bharat Digital Fellow assigned to my department. Sit.
Have some tea. Let me tell you why you are here.

The old age pension is Rs 250 a month for any resident of Purvanchal aged 60 or
above. For a lot of people, it is a lifeline. Seva Setu is its portal. A citizen
verifies her mobile with an OTP, fills in her details and bank account, uploads
an age proof, and gets an application number. The block officer sees the queue
and approves or rejects. If nobody decides within 15 days, the law approves it
automatically through the system.

My team has given you the code and data. Last month in Sonari Block, a woman of
70 came to the counter with her grandson. On the bus, he had asked an AI
assistant on his phone, ChatGPT or Claude, to apply for her pension. It could
not. It even gave outdated information on the scheme. It had no way to talk to
our portal and make an application in a way that works for AI agents. And here
is the thing: they were okay to use the AI agent, but found our website not so
easy. I have heard the story with small variations from four blocks. Grandsons,
daughters, CSC operators themselves. If these assistants can book flights and
manage calendars, why can they not help a widow apply for what the law already
gives her?

Fellows from your last cohort built an MCP server so AI assistants could use the
Ministry of Statistics' official data. Do the same, but not for reading data:
for applying for something and getting an answer.

So this is the job. Make it possible for any AI assistant to help a citizen
apply for the pension and follow it up. Build on open standards. The assistant
talks to the portal through an official channel for AI agents; the portal
remains the system of record.

My IT team says AI will hallucinate, raise privacy concerns, skip validations.
There must be a way to do this reasonably well. Let's make the agent only work
for a subset of blocks of the portal.

By properly, I mean this. An AI assistant is just another way to apply,
following the same rules and validations as the portal, or that such a form
naturally should have. The assistant must never get anyone a pension the
counter or paper form would not. An application made from either place must be
visible in both. Our applicants are old. They share phones. They sit at kiosks.
The assistant must work for them, not for an engineer in a demo.

Some of the worry inside my office may ease if the approving officers get an AI
assistant too. How can it make their life easier and help them do the job well?
She should see what is waiting for her, look at her case, and approve or reject
it for the reason recorded against her name. That is a different design.

I will test it by pointing my own AI assistant at what you build and trying to
get an application made for an old woman, plus other scenarios I invent. Then I
will connect my officer's assistant and try to approve it. Afterwards, I will
look at my own portal to see what is actually there.

Before you build, sit at a counter for an hour in your head. Invent these people
in detail, [unclear] with them, and set up evals. Come and see me when it is up.
Send me a Loom video, no more than three minutes, showing what you achieved, the
design decisions across the two MCPs, your personas and evals, and what you
learned from them. All the best.

---

## Editorial notes

Corrections of clear mis-hearings:

| Raw transcription | Cleaned | Reason |
|---|---|---|
| "Kurwanchil" | Purvanchal | The state named throughout the portal |
| "Chad GPT" | ChatGPT | Product name |
| "from four blogs" | from four blocks | Blocks are the administrative unit in the brief |
| "with a / an OTP" | with an OTP | Repeated article across a segment break |
| "I will test it by possible. pointing" | I will test it by pointing | "possible" is a stray fragment at a segment break |

Uncertain passages, kept as transcribed or marked; check the audio before
relying on them:

- "There must be a way to do this reasonably well." followed by "By properly, I
  mean this." The first sentence may have been "...to do this properly", which
  the second sentence refers back to.
- "Invent these people in detail, [unclear] with them" — the word before "with
  them" was not captured (possibly "play" or "talk").
- The note does not name which blocks form the assistant subset.
