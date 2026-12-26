"""Keep draft ownership and ML revisions separate from confidential payloads."""

import sqlalchemy as sa
from alembic import op

revision = "0018_worker_state"
down_revision = "0017_event_sequence"


def upgrade():
    op.add_column("jobs", sa.Column("proposal_owner", sa.String(32)))
    op.add_column(
        "ml_settings",
        sa.Column("model_revision", sa.Integer(), nullable=False, server_default="0"),
    )
