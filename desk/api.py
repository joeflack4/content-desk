"""The local web server. The shapes are in web/src/types.ts: change both together."""
from __future__ import annotations

import asyncio
import json
import os
import secrets
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import actions as A
from . import backup, chat, chat_tools, db, order, planning, posting, push, sync, unlinked, versions
from .models import Blast, File, Item
from .scan import MEDIA
from .vocab import APP, REPO, offline

HOSTS = {"127.0.0.1", "localhost"}
# Nothing from other sites is loaded, so a picture in a text or an issue can't report what you read. No site may show the app in a frame.
POLICY = "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
sender = push.Sender()
saver = backup.Saver()


def keep_fresh(minutes: float) -> None:
    """Reads what's new now, then again every so often, so that the app can stay on for weeks."""
    while True:
        try:
            r = sync.run(offline=offline())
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
    if not offline():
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


@app.exception_handler(A.Problem)
async def problem(_, e: A.Problem):
    return JSONResponse({"detail": str(e)}, e.status)


@app.exception_handler(backup.Later)
async def later(_, e: backup.Later):
    return JSONResponse({"detail": str(e)}, 409)


def change(work, **extra) -> dict:
    """Runs one change, keeps planning.json in step, and returns the new state of everything."""
    with chat.aside(), db.session() as s:
        planning.load(s)               # a git pull may have changed it
        out = work(s)
        s.flush()
        s.expire_all()
        planning.save(s)
        result = {"data": A.data(s), **extra, **(out if isinstance(out, dict) else {})}
    sender.poke()
    return result


def one(s, model, id_: int):
    return A.pick(s, model, [id_])[0]


class Text(BaseModel):
    subject: str = ""
    body: str
    hash: str
    together: bool = False


class NewVersion(BaseModel):
    platform: str
    subject: str = ""
    body: str


class Priority(BaseModel):
    target: Literal["items", "issues", "blasts"]
    ids: list[int]
    which: Literal["post", "creation"]
    level: int | None = None


class ItemChange(BaseModel):
    ids: list[int]
    status: str | None = None
    url: str | None = None
    platform: str | None = None
    audience: str | None = None


class Undo(BaseModel):
    undo: dict[str, Any]


class Issues(BaseModel):
    issues: list[int]


class NewBlast(BaseModel):
    name: str
    description: str = ""
    items: list[int] = []
    audience: str | None = None
    project: str | None = None
    post_priority: int | None = Field(None, ge=1, le=6)     # of all its posts


class BlastChange(BaseModel):
    name: str | None = None
    description: str | None = None
    audience: str | None = None
    project: str | None = None          # "": the project of its posts


class Move(BaseModel):
    to: int = Field(ge=1)
    seen: list[int]


class Settle(BaseModel):
    entries: list[tuple[str, str]]
    how: Literal["hide", "link", "open"]
    issue: int | None = None


class Title(BaseModel):
    title: str


class NewPost(BaseModel):
    platforms: list[str]
    title: str = ""
    subject: str = ""
    body: str


class Items(BaseModel):
    items: list[int]


class Link(BaseModel):
    model_config = {"populate_by_name": True}
    from_: int
    to: int
    kind: str

    def __init__(self, **d):
        super().__init__(**({"from_": d.pop("from"), **d} if "from" in d else d))


class Question(BaseModel):
    item: int
    blast: int | None = None
    text: str


class Chat(BaseModel):
    key: str = Field(pattern=r"^(blast|folder)-[\w-]+$")


class ChatChange(Chat):
    change: str


class Paths(BaseModel):
    paths: list[str]


class Sync(BaseModel):
    force: bool = False


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/data")
def get_data():
    with db.session() as s:
        return A.data(s)


@app.get("/api/items/{id_}/text")
def get_text(id_: int):
    with db.session() as s:
        return A.get_text(s, one(s, Item, id_))


@app.get("/api/items/{id_}/prompt")
def get_post_prompt(id_: int):
    with db.session() as s:
        return {"prompt": posting.for_post(s, one(s, Item, id_))}


@app.get("/api/blasts/{id_}/prompt")
def get_blast_prompt(id_: int):
    with db.session() as s:
        return {"prompt": posting.for_blast(one(s, Blast, id_))}


@app.put("/api/items/{id_}/text")
def put_text(id_: int, b: Text):
    return change(lambda s: {"text": A.save_text(s, one(s, Item, id_), b.subject, b.body, b.hash, b.together)})


@app.post("/api/items/{id_}/versions")
def post_version(id_: int, b: NewVersion):
    return change(lambda s: {"id": versions.add(s, one(s, Item, id_), b.platform, b.subject, b.body).id})


@app.delete("/api/items/{id_}")
def delete_item(id_: int):
    return change(lambda s: {"copy": versions.remove(s, one(s, Item, id_))})


@app.post("/api/priority")
def priority(b: Priority):
    def work(s):
        message, undo = A.set_priority(s, b.target, b.ids, b.which, b.level)
        return {"message": message, "undo": undo}
    return change(work)


@app.post("/api/undo")
def undo(b: Undo):
    return change(lambda s: A.undo(s, b.undo))


