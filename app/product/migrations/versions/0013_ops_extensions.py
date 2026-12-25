"""Add ML settings, webhook destinations, and DB-backed login rate-limit table."""

import time

import sqlalchemy as sa
from alembic import op

revision = "0013_ops_extensions"
down_revision = "0012_rule_history"


def upgrade():
    ml_table = op.create_table(
        "ml_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("monitor_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("threshold", sa.Float(), nullable=False, server_default="0.65"),
        sa.Column("updated", sa.Integer(), nullable=False),
        sa.Column("last_report", sa.JSON()),
    )
    op.create_table(
        "webhooks",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("name", sa.String(80), nullable=False, unique=True),
        sa.Column("url", sa.String(500), nullable=False),
        sa.Column("secret", sa.String(128)),
        sa.Column("events", sa.JSON(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created", sa.Integer(), nullable=False),
        sa.Column("last_status", sa.Integer()),
        sa.Column("last_error", sa.String(200)),
        sa.Column("last_sent", sa.Integer()),
    )
    op.create_table(
        "login_attempts",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("created", sa.Integer(), nullable=False),
        sa.Column("user_key", sa.String(64), nullable=False),
        sa.Column("ip_key", sa.String(64), nullable=False),
    )
    op.create_index("ix_login_attempts_created", "login_attempts", ["created"])
    op.create_index("ix_login_attempts_user_key", "login_attempts", ["user_key"])
    op.create_index("ix_login_attempts_ip_key", "login_attempts", ["ip_key"])
    op.get_bind().execute(
        ml_table.insert().values(
            id=1,
            monitor_enabled=False,
            threshold=0.65,
            updated=int(time.time()),
            last_report=None,
        )
    )
