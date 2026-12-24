"""Existing unscoped agent sessions retain order access only."""

import sqlalchemy as sa
from alembic import op

revision = "0008_delegation"
down_revision = "0007_grants"


def upgrade():
    op.add_column("logins", sa.Column("grant_id", sa.String(32), nullable=True))
