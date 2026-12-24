"""Capture existing firewall rules before recording future changes."""

import time

import sqlalchemy as sa
from alembic import op

revision = "0012_rule_history"
down_revision = "0011_firewall"


def upgrade():
    connection = op.get_bind()
    table = op.create_table(
        "firewall_revisions",
        sa.Column("version", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("created", sa.Integer(), nullable=False),
        sa.Column("actor", sa.String(32), nullable=False),
        sa.Column("operation", sa.String(12), nullable=False),
        sa.Column("source", sa.Integer()),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("rules", sa.JSON(), nullable=False),
    )
    rules = sa.Table("firewall_rules", sa.MetaData(), autoload_with=connection)
    rows = connection.execute(
        sa.select(rules).order_by(rules.c.priority, rules.c.created, rules.c.id)
    )
    snapshot = [dict(row) for row in rows.mappings()]
    connection.execute(
        table.insert().values(
            version=1,
            created=int(time.time()),
            actor="system",
            operation="BASE",
            total=len(snapshot),
            rules=snapshot,
        )
    )
