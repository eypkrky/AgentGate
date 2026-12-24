"""Drop legacy shop tables and add firewall policy & session taint tables."""

import sqlalchemy as sa
from alembic import op

revision = "0011_firewall"
down_revision = "0010_file_versions"


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = set(inspector.get_table_names())
    for table in ("sandbox_payments", "purchase_events", "purchases", "products"):
        if table in existing:
            op.drop_table(table)
    install_cols = {c["name"] for c in inspector.get_columns("installation")}
    if "shop_open" in install_cols:
        with op.batch_alter_table("installation") as batch:
            batch.drop_column("shop_open")
    op.create_table(
        "firewall_rules",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("name", sa.String(80), nullable=False, unique=True),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("tool_pattern", sa.String(80), nullable=False, server_default="*"),
        sa.Column(
            "resource_pattern", sa.String(120), nullable=False, server_default="*"
        ),
        sa.Column("agent_id", sa.String(32)),
        sa.Column(
            "tainted_only", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column("action", sa.String(16), nullable=False),
        sa.Column("dlp_mode", sa.String(16), nullable=False, server_default="REDACT"),
        sa.Column("created", sa.Integer(), nullable=False),
        sa.Column("updated", sa.Integer(), nullable=False),
    )
    op.create_index(
        "ix_firewall_rules_active", "firewall_rules", ["enabled", "priority"]
    )
    op.create_table(
        "session_taints",
        sa.Column("session", sa.String(64), primary_key=True),
        sa.Column("user", sa.String(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("agent", sa.String(32)),
        sa.Column("severity", sa.String(24), nullable=False),
        sa.Column("source_tool", sa.String(80), nullable=False),
        sa.Column(
            "source_resource", sa.String(120), nullable=False, server_default=""
        ),
        sa.Column("signals", sa.JSON(), nullable=False),
        sa.Column("reads", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created", sa.Integer(), nullable=False),
        sa.Column("updated", sa.Integer(), nullable=False),
    )
    op.create_index("ix_session_taints_user", "session_taints", ["user"])
