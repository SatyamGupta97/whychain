from fastapi.testclient import TestClient

from app.judge import KeywordJudge
from app.main import create_app


def _client(tmp_path):
    return TestClient(create_app(judge=KeywordJudge(), db_path=str(tmp_path / "t.db")))


def test_a_full_session_over_http_ends_with_a_report(tmp_path):
    client = _client(tmp_path)
    started = client.post("/api/sessions", json={"subjects": ["DBMS"], "chains": 1}).json()
    assert started["say"].startswith("Hi!")
    sid = started["session_id"]

    reply = client.post(f"/api/sessions/{sid}/answer", json={"transcript": "I don't know"}).json()
    assert reply["done"] is True

    result = client.get(f"/api/sessions/{sid}/report").json()
    assert result["done"] is True
    assert result["chains"][0]["status"] == "broke"
    assert result["chains"][0]["depth"] == 0


def test_unknown_session_is_a_404(tmp_path):
    client = _client(tmp_path)
    assert client.post("/api/sessions/nope/answer", json={"transcript": "x"}).status_code == 404
    assert client.get("/api/sessions/nope/report").status_code == 404


def test_an_overlong_answer_is_rejected_before_grading(tmp_path):
    client = _client(tmp_path)
    sid = client.post("/api/sessions", json={}).json()["session_id"]
    response = client.post(f"/api/sessions/{sid}/answer", json={"transcript": "x" * 2001})
    assert response.status_code == 422


def test_a_session_survives_an_app_restart(tmp_path):
    first = _client(tmp_path)
    sid = first.post("/api/sessions", json={"chains": 2}).json()["session_id"]
    second = _client(tmp_path)  # same database file, fresh app
    assert second.post(f"/api/sessions/{sid}/answer", json={"transcript": "repeat"}).status_code == 200


class FakeAudioJudge(KeywordJudge):
    """Hears a fixed transcript and grades it with the keyword grader."""

    def __init__(self, text="", fail=False):
        self.text, self.fail, self.calls = text, fail, 0

    def grade_audio(self, question, level, prompt, audio, mime_type):
        self.calls += 1
        if self.fail:
            raise RuntimeError("model down")
        return self.text, self.grade(question, level, prompt, self.text)


def _voice_client(tmp_path, judge):
    return TestClient(create_app(judge=judge, db_path=str(tmp_path / "v.db")))


def _upload(client, sid, data=b"RIFF....WAVE"):
    return client.post(f"/api/sessions/{sid}/answer-audio", files={"audio": ("answer.wav", data, "audio/wav")})


def test_a_recorded_answer_is_transcribed_and_graded_in_one_call(tmp_path):
    judge = FakeAudioJudge("atomicity consistency isolation durability")
    client = _voice_client(tmp_path, judge)
    sid = client.post("/api/sessions", json={"subjects": ["DBMS"], "chains": 1}).json()["session_id"]
    reply = _upload(client, sid).json()
    assert reply["transcript"] == "atomicity consistency isolation durability"
    assert judge.calls == 1


def test_a_spoken_repeat_is_handled_by_the_coach_not_the_grade(tmp_path):
    client = _voice_client(tmp_path, FakeAudioJudge("can you repeat"))
    sid = client.post("/api/sessions", json={"chains": 1}).json()["session_id"]
    reply = _upload(client, sid).json()
    assert reply["done"] is False
    assert client.get(f"/api/sessions/{sid}/report").json()["chains"][0]["turns"] == []


def test_voice_answers_without_a_key_are_refused_clearly(tmp_path):
    client = _client(tmp_path)  # keyword grader cannot hear audio
    assert client.get("/api/config").json()["voice"] is False
    sid = client.post("/api/sessions", json={}).json()["session_id"]
    response = _upload(client, sid)
    assert response.status_code == 503
    assert "GEMINI_API_KEY" in response.json()["detail"]


def test_a_failed_model_call_is_a_502_and_changes_nothing(tmp_path):
    client = _voice_client(tmp_path, FakeAudioJudge(fail=True))
    sid = client.post("/api/sessions", json={"chains": 1}).json()["session_id"]
    assert _upload(client, sid).status_code == 502
    assert client.get(f"/api/sessions/{sid}/report").json()["chains"][0]["turns"] == []


def test_an_oversized_recording_is_rejected_before_the_model_call(tmp_path):
    judge = FakeAudioJudge("x")
    client = _voice_client(tmp_path, judge)
    sid = client.post("/api/sessions", json={}).json()["session_id"]
    assert _upload(client, sid, b"0" * 4_000_001).status_code == 413
    assert judge.calls == 0


def test_audio_for_an_unknown_session_is_a_404_without_a_model_call(tmp_path):
    judge = FakeAudioJudge("x")
    client = _voice_client(tmp_path, judge)
    assert _upload(client, "nope").status_code == 404
    assert judge.calls == 0
