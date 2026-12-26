"""Preserve SQLite event cursors even after retention empties the audit log."""

import sqlalchemy as sa
from alembic import op

revision = "0017_event_sequence"
down_revision = "0016_usage_provenance"


def upgrade():
    conn = op.get_bind()
    if conn.dialect.name != "sqlite":
        return

    # Copy existing IDs and recreate the original indexes. PostgreSQL already
    # issues audit IDs from a sequence independent of the table's contents.
    with op.batch_alter_table(
        "audit_events", recreate="always", table_kwargs={"sqlite_autoincrement": True}
    ):
        pass

    # Retention may already have removed every event referenced by a reader.
    # Keep those cursors valid even when the copied table has no rows.
    conn.execute(
        sa.text(
            "INSERT INTO sqlite_sequence (name, seq) SELECT 'audit_events', 0 "
            "WHERE NOT EXISTS (SELECT 1 FROM sqlite_sequence WHERE name='audit_events')"
        )
    )
    conn.execute(
        sa.text(
            "UPDATE sqlite_sequence SET seq = MAX(seq, "
            "COALESCE((SELECT MAX(cursor) FROM alert_reads), 0)) "
            "WHERE name='audit_events'"
        )
    )
