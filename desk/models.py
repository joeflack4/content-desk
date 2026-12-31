"""The tables. See docs/design.md for where each fact really lives."""
from __future__ import annotations

from sqlalchemy import JSON, BigInteger, Boolean, CheckConstraint, Float, ForeignKey, Integer, MetaData, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

LEVEL = "{0} IS NULL OR {0} BETWEEN 1 AND 6"


# Postgres sorts by language unless it's told not to. SQLite never does, and planning.json is in that order.
WORDS = String().with_variant(String(collation="C"), "postgresql")


class Base(DeclarativeBase):
    type_annotation_map = {str: WORDS}
    metadata = MetaData(naming_convention={"ix": "ix_%(column_0_label)s", "uq": "uq_%(table_name)s_%(column_0_name)s", "ck": "ck_%(table_name)s_%(constraint_name)s", "fk": "fk_%(table_name)s_%(column_0_name)s", "pk": "pk_%(table_name)s"})


class IssueLabel(Base):
    __tablename__ = "issue_labels"
    issue_number: Mapped[int] = mapped_column(ForeignKey("issues.number", ondelete="CASCADE"), primary_key=True)
    label_name: Mapped[str] = mapped_column(ForeignKey("labels.name", ondelete="CASCADE", onupdate="CASCADE"), primary_key=True, index=True)


class Label(Base):
    __tablename__ = "labels"
    name: Mapped[str] = mapped_column(primary_key=True)
    node_id: Mapped[str | None]
    color: Mapped[str] = mapped_column(default="888888")
    description: Mapped[str] = mapped_column(default="")


class Issue(Base):
    """A GitHub issue: usually one content idea, sometimes a setup task."""
    __tablename__ = "issues"
    __table_args__ = (CheckConstraint(LEVEL.format("creation_priority"), name="creation"), CheckConstraint(LEVEL.format("post_priority"), name="post"))
    number: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    node_id: Mapped[str]
    title: Mapped[str]
    body: Mapped[str] = mapped_column(Text, default="")
    state: Mapped[str]
    url: Mapped[str]
    created_at: Mapped[str]
    updated_at: Mapped[str] = mapped_column(index=True)
    creation_priority: Mapped[int | None]
    post_priority: Mapped[int | None]          # only used while it has no items
    effort: Mapped[str | None]
    boards: Mapped[list] = mapped_column(JSON, default=list)  # [{item, project, priority}]
    labels: Mapped[list[Label]] = relationship(secondary="issue_labels", lazy="selectin")


