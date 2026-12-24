"""Inventory, pickup orders, immutable status ledger and daily usage summaries."""

import sqlalchemy as sa
from alembic import op

revision = "0004_shop"
down_revision = "0003_oidc"


def upgrade():
    op.create_table(
        "products",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("title", sa.String(70), nullable=False, unique=True),
        sa.Column("notes", sa.String(150), nullable=False),
        sa.Column("roast", sa.String(16), nullable=False),
        sa.Column("color", sa.String(12), nullable=False),
        sa.Column("grams", sa.Integer, nullable=False),
        sa.Column("price", sa.Integer, nullable=False),
        sa.Column("stock", sa.Integer, nullable=False),
        sa.Column("active", sa.Boolean, nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.CheckConstraint("stock >= 0 AND price > 0 AND grams > 0"),
    )
    op.create_table(
        "purchases",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("digest", sa.String(64), nullable=False, unique=True),
        sa.Column("pickup", sa.String(64), nullable=False),
        sa.Column("signature", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("lines", sa.JSON, nullable=False),
        sa.Column("total", sa.Integer, nullable=False),
        sa.Column("created", sa.Integer, nullable=False),
        sa.Column("updated", sa.Integer, nullable=False),
        sa.CheckConstraint("total > 0"),
    )
    op.create_index("purchase_stage", "purchases", ["status", "id"])
    op.create_table(
        "purchase_events",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "purchase", sa.Integer, sa.ForeignKey("purchases.id"), nullable=False
        ),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("actor", sa.String(40), nullable=False),
        sa.Column("created", sa.Integer, nullable=False),
    )
    op.create_index("purchase_history", "purchase_events", ["purchase", "id"])
    op.create_table(
        "daily_reports",
        sa.Column("day", sa.String(10), primary_key=True),
        sa.Column("payload", sa.JSON, nullable=False),
        sa.Column("created", sa.Integer, nullable=False),
    )
    op.create_table(
        "alert_reads",
        sa.Column("user", sa.String, sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("cursor", sa.Integer, nullable=False),
    )
    op.create_index("audit_kind_id", "audit_events", ["kind", "id"])
