"""What both apps answer: posts, blasts, priorities, files. The local app is api.py, the one on the web is web/app.py.

The shapes are in web/src/types.ts: change both together."""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import actions as A
from . import backup, comments, composing, db, github, planning, posting, push, space, sync, unlinked, versions
from .models import Blast, Item
from .story import About, commit as reread

router = APIRouter()


def handlers(app: FastAPI) -> None:
    """Problems reach the page in plain words."""
    @app.exception_handler(A.Problem)
    async def problem(_, e: A.Problem):
        return JSONResponse({"detail": str(e)}, e.status)

    @app.exception_handler(backup.Later)
    async def later(_, e: backup.Later):
        return JSONResponse({"detail": str(e)}, 409)

    @app.exception_handler(github.GithubError)
    async def no_github(_, e: github.GithubError):
        return JSONResponse({"detail": str(e)}, 502)


def change(work, **extra) -> dict:
    """Runs one change, keeps planning.json in step, and returns the new state of everything."""
    here = space.current()
    with here.aside(), db.session() as s:
        planning.load(s)               # a git pull may have changed it
        out = work(s)
        s.flush()
        s.expire_all()
        planning.save(s)
        result = {"data": A.data(s), **extra, **(out if isinstance(out, dict) else {})}
    here.poke()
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
    notes: str | None = None
    scheduled_on: str | None = None     # 2027-01-31
    scheduled_time: str | None = None   # 09:30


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


class Paths(BaseModel):
    paths: list[str]


class Words(BaseModel):
    text: str


class Address(BaseModel):
    platform: str
    url: str | None = None
    username: str | None = None


class Sync(BaseModel):
    force: bool = False


@router.get("/api/data")
def get_data():
    with db.session() as s:
        return A.data(s)


@router.get("/api/items/{id_}/text")
def get_text(id_: int):
    with db.session() as s:
        return A.get_text(s, one(s, Item, id_))


@router.get("/api/items/{id_}/prompt")
def get_post_prompt(id_: int):
    with db.session() as s:
        return {"prompt": posting.for_post(s, one(s, Item, id_))}


@router.get("/api/blasts/{id_}/prompt")
def get_blast_prompt(id_: int):
    with db.session() as s:
        return {"prompt": posting.for_blast(one(s, Blast, id_))}


@router.put("/api/items/{id_}/text")
def put_text(id_: int, b: Text):
    return change(lambda s: {"text": A.save_text(s, one(s, Item, id_), b.subject, b.body, b.hash, b.together)})


@router.post("/api/items/{id_}/versions")
def post_version(id_: int, b: NewVersion):
    return change(lambda s: {"id": versions.add(s, one(s, Item, id_), b.platform, b.subject, b.body).id})


@router.delete("/api/items/{id_}")
def delete_item(id_: int):
    return change(lambda s: {"copy": versions.remove(s, one(s, Item, id_))})


@router.post("/api/priority")
def priority(b: Priority):
    def work(s):
        message, undo = A.set_priority(s, b.target, b.ids, b.which, b.level)
        return {"message": message, "undo": undo}
    return change(work)


@router.post("/api/undo")
def undo(b: Undo):
    return change(lambda s: A.undo(s, b.undo))


@router.patch("/api/items")
def patch_items(b: ItemChange):
    def work(s):
        given = b.model_dump(exclude_unset=True, exclude={"ids", "platform"})
        undo = A.update_items(s, b.ids, given) if given else {}
        if b.platform:
            for i in A.pick(s, Item, b.ids):
                A.set_platform(s, i, b.platform)
        return {"undo": undo or None}
    return change(work)


@router.put("/api/items/{id_}/title")
def put_title(id_: int, b: Title):
    def work(s):
        message, undo = versions.set_title(s, one(s, Item, id_), b.title)
        return {"message": message, "undo": undo}
    return change(work)


@router.put("/api/items/{id_}/issues")
def put_issues(id_: int, b: Issues):
    return change(lambda s: A.link_issues(s, one(s, Item, id_), b.issues))


def talked(work) -> dict:
    """Comments aren't in planning.json, so nothing else has to be written."""
    with db.session() as s:
        item = work(s)
        s.flush()
        return {"data": A.data(s), "comments": comments.shown(s, item)}


