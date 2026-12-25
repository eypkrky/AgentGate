"""Switch budget accounting to exact integer micro-USD and track usage provenance."""

import sqlalchemy as sa
from alembic import op

revision = "0015_budget_precision"
down_revision = "0014_budgets"


def upgrade():
    op.add_column("agent_budgets", sa.Column("max_micro_usd_day", sa.BigInteger()))
    op.add_column(
        "budget_usage",
        sa.Column(
            "cost_micro_usd", sa.BigInteger(), nullable=False, server_default="0"
        ),
    )
    op.add_column(
        "budget_usage",
        sa.Column(
            "usage_source", sa.String(16), nullable=False, server_default="unknown"
        ),
    )
    conn = op.get_bind()
    conn.execute(
        sa.text(
            "UPDATE agent_budgets "
            "SET max_micro_usd_day = CAST(ROUND(max_usd_day * 1000000) AS BIGINT) "
            "WHERE max_usd_day IS NOT NULL"
        )
    )
    conn.execute(
        sa.text(
            "UPDATE budget_usage "
            "SET cost_micro_usd = CAST(ROUND(cost_usd * 1000000) AS BIGINT) "
            "WHERE cost_usd > 0"
        )
    )
