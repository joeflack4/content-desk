"""Notes and a date for each post, comments, and the addresses where each platform's new post is written.

Revision ID: 0008
Revises: 0007
"""
import sqlalchemy as sa
from alembic import op

from desk.models import WORDS

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("items", sa.Column("notes", sa.Text(), nullable=False, server_default=""))
    op.add_column("items", sa.Column("scheduled_on", WORDS, nullable=True))
    op.add_column("items", sa.Column("scheduled_time", WORDS, nullable=True))
    op.create_table(
        "comments",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("item_id", sa.Integer(), nullable=False),
        sa.Column("author_id", sa.Integer(), nullable=True),
        sa.Column("author", WORDS, nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("created_at", WORDS, nullable=False),
        sa.Column("edited_at", WORDS, nullable=True),
        sa.ForeignKeyConstraint(["item_id"], ["items.id"], name=op.f("fk_comments_item_id"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_comments")),
    )
    op.create_index(op.f("ix_comments_item_id"), "comments", ["item_id"])
    op.create_table(
        "posting",
        sa.Column("platform", WORDS, nullable=False),
        sa.Column("url", WORDS, nullable=True),
        sa.Column("username", WORDS, nullable=True),
        sa.PrimaryKeyConstraint("platform", name=op.f("pk_posting")),
    )


def downgrade() -> None:
    op.drop_table("posting")
    op.drop_table("comments")
    for name in ("scheduled_time", "scheduled_on", "notes"):
        op.drop_column("items", name)
