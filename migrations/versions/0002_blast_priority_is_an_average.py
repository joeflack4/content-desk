"""A blast's post priority is worked out from its posts, so it isn't kept.

Revision ID: 0002
Revises: 0001
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def rebuild(change) -> None:
    """SQLite makes a new table and drops the old one, which would empty blast_items too. So put its rows back."""
    con = op.get_bind()
    rows = [dict(r) for r in con.execute(sa.text("SELECT blast_id, item_id, position FROM blast_items")).mappings()]
    with op.batch_alter_table("blasts") as t:
        change(t)
    con.execute(sa.text("DELETE FROM blast_items"))
    if rows:
        con.execute(sa.text("INSERT INTO blast_items (blast_id, item_id, position) VALUES (:blast_id, :item_id, :position)"), rows)


def upgrade() -> None:
    def change(t):
        t.drop_constraint(op.f("ck_blasts_post"), type_="check")
        t.drop_column("post_priority")
    rebuild(change)


def downgrade() -> None:
    def change(t):
        t.add_column(sa.Column("post_priority", sa.Integer(), nullable=True))
        t.create_check_constraint(op.f("ck_blasts_post"), "post_priority IS NULL OR post_priority BETWEEN 1 AND 6")
    rebuild(change)
