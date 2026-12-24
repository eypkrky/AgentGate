"""Recovery metadata for files removed from the local desktop workspace."""

import sqlalchemy as sa
from alembic import op

revision = "0009_quarantine"
down_revision = "0008_delegation"


def upgrade():
    op.create_table(
        "quarantine_items",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("job", sa.String(32), nullable=False, unique=True),
        sa.Column("scope", sa.String(64), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("size", sa.Integer, nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("created", sa.Integer, nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("restored", sa.Integer),
    )
    op.create_index(
        "quarantine_scope_state", "quarantine_items", ["scope", "state", "created"]
    )
