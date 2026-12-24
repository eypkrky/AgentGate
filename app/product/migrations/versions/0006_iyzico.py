"""Keep pre-existing orders payable at pickup."""

import sqlalchemy as sa
from alembic import op

revision = "0006_iyzico"
down_revision = "0005_sales"


def upgrade():
    op.add_column(
        "purchases",
        sa.Column("method", sa.String(16), server_default="cash", nullable=False),
    )
    op.create_table(
        "sandbox_payments",
        sa.Column(
            "purchase", sa.Integer, sa.ForeignKey("purchases.id"), primary_key=True
        ),
        sa.Column("conversation", sa.String(32), unique=True, nullable=False),
        sa.Column("token_digest", sa.String(64), unique=True),
        sa.Column("provider_id", sa.String(64), unique=True),
        sa.Column("token", sa.String(256)),
        sa.Column("page", sa.String(2048)),
        sa.Column("expires", sa.Integer, nullable=False),
        sa.Column("checked", sa.Integer, nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
    )
    op.create_index("ix_sandbox_waiting", "sandbox_payments", ["state", "expires"])
