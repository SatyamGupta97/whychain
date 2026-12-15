# Submission note (draft: finish in your own words before submitting)

## Who it's for and why
Final-year students preparing for placement interviews and vivas.
<!-- Write your own reason here: the interview where you were rejected for lacking depth, and why you wanted a tool that finds where your "why" runs out. -->

## What broke, and what I did about it
Keep adding to this list while you test. Only real failures go here.

1. **"I do not know" was graded as an answer.** Speech recognition often writes
   "do not" in full, and my pattern only matched "don't know". Found by running
   a full session; fixed the pattern and added tests for spoken variants.
2. **"I'll ask you 1 questions."** Found in the same run; fixed.
3. **Answers containing "pass" or "skip"** (e.g. "packets pass through the
   router") could have been read as "skip this question". Intent words now
   only count in short replies of 6 words or fewer.
4. **The coach spoke but never waited for an answer** (first real test with a
   mic). Chrome's built-in SpeechRecognition stopped a moment after starting;
   the app read that as an empty answer and moved on. First fix: restart
   recognition when it stops before any speech. It still failed: the mic icon
   blinked on and off in a loop, because Chrome kept stopping every restart.
   Real fix: stop depending on Chrome's recognizer. The browser now records raw
   audio, detects the end of the answer by volume (3 s of quiet), and uploads a
   16 kHz WAV that Gemini transcribes.
5. **That made each answer slow: 8.4 s** before the coach replied, because
   transcribing and grading were two Gemini calls in a row. Measured the free
   tier: the same transcription took 3.6 to 23 s depending on settings and
   luck; "low thinking" was the most consistent. Now one call transcribes and
   grades together with low thinking: 2.0 to 6.6 s.
<!-- Add what happens when you and your tester try it: answers cut off by the 3 s pause, accent or jargon misheard (e.g. "TLB", "ACID"), the voice not loading, Gemini grading too harshly or too leniently. -->

## What the other person said or did
<!-- Fill in after your tester tries it. Quote them. -->

## Next week
<!-- Your call. Ideas: Hinglish answers, a longer question bank, progress across sessions, interrupting the coach, grading with the whole chain as context. -->

## Tools and AI used
FastAPI, SQLite, the browser's Web Speech API (speech recognition and synthesis), Google Gemini for grading, Claude Code for building.
