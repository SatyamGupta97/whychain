"""HTTP API plus the static voice frontend.

POST /api/sessions               start a session, returns the first thing to say
POST /api/sessions/{id}/answer   send one transcribed answer, returns what to say next
GET  /api/sessions/{id}/report   the depth report
"""

from __future__ import annotations

import logging
import os
import threading
import uuid
from collections import defaultdict
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .coach import DEFAULT_CHAINS, handle_answer, report, start_session
from .judge import GeminiJudge, Judge, KeywordJudge
from .store import SessionStore

logging.basicConfig(level=logging.INFO)
# backend/.env holds GEMINI_API_KEY locally; it is gitignored. Real environment
# variables (e.g. on the host you deploy to) win over the file.
load_dotenv(Path(__file__).resolve().parents[1] / ".env")

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
MAX_ANSWER_CHARS = 2000  # a long spoken answer is ~300 words; cap what reaches the model


def _make_judge() -> tuple[Judge, str]:
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if key:
        model = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash")
        return GeminiJudge(api_key=key, model=model), f"gemini ({model})"
    return KeywordJudge(), "keyword (offline)"


class StartRequest(BaseModel):
    subjects: list[str] | None = None
    chains: int = Field(default=DEFAULT_CHAINS, ge=1, le=6)


class AnswerRequest(BaseModel):
    transcript: str = Field(max_length=MAX_ANSWER_CHARS)


def create_app(judge: Judge | None = None, db_path: str | None = None) -> FastAPI:
    app = FastAPI(title="WhyChain")
    if judge is None:
        judge, grader_name = _make_judge()
    else:
        grader_name = type(judge).__name__
    store = SessionStore(db_path or os.environ.get("WHYCHAIN_DB", "whychain.db"))
    # One answer at a time per session: a double-submit from the browser must not
    # grade the same level twice.
    locks: defaultdict[str, threading.Lock] = defaultdict(threading.Lock)

    @app.get("/api/config")
    def config() -> dict:
        return {"grader": grader_name}

    @app.post("/api/sessions")
    def start(body: StartRequest) -> dict:
        session, reply = start_session(uuid.uuid4().hex, body.subjects, body.chains)
        store.save(session)
        return {"session_id": session.id, "say": reply.say, "done": reply.done, "progress": reply.progress}

    @app.post("/api/sessions/{session_id}/answer")
    def answer(session_id: str, body: AnswerRequest) -> dict:
        with locks[session_id]:
            session = store.get(session_id)
            if session is None:
                raise HTTPException(404, "No such session")
            reply = handle_answer(session, body.transcript, judge)
            store.save(session)
        return {"say": reply.say, "done": reply.done, "progress": reply.progress}

    @app.get("/api/sessions/{session_id}/report")
    def get_report(session_id: str) -> dict:
        session = store.get(session_id)
        if session is None:
            raise HTTPException(404, "No such session")
        return report(session)

    @app.get("/report/{session_id}")
    def report_page(session_id: str) -> FileResponse:
        return FileResponse(FRONTEND / "report.html")

    if FRONTEND.exists():
        app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
    return app


app = create_app()
