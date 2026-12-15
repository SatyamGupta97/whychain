"""Grading one spoken answer against one level's key points.

Two graders share one interface:
- KeywordJudge: offline and deterministic. Used in tests, when no API key is
  set, and as the fallback when the model call fails mid-session.
- GeminiJudge: asks Gemini for a verdict, the missing points, a nudge and a
  short explanation, constrained to a JSON schema.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Literal, Protocol

from pydantic import BaseModel, Field

from .questions import Question

log = logging.getLogger(__name__)

VERDICTS = ("solid", "partial", "wrong", "dont_know")


@dataclass
class Verdict:
    verdict: str
    missing: list[str] = field(default_factory=list)
    nudge: str = ""
    explanation: str = ""


class Judge(Protocol):
    def grade(self, question: Question, level: int, prompt: str, answer: str) -> Verdict: ...
    def explain(self, question: Question, level: int) -> str: ...


# --- offline grader ---------------------------------------------------------

_STOP = set(
    "a an the and or but if of to in on at by for with from as is are was were be been it its this that "
    "these those so each one two only not no can could would should will just than then them they their "
    "there which what why how when who all any some more most much many very also into out over same "
    "has have had does did do using use used get gets lets".split()
)


def _words(text: str) -> set[str]:
    # Crude stemming: the first 5 letters is enough to match "caches"/"cached".
    return {w[:5] for w in re.findall(r"[a-z0-9+]+", text.lower()) if w not in _STOP and len(w) > 2}


def _covered(key_point: str, answer_words: set[str]) -> bool:
    needed = _words(key_point)
    if not needed:
        return True
    return len(needed & answer_words) / len(needed) >= 0.5


class KeywordJudge:
    """Counts how many key points the answer mentions. Blunt, but predictable."""

    def grade(self, question: Question, level: int, prompt: str, answer: str) -> Verdict:
        points = question.levels[level].key_points
        answer_words = _words(answer)
        missing = [p for p in points if not _covered(p, answer_words)]
        coverage = 1 - len(missing) / len(points)
        if coverage >= 0.6:
            verdict = "solid"
        elif coverage > 0:
            verdict = "partial"
        else:
            verdict = "wrong"
        return Verdict(
            verdict=verdict,
            missing=missing,
            nudge=f"You're missing part of it. {question.levels[level].prompt}" if verdict == "partial" else "",
            explanation=self.explain(question, level) if verdict == "wrong" else "",
        )

    def explain(self, question: Question, level: int) -> str:
        points = question.levels[level].key_points
        return "The key idea: " + "; ".join(points) + "."


# --- Gemini grader ----------------------------------------------------------

class _GeminiVerdict(BaseModel):
    verdict: Literal["solid", "partial", "wrong"]
    missing: list[str] = Field(description="Key points from the list that the answer did not cover, copied verbatim.")
    nudge: str = Field(description="If partial: one short spoken follow-up question hinting at the missing idea without giving it away. Otherwise empty.")
    explanation: str = Field(description="If partial or wrong: at most two short spoken sentences giving the correct idea. Otherwise empty.")


_PROMPT = """You are grading one answer in a spoken CS viva for a placement candidate.

Question: {prompt}
Key points a correct answer must contain:
{points}

Candidate's answer (transcribed from speech, so expect recognition errors and loose grammar; judge the idea, not the wording):
\"\"\"{answer}\"\"\"

Grade it:
- solid: the substance is correct and it covers the central key points (paraphrase is fine; it does not need every detail).
- partial: some of it is right, but a central key point is missing or vague.
- wrong: incorrect, off-topic, or only restates the question.

Everything you write will be spoken aloud: plain sentences, no markdown, no lists, no symbols."""


class GeminiJudge:
    def __init__(self, api_key: str, model: str, fallback: KeywordJudge | None = None):
        from google import genai  # imported here so tests and offline mode don't need it

        self._client = genai.Client(api_key=api_key)
        self._model = model
        self._fallback = fallback or KeywordJudge()

    def grade(self, question: Question, level: int, prompt: str, answer: str) -> Verdict:
        points = question.levels[level].key_points
        try:
            parsed = self._ask(prompt, points, answer)
        except Exception:  # network, quota, bad JSON: keep the session alive
            log.exception("Gemini grading failed; using the keyword grader for this answer")
            return self._fallback.grade(question, level, prompt, answer)
        return Verdict(
            verdict=parsed.verdict,
            missing=[m for m in parsed.missing if m in points] or ([] if parsed.verdict == "solid" else list(points)),
            nudge=parsed.nudge.strip(),
            explanation=parsed.explanation.strip(),
        )

    def explain(self, question: Question, level: int) -> str:
        return self._fallback.explain(question, level)

    def _ask(self, prompt: str, points: tuple[str, ...], answer: str) -> _GeminiVerdict:
        from google.genai import types

        response = self._client.models.generate_content(
            model=self._model,
            contents=_PROMPT.format(prompt=prompt, points="\n".join(f"- {p}" for p in points), answer=answer),
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=_GeminiVerdict,
                temperature=0.2,
            ),
        )
        if isinstance(response.parsed, _GeminiVerdict):
            return response.parsed
        return _GeminiVerdict.model_validate(json.loads(response.text))
