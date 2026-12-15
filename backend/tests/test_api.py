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
