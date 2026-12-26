from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from app.product import store
from app.product.insights import AlertRead
from app.product.store import Event, User, audit, connect, migrate


@pytest.mark.parametrize("existing_id", [None, 8, 41])
def test_sqlite_event_sequence_upgrade_preserves_ids_and_cursors(tmp_path, existing_id):
    sessions = connect("sqlite:///" + (tmp_path / "old.db").as_posix())
    engine = sessions.kw["bind"]
    cfg = Config()
    cfg.set_main_option(
        "script_location", str(Path(store.__file__).parent / "migrations")
    )
    try:
        with engine.begin() as conn:
            cfg.attributes["connection"] = conn
            command.upgrade(cfg, "0016_usage_provenance")
        with sessions() as db:
            db.add(User(id="reader", name="auditor", role="auditor"))
            db.flush()
            db.add(AlertRead(user="reader", cursor=22))
            if existing_id is not None:
                db.add(
                    Event(
                        id=existing_id,
                        actor="system",
                        kind="PAUSED",
                        ref="original",
                        detail={"code": "TEST"},
                    )
                )
            db.commit()

        migrate(engine)
        migrate(engine)
        indexes = {i["name"] for i in inspect(engine).get_indexes("audit_events")}
        assert {
            "audit_kind_id",
            "ix_audit_events_ref",
            "ix_audit_events_created",
        } <= indexes
        with sessions() as db:
            assert db.get(AlertRead, "reader").cursor == 22
            if existing_id is not None:
                assert db.get(Event, existing_id).detail == {"code": "TEST"}
            assert db.query(Event).count() == int(existing_id is not None)
            audit(db, "system", "PAUSED", "new")
            db.commit()
            high = db.query(Event).filter_by(ref="new").one().id
            assert high > max(22, existing_id or 0)
            db.query(Event).delete()
            db.commit()
            audit(db, "system", "PAUSED", "after-retention")
            db.commit()
            assert db.query(Event).one().id > high
    finally:
        engine.dispose()
