"""HTTP API plus the static voice frontend.

POST /api/sessions                    start a session, returns the first thing to say
POST /api/sessions/{id}/answer-audio  upload one recorded answer (WAV); one Gemini call transcribes and grades it
POST /api/sessions/{id}/answer        send one answer as text (buttons like "repeat", silence)
GET  /api/sessions/{id}/report        the depth report
"""

from __future__ import annotations

import logging
import os
import threading
import uuid
from collections import defaultdict
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .coach import DEFAULT_CHAINS, Session, handle_answer, report, start_session
from .judge import GeminiJudge, Judge, KeywordJudge, PrecomputedJudge
from .questions import by_id
from .store import SessionStore

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)
# backend/.env holds GEMINI_API_KEY locally; it is gitignored. Real environment
# variables (e.g. on the host you deploy to) win over the file.
load_dotenv(Path(__file__).resolve().parents[1] / ".env")

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
MAX_ANSWER_CHARS = 2000      # a long spoken answer is ~300 words; cap what reaches the model
MAX_AUDIO_BYTES = 4_000_000  # 16 kHz mono 16-bit WAV is 32 KB/s, so about 2 minutes


def _from_env() -> tuple[Judge, str]:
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
        judge, grader_name = _from_env()
    else:
        grader_name = type(judge).__name__
    # Voice answers need a grader that can hear audio (Gemini); the offline
    # keyword grader only reads text.
    voice = hasattr(judge, "grade_audio")
    store = SessionStore(db_path or os.environ.get("WHYCHAIN_DB", "whychain.db"))
    # One answer at a time per session: a double-submit from the browser must not
    # grade the same level twice.
    locks: defaultdict[str, threading.Lock] = defaultdict(threading.Lock)

    def _load(session_id: str) -> Session:
        session = store.get(session_id)
        if session is None:
            raise HTTPException(404, "No such session")
        return session

    def _reply(session: Session, transcript: str, reply) -> dict:
        return {"transcript": transcript, "say": reply.say, "done": reply.done, "progress": reply.progress}

    def _answer(session_id: str, transcript: str) -> dict:
        with locks[session_id]:
            session = _load(session_id)
            reply = handle_answer(session, transcript[:MAX_ANSWER_CHARS], judge)
            store.save(session)
        return _reply(session, transcript, reply)

    @app.get("/api/config")
    def config() -> dict:
        return {"grader": grader_name, "voice": voice}

    @app.post("/api/sessions")
    def start(body: StartRequest) -> dict:
        session, reply = start_session(uuid.uuid4().hex, body.subjects, body.chains)
        store.save(session)
        return {"session_id": session.id, "say": reply.say, "done": reply.done, "progress": reply.progress}

    @app.post("/api/sessions/{session_id}/answer")
    def answer(session_id: str, body: AnswerRequest) -> dict:
        return _answer(session_id, body.transcript)

    @app.post("/api/sessions/{session_id}/answer-audio")
    def answer_audio(session_id: str, audio: UploadFile = File(...)) -> dict:
        if not voice:
            raise HTTPException(503, "Voice answers need GEMINI_API_KEY in backend/.env")
        data = audio.file.read(MAX_AUDIO_BYTES + 1)
        if len(data) > MAX_AUDIO_BYTES:
            raise HTTPException(413, "Answer recording is too long")
        with locks[session_id]:
            session = _load(session_id)  # 404 before spending a model call
            if session.done:
                return _reply(session, "", handle_answer(session, "", judge))
            chain = session.current
            try:
                # One call transcribes and grades; the coach's rules still decide
                # what happens next (e.g. a transcript of "repeat" is never graded).
                transcript, verdict = judge.grade_audio(
                    by_id(chain.question_id), chain.level, chain.current_prompt,
                    data, audio.content_type or "audio/wav")
            except Exception:
                log.exception("Transcribing and grading the recorded answer failed")
                raise HTTPException(502, "Could not process the recorded answer")
            reply = handle_answer(session, transcript[:MAX_ANSWER_CHARS], PrecomputedJudge(verdict, judge))
            store.save(session)
        return _reply(session, transcript, reply)

    @app.get("/api/sessions/{session_id}/report")
    def get_report(session_id: str) -> dict:
        return report(_load(session_id))

    @app.get("/report/{session_id}")
    def report_page(session_id: str) -> FileResponse:
        return FileResponse(FRONTEND / "report.html")

    if FRONTEND.exists():
        app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
    return app


app = create_app()
