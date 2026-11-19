import pytest
from datetime import datetime, timedelta, timezone
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.database.database import Base
from app.database.models import Telemetry
from app.services.telemetry_service import get_telemetry_for_analysis

@pytest.fixture
def db():
    engine = create_engine(
        "sqlite://",
        connect_args = {"check_same_thread": False},
        poolclass = StaticPool
    )

    TestingSessionLocal = sessionmaker(
        autocommit = False,
        autoflush = False,
        bind = engine
    )

    Base.metadata.create_all(bind = engine)
    session = TestingSessionLocal()
    now = datetime.now(timezone.utc)

    records = [
        Telemetry(
            agent_id = 5,
            session_id = "session-001",
            action = "read",
            resource = "reports",
            decision = "ALLOW",
            timestamp = now - timedelta(minutes = 10)
        ),
        Telemetry(
            agent_id = 5,
            session_id = "session-001",
            action = "delete",
            resource = "reports",
            decision = "DENY",
            timestamp = now - timedelta(minutes = 5)
        ),
        Telemetry(
            agent_id = 5,
            session_id = "session-002",
            action = "read",
            resource = "payments",
            decision = "ALLOW",
            timestamp = now
        ),
        Telemetry(
            agent_id = 10,
            session_id = "other-session",
            action = "read",
            resource = "reports",
            decision = "ALLOW",
            timestamp = now
        )
    ]

    session.add_all(records)
    session.commit()

    yield session

    session.close()
    Base.metadata.drop_all(bind = engine)
    engine.dispose()

def test_get_agent_telemetry(db):
    records = get_telemetry_for_analysis(
        db = db,
        agent_id = 5
    )

    assert len(records) == 3
    assert all(record.agent_id == 5 for record in records)

def test_filter_by_session(db):
    records = get_telemetry_for_analysis(
        db = db,
        agent_id = 5,
        session_id = "session-001"
    )

    assert len(records) == 2
    assert all(record.session_id == "session-001" for record in records)

def test_filter_by_time_range(db):
    now = datetime.now(timezone.utc)

    records = get_telemetry_for_analysis(
        db = db,
        agent_id = 5,
        start_time = now - timedelta(minutes = 7),
        end_time = now - timedelta(minutes = 3)
    )

    assert len(records) == 1
    assert records[0].action == "delete"

def test_records_are_ordered_by_timestamp(db):
    records = get_telemetry_for_analysis(
        db = db,
        agent_id = 5
    )

    timestamps = [record.timestamp for record in records]

    assert timestamps == sorted(timestamps)