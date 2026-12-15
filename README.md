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
browser (Chrome)                         backend (FastAPI)
---------------------                    ------------------------------------
speechSynthesis speaks the line   <---   coach.py decides what to say next
SpeechRecognition hears the answer --->  judge.py grades one answer (Gemini,
                                          or an offline keyword grader)
report page                       <---   SQLite keeps each session
```

- **questions.py**: 8 questions, each a ladder of 3 to 4 "why" levels with
  hand-written key points. Grading checks against these points, not against
  whatever the model believes.
- **coach.py**: the why-chain rules, in plain code:
  - a solid answer goes one level deeper;
  - the first partial answer gets one nudge;
  - a second partial, a wrong answer, or "I don't know" breaks the chain, and the coach explains the missing idea in two sentences.
- **judge.py**: Gemini grades one answer against the key points and returns
  JSON in a fixed schema. If the call fails (network, quota), that answer is
  graded by the offline keyword grader so the session keeps going.

## Run it

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env             # then put your Gemini key in .env (optional:
                                 # without it the offline keyword grader is used)
uvicorn app.main:app --port 8000
```

Open http://localhost:8000 in **Chrome**, allow the microphone, press Start.

Tests: `cd backend && pytest`

## Trade-offs

- **Browser speech instead of a voice API.** Free, no account, and anyone with
  Chrome can use a link. The cost: turn-taking instead of interrupting, and
  recognition quality depends on Chrome. A 3-second pause ends an answer.
- **Curated ladders instead of generated questions.** Only 8 topics, but the
  grading is anchored to points I checked, so the coach doesn't confidently
  teach something wrong.
- **The model grades, the code decides.** Depth, nudges and stopping rules are
  deterministic and unit-tested; only the judgement of one answer is fuzzy.

## Deliberately left out

Accounts and login, progress across sessions, Hindi or Hinglish answers,
interrupting the coach mid-sentence, Safari and Firefox support.
