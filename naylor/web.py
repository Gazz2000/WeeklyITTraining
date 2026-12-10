"""FastAPI app: chat page, progress API and streaming chat endpoint."""
import json
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import db, progress, tutor
from .curriculum import TRACKS

HERE = Path(__file__).parent
app = FastAPI(title="Naylor bot")
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")


@app.on_event("startup")
def _startup() -> None:
    db.init()
    from .cli import ensure_starter_pack
    ensure_starter_pack()


def _current() -> tuple[str, dict]:
    latest = db.latest_pack()
    if not latest:
        raise HTTPException(404, "No lesson pack yet. Run: python -m naylor weekly")
    return latest


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return (HERE / "templates" / "index.html").read_text(encoding="utf-8")


@app.get("/api/state")
def state() -> dict:
    week, pack = _current()
    statuses = progress.module_statuses(week)
    names = {t.id: t.name for t in TRACKS}
    return {
        "week": week,
        "title": pack["title"],
        "summary": pack["summary"],
        "modules": [
            {"index": i, "title": m["title"], "track": names.get(m["track_id"], m["track_id"]),
             "kind": m["kind"], "minutes": m["minutes"], "status": statuses.get(i, "not started")}
            for i, m in enumerate(pack["modules"])
        ],
        "in_brief": pack.get("in_brief", []),
        "progress": progress.summary(week),
        "track_names": names,
        "transcript": tutor.transcript(week),
    }


class ChatIn(BaseModel):
    text: str


@app.post("/api/chat")
def chat(body: ChatIn) -> StreamingResponse:
    text = body.text.strip()
    if not text:
        raise HTTPException(400, "empty message")
    week, pack = _current()

    def sse():
        for event in tutor.chat(text[:4000], week, pack):
            yield f"data: {json.dumps(event)}\n\n"

    return StreamingResponse(sse(), media_type="text/event-stream")


@app.get("/healthz")
def healthz() -> dict:
    return {"ok": True}
