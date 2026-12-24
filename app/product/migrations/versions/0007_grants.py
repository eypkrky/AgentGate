"""Per-agent tool grants are separate from existing order assignments."""

import sqlalchemy as sa
from alembic import op

revision = "0007_grants"
down_revision = "0006_iyzico"


def upgrade():
    op.create_table(
        "tool_grants",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("user", sa.String(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("agent", sa.String(), sa.ForeignKey("workers.id"), nullable=False),
        sa.Column("store", sa.String(), nullable=False),
        sa.Column("tool", sa.String(80), nullable=False),
        sa.Column("resource", sa.String(120), nullable=False),
        sa.Column("target", sa.String(64), nullable=False),
        sa.Column("review", sa.Boolean(), nullable=False),
        sa.Column("expiry", sa.Integer(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
    )
    op.create_index("grant_owner_expiry", "tool_grants", ["user", "expiry"])
