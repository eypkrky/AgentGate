"""Pre-provisioned OIDC identities and session authentication method."""

import sqlalchemy as sa
from alembic import op

revision = "0003_oidc"
down_revision = "0002_review"


def upgrade():
    op.add_column("users", sa.Column("external_id", sa.String(), nullable=True))
    op.create_index("ix_users_external_id", "users", ["external_id"], unique=True)
    op.add_column(
        "logins",
        sa.Column("method", sa.String(), nullable=False, server_default="local"),
    )
