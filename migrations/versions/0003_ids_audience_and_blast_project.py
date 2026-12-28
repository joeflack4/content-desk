"""A lasting number for each post and blast, who it's for, and the project of a blast.

Revision ID: 0003
Revises: 0002
"""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("items", "blasts"):
        op.add_column(table, sa.Column("number", sa.Integer(), nullable=True))
        op.add_column(table, sa.Column("audience", sa.String(), nullable=True))
        op.execute(f"UPDATE {table} SET number = id")
    op.add_column("blasts", sa.Column("project", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("blasts", "project")
    for table in ("items", "blasts"):
        op.drop_column(table, "audience")
        op.drop_column(table, "number")