@router.get("/api/items/{id_}/comments")
def get_comments(id_: int):
    with db.session() as s:
        return {"comments": comments.shown(s, one(s, Item, id_).id)}


@router.post("/api/items/{id_}/comments")
def post_comment(id_: int, b: Words):
    return talked(lambda s: comments.add(s, one(s, Item, id_), b.text))


@router.put("/api/comments/{id_}")
def put_comment(id_: int, b: Words):
    return talked(lambda s: comments.change(s, id_, b.text))


@router.delete("/api/comments/{id_}")
def delete_comment(id_: int):
    return talked(lambda s: comments.delete(s, id_))


@router.put("/api/posting")
def put_address(b: Address):
    return change(lambda s: composing.set_address(s, b.platform, b.model_dump(exclude_unset=True, exclude={"platform"})))


@router.post("/api/blasts")
def post_blast(b: NewBlast):
    return change(lambda s: {"id": A.add_blast(s, b.name, b.description, b.items, b.audience, b.project, b.post_priority).id})


@router.patch("/api/blasts/{id_}")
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


@router.post("/api/blasts/{id_}/move")
def move_blast(id_: int, b: Move):
    def work(s):
        message, undo = A.move_blast(s, one(s, Blast, id_), b.to, b.seen)
        return {"message": message, "undo": undo}
    return change(work)


@router.put("/api/blasts/{id_}/items")
def put_blast_items(id_: int, b: Items):
    return change(lambda s: A.set_blast_items(s, one(s, Blast, id_), b.items))


@router.post("/api/blasts/{id_}/posts")
def post_post(id_: int, b: NewPost):
    return change(lambda s: {"ids": [i.id for i in versions.add_to_blast(s, one(s, Blast, id_), b.platforms, b.subject, b.body, b.title)]})


@router.delete("/api/blasts/{id_}")
def delete_blast(id_: int):
    return change(lambda s: s.delete(one(s, Blast, id_)))


@router.post("/api/unlinked")
def settle(b: Settle):
    def work(s):
        message, undo = unlinked.settle(s, b.entries, b.how, b.issue)
        return {"message": message, "undo": undo}
    return change(work)


@router.post("/api/links")
def post_link(b: Link):
    return change(lambda s: A.set_link(s, b.from_, b.to, b.kind, True))


@router.delete("/api/links")
def delete_link(b: Link):
    return change(lambda s: A.set_link(s, b.from_, b.to, b.kind, False))


@router.post("/api/items/{id_}/refresh")
def refresh(id_: int, blast: int | None = None):
    """Reads the files of this post's blast again. Not the rest, and not GitHub."""
    with db.session() as s:
        folders = About(s, one(s, Item, id_), blast).folders
    reread(folders)
    return all_data()


@router.get("/api/items/{id_}/uncommitted")
def get_uncommitted(id_: int, blast: int | None = None):
    with db.session() as s:
        folders = About(s, one(s, Item, id_), blast).folders
    return {"files": backup.uncommitted(folders), "pushes": backup.remote()}


@router.post("/api/items/{id_}/commit")
def commit(id_: int, b: Paths, blast: int | None = None):
    """Only from the page: the chat has no tool for this."""
    if why := space.current().busy():
        raise A.Conflict(why)
    with db.session() as s:
        about = About(s, one(s, Item, id_), blast)
        name, folders = about.name, about.folders
    message = backup.commit_texts(folders, b.paths, name)
    reread(folders)                # GitHub may have had something new
    return all_data(message=message)


def all_data(**extra) -> dict:
    with db.session() as s:
        return {"data": A.data(s), **extra}


@router.post("/api/sync")
def post_sync(b: Sync):
    here = space.current()
    r = here.sync(b.force)
    here.poke()
    with db.session() as s:
        return {"data": A.data(s), "message": sync.message(r)}


@router.post("/api/github/push")
def post_push():
    if space.current().offline:
        raise A.Problem("GitHub isn't set up, or is switched off for this run")
    n, error = push.push()
    with db.session() as s:
        return {"data": A.data(s), "message": f"{A.count(n, 'issue')} updated on GitHub" + (f". {error}" if error else "")}