class Item(Base):
    """One thing to post in one place, or a clip that other videos use."""
    __tablename__ = "items"
    __table_args__ = (CheckConstraint(LEVEL.format("post_priority"), name="post"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[int | None]                 # the ID on screen. Also in planning.json, so it stays the same in a new database
    key: Mapped[str] = mapped_column(unique=True)
    folder: Mapped[str] = mapped_column(index=True)
    path: Mapped[str]
    section: Mapped[str | None]
    title: Mapped[str]
    title_set: Mapped[bool] = mapped_column(default=False, server_default="0")   # by hand, in content.yml. Else it comes from the text
    kind: Mapped[str]
    platform: Mapped[str]
    project: Mapped[str | None]
    text: Mapped[str] = mapped_column(Text, default="")
    text_hash: Mapped[str] = mapped_column(default="", index=True)
    words: Mapped[int] = mapped_column(default=0)
    chars: Mapped[int] = mapped_column(default=0)
    over_limit: Mapped[bool] = mapped_column(default=False)
    gaps: Mapped[list] = mapped_column(JSON, default=list)
    seconds: Mapped[float | None] = mapped_column(Float)
    updated_at: Mapped[str] = mapped_column(default="")
    missing: Mapped[bool] = mapped_column(Boolean, default=False)   # its file is gone, e.g. on another branch. Decisions are kept
    # Decisions: also in planning.json
    post_priority: Mapped[int | None]
    post_priority_from: Mapped[str | None]     # seed, blast, you
    status: Mapped[str] = mapped_column(default="draft")
    url: Mapped[str | None]
    posted_at: Mapped[str | None]
    audience: Mapped[str | None]               # users, devs
    notes: Mapped[str] = mapped_column(Text, default="", server_default="")
    scheduled_on: Mapped[str | None]           # 2027-01-31. When you want to post it: the app doesn't do that by itself
    scheduled_time: Mapped[str | None]         # 09:30, or only a date
    issues: Mapped[list["ItemIssue"]] = relationship(order_by="ItemIssue.position", cascade="all, delete-orphan", lazy="selectin")
    blasts: Mapped[list["BlastItem"]] = relationship(cascade="all, delete-orphan", lazy="selectin", back_populates="item")


class ItemIssue(Base):
    """Which issues an item belongs to. The first one is the main one. The number isn't a foreign key, so that a wrong one can be reported."""
    __tablename__ = "item_issues"
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"), primary_key=True)
    issue_number: Mapped[int] = mapped_column(primary_key=True, index=True)
    position: Mapped[int]


class Comment(Base):
    """Only here, not in planning.json: see comments.py."""
    __tablename__ = "comments"
    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[int | None]              # an account on the web. None: you, in the local app
    author: Mapped[str]
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str]
    edited_at: Mapped[str | None]


class Posting(Base):
    """A platform where you write new posts at another address than usual, or that needs your user name. See composing.py."""
    __tablename__ = "posting"
    platform: Mapped[str] = mapped_column(primary_key=True)
    url: Mapped[str | None]
    username: Mapped[str | None]


class Blast(Base):
    """Posts that go out together, for one feature or story. Its priority is the average of theirs."""
    __tablename__ = "blasts"
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[int | None]                 # as for posts
    slug: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str]
    description: Mapped[str] = mapped_column(default="")
    audience: Mapped[str | None]
    project: Mapped[str | None]                # only when it isn't simply the project of its posts
    manual: Mapped[int | None]                 # its place in the manual order, from 1. See order.py
    waiting: Mapped[bool] = mapped_column(default=False, server_default="0")   # had no post priority when it got its place
    new_until: Mapped[str | None]              # until then it follows its post priority. None: only you move it
    placed_for: Mapped[float | None]           # the post priority it got its place for, while it's new
    items: Mapped[list["BlastItem"]] = relationship(order_by="BlastItem.position", cascade="all, delete-orphan", lazy="selectin", back_populates="blast")


class BlastItem(Base):
    __tablename__ = "blast_items"
    blast_id: Mapped[int] = mapped_column(ForeignKey("blasts.id", ondelete="CASCADE"), primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"), primary_key=True, index=True)
    position: Mapped[int]
    blast: Mapped[Blast] = relationship(back_populates="items")
    item: Mapped[Item] = relationship(back_populates="blasts")


class ItemLink(Base):
    __tablename__ = "item_links"
    from_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"), primary_key=True)
    to_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"), primary_key=True, index=True)
    kind: Mapped[str] = mapped_column(primary_key=True)


class File(Base):
    """Every file that should belong to a post. Size and time say whether it has to be read again."""
    __tablename__ = "files"
    path: Mapped[str] = mapped_column(primary_key=True)
    folder: Mapped[str] = mapped_column(index=True)   # '' when it belongs to none
    size: Mapped[int] = mapped_column(Integer().with_variant(BigInteger, "postgresql"))
    mtime: Mapped[int] = mapped_column(BigInteger)
    claimed: Mapped[bool] = mapped_column(default=True)


class Settled(Base):
    """Something on the Unlinked page that you hid, or a file or folder that you linked. See unlinked.py."""
    __tablename__ = "settled"
    kind: Mapped[str] = mapped_column(primary_key=True)      # post, file, folder, link
    key: Mapped[str] = mapped_column(primary_key=True)
    issue: Mapped[int | None]                                # none: hidden


class LabelChange(Base):
    """A label change waiting to go to GitHub."""
    __tablename__ = "label_changes"
    __table_args__ = (UniqueConstraint("issue_number", "which"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    issue_number: Mapped[int] = mapped_column(ForeignKey("issues.number", ondelete="CASCADE"))
    which: Mapped[str]            # creation or post
    level: Mapped[int | None]     # none removes the label
    created_at: Mapped[str]


class SyncState(Base):
    __tablename__ = "sync_state"
    key: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[str]
