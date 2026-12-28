"""What was hidden or linked on the Unlinked page.

Revision ID: 0005
Revises: 0004
"""
import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "settled",
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("key", sa.String(), nullable=False),
        sa.Column("issue", sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint("kind", "key", name=op.f("pk_settled")))


def downgrade() -> None:
    op.drop_table("settled")
