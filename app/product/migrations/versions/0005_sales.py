"""Independent checkout control for normal operations and post-restore quarantine."""

import sqlalchemy as sa
from alembic import op

revision = "0005_sales"
down_revision = "0004_shop"


def upgrade():
    op.add_column(
        "installation",
        sa.Column("shop_open", sa.Boolean, nullable=False, server_default=sa.true()),
    )
