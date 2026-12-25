"""Add per-agent daily token/USD budgets and rolling usage tracking."""

import sqlalchemy as sa
from alembic import op

revision = "0014_budgets"
down_revision = "0013_ops_extensions"


def upgrade():
    op.create_table(
        "agent_budgets",
        sa.Column("agent", sa.String(32), sa.ForeignKey("workers.id"), primary_key=True),
        sa.Column("max_tokens_day", sa.Integer()),
        sa.Column("max_usd_day", sa.Float()),
        sa.Column("warn_pct", sa.Integer(), nullable=False, server_default="80"),
        sa.Column("updated", sa.Integer(), nullable=False),
    )
    op.create_table(
        "budget_usage",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("agent", sa.String(32), nullable=False),
        sa.Column("job_id", sa.String(32), nullable=False),
        sa.Column("tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cost_usd", sa.Float(), nullable=False, server_default="0"),
        sa.Column("created", sa.Integer(), nullable=False),
    )
    op.create_index("ix_budget_usage_agent", "budget_usage", ["agent"])
    op.create_index("ix_budget_usage_job_id", "budget_usage", ["job_id"])
    op.create_index("ix_budget_usage_created", "budget_usage", ["created"])
