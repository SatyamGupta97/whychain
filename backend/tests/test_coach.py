import random

from app.coach import Session, handle_answer, pick_questions, report, start_session
from app.judge import KeywordJudge, Verdict
from app.questions import by_id


class ScriptedJudge:
    """Returns the verdicts we queue, so each rule can be tested on its own."""

    def __init__(self, *verdicts: str, nudge: str = "Why is that?"):
        self.queue = list(verdicts)
        self.nudge = nudge
        self.calls = 0

    def grade(self, question, level, prompt, answer):
        self.calls += 1
        v = self.queue.pop(0)
        return Verdict(verdict=v, missing=[] if v == "solid" else ["a point"],
                       nudge=self.nudge if v == "partial" else "", explanation="Here is the idea.")

    def explain(self, question, level):
        return "Here is the idea."


def _session(*question_ids):
    session, reply = start_session("s1", chains=len(question_ids), rng=random.Random(0))
    # Pin the questions so tests don't depend on the shuffle.
    session.question_ids = list(question_ids)
    session.chains[0].question_id = question_ids[0]
    session.chains[0].current_prompt = by_id(question_ids[0]).levels[0].prompt
    return session


def test_solid_answers_go_one_level_deeper_each_time():
    session = _session("os-deadlock")
    judge = ScriptedJudge("solid", "solid")
    handle_answer(session, "an answer", judge)
    reply = handle_answer(session, "another answer", judge)
    assert session.current.level == 2
    assert by_id("os-deadlock").levels[2].prompt in reply.say


def test_answering_every_level_masters_the_chain_and_ends_a_one_question_session():
    session = _session("dbms-normalization")  # 3 levels
    judge = ScriptedJudge("solid", "solid", "solid")
    for _ in range(3):
        reply = handle_answer(session, "answer", judge)
    assert session.current.status == "mastered"
    assert reply.done and session.done


def test_first_partial_gets_one_nudge_at_the_same_level():
    session = _session("os-deadlock")
    reply = handle_answer(session, "half an answer", ScriptedJudge("partial", nudge="And what forms the cycle?"))
    assert session.current.status == "active"
    assert session.current.level == 0
    assert "And what forms the cycle?" in reply.say
    assert session.current.current_prompt == "And what forms the cycle?"


def test_second_partial_at_the_same_level_breaks_the_chain():
    session = _session("os-deadlock", "cn-dns")
    judge = ScriptedJudge("partial", "partial")
    handle_answer(session, "half", judge)
    reply = handle_answer(session, "still half", judge)
    broken = session.chains[0]
    assert broken.status == "broke"
    assert broken.broke_prompt == by_id("os-deadlock").levels[0].prompt
    assert "Here is the idea." in reply.say
    assert "DNS" in reply.say  # moved on to the next question


def test_a_nudge_is_not_carried_into_the_next_level():
    session = _session("os-deadlock")
    judge = ScriptedJudge("partial", "solid", "partial")
    handle_answer(session, "half", judge)       # nudge at level 0
    handle_answer(session, "now full", judge)   # solid -> level 1
    reply = handle_answer(session, "half", judge)  # partial at level 1 deserves its own nudge
    assert session.current.status == "active"
    assert session.current.level == 1
    assert "Why is that?" in reply.say


def test_wrong_answer_breaks_the_chain_immediately():
    session = _session("os-deadlock", "cn-dns")
    handle_answer(session, "no", ScriptedJudge("wrong"))
    assert session.chains[0].status == "broke"
    assert len(session.chains) == 2


def test_i_dont_know_breaks_the_chain_without_calling_the_grader():
    session = _session("os-deadlock", "cn-dns")
    judge = ScriptedJudge()
    handle_answer(session, "I don't know", judge)
    assert judge.calls == 0
    assert session.chains[0].status == "broke"
    assert session.chains[0].turns[0].verdict == "dont_know"


import pytest


@pytest.mark.parametrize("said", ["i do not know", "I don't remember", "dont know", "pata nahi yaar", "no idea"])
def test_spoken_variants_of_i_dont_know_are_recognised(said):
    # Speech recognition writes "do not" in full as often as "don't".
    session = _session("os-deadlock", "cn-dns")
    judge = ScriptedJudge()
    handle_answer(session, said, judge)
    assert judge.calls == 0
    assert session.chains[0].turns[0].verdict == "dont_know"


def test_repeat_says_the_same_prompt_and_records_nothing():
    session = _session("os-deadlock")
    reply = handle_answer(session, "can you repeat", ScriptedJudge())
    assert reply.say == by_id("os-deadlock").levels[0].prompt
    assert session.current.turns == []


def test_a_long_answer_containing_an_intent_word_is_graded_as_an_answer():
    session = _session("cn-tcp-udp")
    judge = ScriptedJudge("solid")
    handle_answer(session, "tcp packets pass through routers and get acknowledged in order", judge)
    assert judge.calls == 1


def test_empty_transcript_asks_again():
    session = _session("os-deadlock")
    reply = handle_answer(session, "   ", ScriptedJudge())
    assert reply.say.startswith("I didn't catch that.")
    assert session.current.turns == []


def test_report_lists_broken_chains_shallowest_first():
    session = _session("os-deadlock", "cn-dns")
    judge = ScriptedJudge("solid", "wrong",  # deadlock breaks at level 1 of 4
                          "wrong")           # dns breaks at level 0 of 3
    for answer in ("a", "b", "c"):
        handle_answer(session, answer, judge)
    result = report(session)
    assert result["done"]
    assert [c["depth"] for c in result["chains"]] == [1, 0]
    assert result["revise_first"] == ["CN: DNS", "OS: Deadlocks"]


def test_session_survives_a_round_trip_through_storage():
    session = _session("os-deadlock", "cn-dns")
    handle_answer(session, "half", ScriptedJudge("partial"))
    restored = Session.from_dict(session.to_dict())
    assert restored.to_dict() == session.to_dict()


def test_three_question_session_covers_each_subject_once():
    ids = pick_questions(None, 3, random.Random(1))
    assert sorted(by_id(i).subject for i in ids) == ["CN", "DBMS", "OS"]


def test_keyword_judge_on_real_answers():
    judge = KeywordJudge()
    q = by_id("dbms-acid")
    assert judge.grade(q, 0, "", "atomicity consistency isolation and durability").verdict == "solid"
    assert judge.grade(q, 0, "", "it means atomicity, I forget the rest").verdict == "partial"
    assert judge.grade(q, 0, "", "it is a kind of SQL join").verdict == "wrong"
