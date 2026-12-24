"""Make high-volume review a versioned installation choice."""

import sqlalchemy as sa
from alembic import op

revision = "0002_review"
down_revision = "0001_workspace"


def upgrade():
    op.add_column(
        "policies",
        sa.Column("review_at", sa.Integer, nullable=False, server_default="18"),
    )
    op.add_column("jobs", sa.Column("finished", sa.Integer, nullable=True))
