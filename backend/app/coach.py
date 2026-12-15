"""The why-chain: a small state machine that decides how deep to go.

The model only grades one answer at a time (see judge.py). Everything about the
flow is decided here, in plain code: when to go one level deeper, when to give
one nudge, when a chain has broken, and when the session ends. That keeps the
behaviour predictable, testable without a model, and easy to change live.

Rules for one chain (one question ladder):
- "solid" answer       -> go one level deeper; past the last level the chain is mastered.
- "partial" answer     -> one nudge at the same level; a second partial breaks the chain.
- "wrong" / "I don't know" / "skip" -> the chain breaks at this level.
When a chain breaks, the coach explains the missing idea in two sentences and
moves to the next question.
"""

from __future__ import annotations

import random
import re
from dataclasses import asdict, dataclass, field

from .judge import Judge, Verdict
from .questions import QUESTIONS, SUBJECTS, Question, by_id

DEFAULT_CHAINS = 3

# Spoken intents we handle without asking the model. Speech recognition gives us
# plain lowercase-ish text, so simple patterns are enough here.
_REPEAT = re.compile(r"\b(repeat|say (that|it) again|come again|pardon)\b")
_SKIP = re.compile(r"\b(skip|next question|pass)\b")
_DONT_KNOW = re.compile(
    r"\b(i )?(don'?t|do not) (know|remember)\b|\b(no idea|not sure|pata nahi|no clue)\b"
)
# Only treat the whole answer as an intent when it is short; a long answer that
# happens to contain "pass" (e.g. "messages pass through the router") is an answer.
_INTENT_MAX_WORDS = 6


@dataclass
class Turn:
    level: int
    prompt: str
    answer: str
    verdict: str
    missing: list[str] = field(default_factory=list)


@dataclass
class Chain:
    question_id: str
    level: int = 0
    nudged: bool = False
    status: str = "active"  # active | mastered | broke
    turns: list[Turn] = field(default_factory=list)
    # Set when the chain breaks: what the learner could not explain.
    broke_prompt: str | None = None
    broke_missing: list[str] = field(default_factory=list)
    explanation: str | None = None
    current_prompt: str = ""


@dataclass
class Session:
    id: str
    question_ids: list[str]
    chains: list[Chain] = field(default_factory=list)
    done: bool = False

    @property
    def current(self) -> Chain:
        return self.chains[-1]

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Session":
        chains = []
        for c in data["chains"]:
            turns = [Turn(**t) for t in c.pop("turns")]
            chains.append(Chain(turns=turns, **c))
        return cls(id=data["id"], question_ids=data["question_ids"], chains=chains, done=data["done"])


@dataclass
class Reply:
    say: str
    done: bool
    progress: dict


def pick_questions(subjects: list[str] | None, count: int, rng: random.Random) -> list[str]:
    """One question per subject first, so a 3-chain session covers OS, DBMS and CN."""
    wanted = [s for s in (subjects or SUBJECTS) if s in SUBJECTS] or list(SUBJECTS)
    pools = {s: [q for q in QUESTIONS if q.subject == s] for s in wanted}
    for pool in pools.values():
        rng.shuffle(pool)
    picked: list[Question] = []
    while len(picked) < count and any(pools.values()):
        for subject in wanted:
            if pools[subject] and len(picked) < count:
                picked.append(pools[subject].pop())
    return [q.id for q in picked]


def start_session(session_id: str, subjects: list[str] | None = None,
                  chains: int = DEFAULT_CHAINS, rng: random.Random | None = None) -> tuple[Session, Reply]:
    question_ids = pick_questions(subjects, chains, rng or random.Random())
    session = Session(id=session_id, question_ids=question_ids)
    opening = _open_chain(session)
    count = len(question_ids)
    intro = (
        f"Hi! I'll ask you {count} question{'s' if count != 1 else ''}, and after each answer I'll keep asking why, "
        "until we find the point where your explanation runs out. "
        "Say 'I don't know' whenever you're stuck, that's useful too. "
    )
    return session, Reply(say=intro + opening, done=False, progress=_progress(session))


