
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database.database import Base
from app.database.models import Telemetry
from app.services.behavior_feature_service import analyze_agent_behavior


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool
    )

    TestingSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine
    )

    Base.metadata.create_all(bind=engine)

    session = TestingSessionLocal()
    now = datetime.now(timezone.utc)

    records = [
        Telemetry(
            agent_id=5,
            session_id="session-001",
            action="read",
            resource="reports",
            decision="ALLOW",
            latency_ms=10.0,
            timestamp=now - timedelta(minutes=10)
        ),
        Telemetry(
            agent_id=5,
            session_id="session-001",
            action="read",
            resource="reports",
            decision="ALLOW",
            latency_ms=20.0,
            timestamp=now - timedelta(minutes=5)
        ),
        Telemetry(
            agent_id=5,
            session_id="session-001",
            action="delete",
            resource="reports",
            decision="DENY",
            latency_ms=30.0,
            timestamp=now
        ),
        Telemetry(
            agent_id=10,
            session_id="other-session",
            action="read",
            resource="payments",
            decision="ALLOW",
            latency_ms=40.0,
            timestamp=now
        )
    ]

    session.add_all(records)
    session.commit()

    yield session

    session.close()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_analyze_agent_behavior(db):
    result = analyze_agent_behavior(
        db=db,
        agent_id=5
    )

    assert result["total_actions"] == 3
    assert result["allow_count"] == 2
    assert result["deny_count"] == 1
    assert result["deny_rate"] == pytest.approx(0.3333)
    assert result["unique_actions"] == 2
    assert result["unique_resources"] == 1
    assert result["avg_latency_ms"] == 20.0

    assert result["action_counts"] == {
        "read": 2,
        "delete": 1
    }

    assert result["resource_counts"] == {
        "reports": 3
    }


def test_analyze_agent_behavior_by_session(db):
    result = analyze_agent_behavior(
        db=db,
        agent_id=5,
        session_id="session-001"
    )

    assert result["total_actions"] == 3
    assert result["deny_count"] == 1
    assert result["unique_resources"] == 1


def test_analyze_agent_behavior_without_records(db):
    result = analyze_agent_behavior(
        db=db,
        agent_id=999
    )

    assert result["total_actions"] == 0
    assert result["allow_count"] == 0
    assert result["deny_count"] == 0
    assert result["action_counts"] == {}
    assert result["resource_counts"] == {}
