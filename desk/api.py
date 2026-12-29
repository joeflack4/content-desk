"""The local web server: the shared routes, the chat, and the threads that keep things fresh. The shapes are in web/src/types.ts."""
from __future__ import annotations

import asyncio
import json
import os
import secrets
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import chat, chat_tools, db, disk, order, push, space, sync
from .models import File, Item
from .routes import all_data, handlers, one, router
from .scan import MEDIA
from .settings import APP

HOSTS = {"127.0.0.1", "localhost"}
# Nothing from other sites is loaded, so a picture in a text or an issue can't report what you read. No site may show the app in a frame.
POLICY = "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
HERE = space.local()
sender = push.Sender()
saver = disk.Saver(HERE)
HERE.aside, HERE.poke = chat.aside, sender.poke
HERE.busy = lambda: "Wait until Claude's answer is finished" if chat.LIVE else None


def keep_fresh(minutes: float) -> None:
    """Reads what's new now, then again every so often, so that the app can stay on for weeks."""
    while True:
        try:
            r = sync.run(offline=HERE.offline)
            if r["error"] or r["files"]["read"] or (r["github"] or {}).get("changed"):
                print(db.now(), sync.message(r), flush=True)
            sender.poke()
        except Exception as e:      # such as a half-written file: the next round reads it again
            print(db.now(), f"Couldn't sync: {e!r}", flush=True)
        if sender.stop.wait(minutes * 60):
            return


@asynccontextmanager
async def lifespan(_):
    db.migrate()
    with db.session() as s:
        order.arrange(s)       # the first time, after an update
    if not HERE.offline:
        sender.start()
        sender.poke()      # what was left from last time
    if minutes := float(os.environ.get("DESK_SYNC_MINUTES", 0)):
        threading.Thread(target=keep_fresh, args=[minutes], daemon=True).start()
    if os.environ.get("DESK_COMMIT"):
        saver.start()
    yield
    if chat.LIVE:
        chat.LIVE.stop("Content Desk was stopped before this answer was finished.")
    sender.stop.set()
    saver.stop.set()


app = FastAPI(title="Content Desk", lifespan=lifespan, docs_url=None, redoc_url=None)


@app.middleware("http")
async def only_this_computer(request: Request, call_next):
    """The app can write files, so other websites open in the browser must not be able to call it."""
    host = request.headers.get("host", "").rsplit(":", 1)[0]
    origin = request.headers.get("origin")
    if host not in HOSTS or (origin and origin.split("//")[-1].rsplit(":", 1)[0] not in HOSTS):
        return JSONResponse({"detail": "Content Desk only answers this computer"}, 403)
    # The browser says where a call comes from. "same-site" is another program's page on this computer.
    if request.url.path.startswith("/api") and request.headers.get("sec-fetch-site", "none") not in ("same-origin", "none"):
        return JSONResponse({"detail": "Only Content Desk's own page can use this"}, 403)
    if request.method in ("POST", "PUT", "PATCH") and not request.headers.get("content-type", "").startswith("application/json"):
        return JSONResponse({"detail": "Send JSON"}, 415)
    r = await call_next(request)
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["X-Frame-Options"] = "DENY"
    r.headers.setdefault("Content-Security-Policy", POLICY)
    if request.url.path.startswith("/api"):
        r.headers["Cache-Control"] = "no-store"
    return r


handlers(app)
app.include_router(router)


class Question(BaseModel):
    item: int
    blast: int | None = None
    text: str


class Chat(BaseModel):
    key: str = Field(pattern=r"^(blast|folder)-[\w-]+$")


class ChatChange(Chat):
    change: str


@app.get("/api/health")
def health():
    return {"ok": True}


# ---------- the chat: see chat.py ----------
@app.get("/api/chat")
def get_chat(item: int, blast: int | None = None):
    with db.session() as s:
        return chat.view(s, one(s, Item, item), blast)


@app.post("/api/chat")
def post_question(b: Question, request: Request):
    chat.ask(b.item, b.blast, b.text, request.url.port or 80)
    return get_chat(b.item, b.blast)


@app.get("/api/chat/{key}/live")
async def live(key: str, request: Request):
    """Sends the answer again each time it grows, until it's finished. A page that opens halfway gets all of it."""
    turn = chat.LIVE

    async def send():
        if not turn or turn.chat["key"] != key:
            yield "event: end\ndata: {}\n\n"
            return
        sent = -1
        while not await request.is_disconnected():
            if turn.version != sent:
                with turn.lock:
                    sent, body, done = turn.version, json.dumps(chat.shown(turn.answer)), not turn.answer["running"]
                yield f"data: {body}\n\n"
                if done:
                    yield "event: end\ndata: {}\n\n"
                    return
            await asyncio.sleep(0.06)
    return StreamingResponse(send(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})


@app.post("/api/chat/stop")
def stop_chat(b: Chat):
    if chat.LIVE and chat.LIVE.chat["key"] == b.key:
        chat.LIVE.stop()
    return {"ok": True}


@app.post("/api/chat/new")
def new_chat(b: Chat):
    chat.archive(b.key)
    return {"ok": True}


@app.post("/api/chat/undo")
def undo_chat(b: ChatChange):
    chat.undo(b.key, b.change)
    return all_data(messages=[chat.shown(m) for m in chat.load(b.key)["messages"]])


@app.post("/api/chat/tools/{pass_}")
def chat_tool(pass_: str, b: dict[str, Any]):
    """Where Claude calls the app's own tools, with a pass that ends with the answer."""
    turn = chat.LIVE
    if not turn or not secrets.compare_digest(turn.pass_, pass_):
        return JSONResponse({"detail": "This answer is finished"}, 403)
    reply = chat_tools.answer(turn, b)
    return JSONResponse(reply) if reply else Response(status_code=202)


@app.get("/api/file")
def get_file(path: str):
    with db.session() as s:
        known = s.get(File, path)
    if not known or Path(path).suffix.lower() not in MEDIA or not (HERE.root / path).is_file():
        return JSONResponse({"detail": "No such file"}, 404)
    return FileResponse(HERE.root / path, headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox"})


DIST = APP / "web" / "dist"
if DIST.exists():
    app.mount("/", StaticFiles(directory=DIST, html=True))