@app.patch("/api/items")
def patch_items(b: ItemChange):
    def work(s):
        given = b.model_dump(exclude_unset=True, exclude={"ids", "platform"})
        undo = A.update_items(s, b.ids, given) if given else {}
        if b.platform:
            for i in A.pick(s, Item, b.ids):
                A.set_platform(s, i, b.platform)
        return {"undo": undo or None}
    return change(work)


@app.put("/api/items/{id_}/title")
def put_title(id_: int, b: Title):
    def work(s):
        message, undo = versions.set_title(s, one(s, Item, id_), b.title)
        return {"message": message, "undo": undo}
    return change(work)


@app.put("/api/items/{id_}/issues")
def put_issues(id_: int, b: Issues):
    return change(lambda s: A.link_issues(s, one(s, Item, id_), b.issues))


@app.post("/api/blasts")
def post_blast(b: NewBlast):
    return change(lambda s: {"id": A.add_blast(s, b.name, b.description, b.items, b.audience, b.project, b.post_priority).id})


@app.patch("/api/blasts/{id_}")
def patch_blast(id_: int, b: BlastChange):
    def work(s):
        row = one(s, Blast, id_)
        if b.name is not None:
            if not b.name.strip():
                raise A.Problem("A blast needs a name")
            row.name = b.name.strip()
        if b.description is not None:
            row.description = b.description.strip()
        if b.audience is not None:
            row.audience = A.known_audience(b.audience)
        if b.project is not None:
            row.project = b.project.strip() or None
    return change(work)


@app.post("/api/blasts/{id_}/move")
def move_blast(id_: int, b: Move):
    def work(s):
        message, undo = A.move_blast(s, one(s, Blast, id_), b.to, b.seen)
        return {"message": message, "undo": undo}
    return change(work)


@app.put("/api/blasts/{id_}/items")
def put_blast_items(id_: int, b: Items):
    return change(lambda s: A.set_blast_items(s, one(s, Blast, id_), b.items))


@app.post("/api/blasts/{id_}/posts")
def post_post(id_: int, b: NewPost):
    return change(lambda s: {"ids": [i.id for i in versions.add_to_blast(s, one(s, Blast, id_), b.platforms, b.subject, b.body, b.title)]})


@app.delete("/api/blasts/{id_}")
def delete_blast(id_: int):
    return change(lambda s: s.delete(one(s, Blast, id_)))


@app.post("/api/unlinked")
def settle(b: Settle):
    def work(s):
        message, undo = unlinked.settle(s, b.entries, b.how, b.issue)
        return {"message": message, "undo": undo}
    return change(work)


@app.post("/api/links")
def post_link(b: Link):
    return change(lambda s: A.set_link(s, b.from_, b.to, b.kind, True))


@app.delete("/api/links")
def delete_link(b: Link):
    return change(lambda s: A.set_link(s, b.from_, b.to, b.kind, False))


@app.post("/api/items/{id_}/refresh")
def refresh(id_: int, blast: int | None = None):
    """Reads the files of this post's blast again. Not the rest, and not GitHub."""
    with db.session() as s:
        folders = chat.About(s, one(s, Item, id_), blast).folders
    chat.commit(folders)
    return all_data()


@app.get("/api/items/{id_}/uncommitted")
def get_uncommitted(id_: int, blast: int | None = None):
    with db.session() as s:
        folders = chat.About(s, one(s, Item, id_), blast).folders
    return {"files": backup.uncommitted(folders), "pushes": backup.remote()}


@app.post("/api/items/{id_}/commit")
def commit(id_: int, b: Paths, blast: int | None = None):
    """Only from the page: the chat has no tool for this."""
    if chat.LIVE:
        raise A.Conflict("Wait until Claude's answer is finished")
    with db.session() as s:
        about = chat.About(s, one(s, Item, id_), blast)
        name, folders = about.name, about.folders
    message = backup.commit_texts(folders, b.paths, name)
    chat.commit(folders)                # GitHub may have had something new
    return all_data(message=message)


def all_data(**extra) -> dict:
    with db.session() as s:
        return {"data": A.data(s), **extra}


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


@app.post("/api/sync")
def post_sync(b: Sync):
    r = sync.run(force=b.force, offline=offline())
    sender.poke()
    with db.session() as s:
        return {"data": A.data(s), "message": sync.message(r)}


@app.post("/api/github/push")
def post_push():
    if offline():
        raise A.Problem("GitHub isn't set up, or is switched off for this run")
    n, error = push.push()
    with db.session() as s:
        return {"data": A.data(s), "message": f"{A.count(n, 'issue')} updated on GitHub" + (f". {error}" if error else "")}


@app.get("/api/file")
def get_file(path: str):
    with db.session() as s:
        known = s.get(File, path)
    if not known or Path(path).suffix.lower() not in MEDIA or not (REPO / path).is_file():
        return JSONResponse({"detail": "No such file"}, 404)
    return FileResponse(REPO / path, headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox"})


DIST = APP / "web" / "dist"
if DIST.exists():
    app.mount("/", StaticFiles(directory=DIST, html=True))
