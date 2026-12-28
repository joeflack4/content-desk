"""A new blast follows its post priority for a day. The ones that are here already keep their place.

Revision ID: 0006
Revises: 0005
"""
import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("blasts", sa.Column("new_until", sa.String(), nullable=True))
    op.add_column("blasts", sa.Column("placed_for", sa.Double(), nullable=True))


def downgrade() -> None:
    op.drop_column("blasts", "placed_for")
    op.drop_column("blasts", "new_until")