def handle_answer(session: Session, answer: str, judge: Judge) -> Reply:
    if session.done:
        return Reply(say="This session is finished. Your report is ready.", done=True, progress=_progress(session))

    chain = session.current
    question = by_id(chain.question_id)
    level = question.levels[chain.level]
    text = answer.strip().lower()
    short = len(text.split()) <= _INTENT_MAX_WORDS

    if not text:
        return Reply(say="I didn't catch that. " + chain.current_prompt, done=False, progress=_progress(session))
    if short and _REPEAT.search(text):
        return Reply(say=chain.current_prompt, done=False, progress=_progress(session))

    if short and (_SKIP.search(text) or _DONT_KNOW.search(text)):
        verdict = Verdict(verdict="dont_know", missing=list(level.key_points), nudge="", explanation="")
    else:
        verdict = judge.grade(question, chain.level, chain.current_prompt, answer)

    chain.turns.append(Turn(level=chain.level, prompt=chain.current_prompt, answer=answer,
                            verdict=verdict.verdict, missing=verdict.missing))

    if verdict.verdict == "solid":
        chain.level += 1
        chain.nudged = False
        if chain.level >= len(question.levels):
            chain.status = "mastered"
            return _next_chain(session, "That's the whole chain, nicely done. ")
        chain.current_prompt = question.levels[chain.level].prompt
        return Reply(say="Good. " + chain.current_prompt, done=False, progress=_progress(session))

    if verdict.verdict == "partial" and not chain.nudged and verdict.nudge:
        chain.nudged = True
        chain.current_prompt = verdict.nudge
        return Reply(say="Partly there. " + verdict.nudge, done=False, progress=_progress(session))

    # wrong, dont_know, or a second partial: the chain breaks here.
    chain.status = "broke"
    chain.broke_prompt = level.prompt
    chain.broke_missing = verdict.missing or list(level.key_points)
    chain.explanation = verdict.explanation or judge.explain(question, chain.level)
    return _next_chain(session, "Let's stop this one here. " + chain.explanation + " ")


def report(session: Session) -> dict:
    """What the learner takes away: how deep each chain went and where it broke."""
    items = []
    for chain in session.chains:
        question = by_id(chain.question_id)
        depth = chain.level  # levels fully explained
        items.append({
            "subject": question.subject,
            "topic": question.topic,
            "opening_question": question.levels[0].prompt,
            "depth": depth,
            "max_depth": len(question.levels),
            "status": chain.status,
            "broke_at": chain.broke_prompt,
            "missing": chain.broke_missing,
            "explanation": chain.explanation,
            "turns": [asdict(t) for t in chain.turns],
        })
    weakest = sorted((i for i in items if i["status"] == "broke"), key=lambda i: i["depth"] / i["max_depth"])
    return {
        "session_id": session.id,
        "done": session.done,
        "chains": items,
        "revise_first": [f'{i["subject"]}: {i["topic"]}' for i in weakest],
    }


def _open_chain(session: Session) -> str:
    question = by_id(session.question_ids[len(session.chains)])
    chain = Chain(question_id=question.id, current_prompt=question.levels[0].prompt)
    session.chains.append(chain)
    return f"{question.subject}, {question.topic}. {chain.current_prompt}"


def _next_chain(session: Session, prefix: str) -> Reply:
    if len(session.chains) >= len(session.question_ids):
        session.done = True
        return Reply(say=prefix + "That's all the questions. Your depth report is ready on screen.",
                     done=True, progress=_progress(session))
    return Reply(say=prefix + "Next question. " + _open_chain(session), done=False, progress=_progress(session))


def _progress(session: Session) -> dict:
    chain = session.current
    question = by_id(chain.question_id)
    return {
        "question": len(session.chains),
        "of": len(session.question_ids),
        "topic": f"{question.subject}: {question.topic}",
        "level": min(chain.level, len(question.levels) - 1) + 1,
        "max_level": len(question.levels),
    }
