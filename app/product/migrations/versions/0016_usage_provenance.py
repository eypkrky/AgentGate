"""Split token and cost provenance so migrated known amounts stay distinct from unknown."""

import sqlalchemy as sa
from alembic import op

revision = "0016_usage_provenance"
down_revision = "0015_budget_precision"


def upgrade():
    op.add_column(
        "budget_usage",
        sa.Column("token_source", sa.String(16), nullable=False, server_default="none"),
    )
    op.add_column(
        "budget_usage",
        sa.Column("cost_source", sa.String(16), nullable=False, server_default="none"),
    )
    conn = op.get_bind()
    conn.execute(
        sa.text(
            "UPDATE budget_usage SET token_source = 'legacy' WHERE tokens > 0"
        )
    )
    conn.execute(
        sa.text(
            "UPDATE budget_usage SET cost_source = 'legacy' WHERE cost_micro_usd > 0"
        )
    )
    conn.execute(
        sa.text(
            "UPDATE budget_usage SET cost_source = 'unknown' "
            "WHERE cost_micro_usd = 0 AND usage_source = 'unknown'"
        )
    )
