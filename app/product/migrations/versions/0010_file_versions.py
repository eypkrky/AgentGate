"""Local file snapshots and operation metadata."""

import sqlalchemy as sa
from alembic import op

revision = "0010_file_versions"
down_revision = "0009_quarantine"


def upgrade():
    op.create_table(
        "file_versions",
        sa.Column("seq", sa.Integer, primary_key=True),
        sa.Column("id", sa.String(32), unique=True, nullable=False),
        sa.Column("scope", sa.String(64), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("lineage", sa.String(32), nullable=False),
        sa.Column("number", sa.Integer, nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("state", sa.String(12), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("size", sa.Integer, nullable=False),
        sa.Column("stamp", sa.String(64)),
        sa.Column("source", sa.String(32)),
        sa.Column("actor", sa.String(32)),
        sa.Column("agent", sa.String(32)),
        sa.Column("operation", sa.String(32), nullable=False),
        sa.Column("created", sa.Integer, nullable=False),
    )
    op.create_index("file_versions_history", "file_versions", ["scope", "state", "seq"])
    op.create_index("ix_file_versions_operation", "file_versions", ["operation"])
