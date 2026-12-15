# WhyChain

A voice viva coach for placement prep. It asks an OS, DBMS or CN question out
loud, listens to your spoken answer, and keeps asking **why** until your
explanation breaks. At the end you get a depth report: how far each
explanation held up, the exact "why" where it broke, and what was missing.

Most practice tools check whether you know *what* something is. Interviews and
vivas fail people one level deeper, on *why*. WhyChain is built to find that
level.

## How it works

```
browser                                  backend (FastAPI)
---------------------                    ------------------------------------
speechSynthesis speaks the line   <---   coach.py decides what to say next
mic -> volume-based end of answer        judge.py: ONE Gemini call per answer
    -> 16 kHz WAV upload           --->    transcribes and grades it
report page                       <---   SQLite keeps each session
```

- **questions.py**: 8 questions, each a ladder of 3 to 4 "why" levels with
  hand-written key points. Grading checks against these points, not against
  whatever the model believes.
- **coach.py**: the why-chain rules, in plain code:
  - a solid answer goes one level deeper;
  - the first partial answer gets one nudge;
  - a second partial, a wrong answer, or "I don't know" breaks the chain, and the coach explains the missing idea in two sentences.
- **judge.py**: one Gemini call takes the recorded answer, transcribes it and
  grades it against the key points, returning JSON in a fixed schema. The
  coach still checks the transcript first, so "repeat" or "I don't know" are
  handled by code, not by the model. Typed answers are graded the same way,
  falling back to an offline keyword grader if the call fails.

## Run it

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env             # then put your Gemini key in .env (optional:
                                 # without it the offline keyword grader is used)
uvicorn app.main:app --port 8000
```

Open http://localhost:8000, allow the microphone, press Start. Voice answers
need the Gemini key.

Tests: `cd backend && pytest`

## Trade-offs

- **Record and upload instead of live recognition.** Chrome's built-in speech
  recognition kept stopping right after it started, so the browser now records
  raw audio and Gemini transcribes it. That works in every browser and handles
  Indian English and CS terms, but costs about 2 to 7 seconds per answer and
  there are no live words on screen while you talk (a level meter instead).
- **One model call per answer.** Transcribing and grading together took the
  wait from about 8.4 s (two calls) to 2.0 to 6.6 s on the free tier.
- **Turn-taking, not interrupting.** A 3-second pause ends an answer; you
  can't talk over the coach.
- **Curated ladders instead of generated questions.** Only 8 topics, but the
  grading is anchored to points I checked, so the coach doesn't confidently
  teach something wrong.
- **The model grades, the code decides.** Depth, nudges and stopping rules are
  deterministic and unit-tested; only the judgement of one answer is fuzzy.

## Deliberately left out

Accounts and login, progress across sessions, Hindi or Hinglish answers,
interrupting the coach mid-sentence, streaming transcription.
