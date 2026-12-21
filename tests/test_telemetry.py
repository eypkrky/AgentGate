from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.orm.session import Session
from sqlalchemy.pool import StaticPool
from app.database.database import Base
from app.services.telemetry_service import create_telemetry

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

def test_create_telemetry():
    Base.metadata.create_all(bind = engine)
    db = TestingSessionLocal()

    try:
        record = create_telemetry(
            db = db,
            agent_id = 5,
            session_id = "test-session-001",
            action = "read",
            resource = "reports",
            decision = "ALLOW",
            reason = "Matching allow rule found.",
            latency_ms = 12.5,
            context = {"source": "test"},
            execution_status="FAILED",
            error_type="ToolExecutionError",
            execution_time_ms=125.5
        )

        assert record.id is not None
        assert record.agent_id == 5
        assert record.session_id == "test-session-001"
        assert record.action == "read"
        assert record.resource == "reports"
        assert record.decision == "ALLOW"
        assert record.reason == "Matching allow rule found."
        assert record.latency_ms == 12.5
        assert record.context == {"source": "test"}
        assert record.execution_status == "FAILED"
        assert record.error_type == "ToolExecutionError"
        assert record.execution_time_ms == 125.5

    finally:
        db.close()
        Base.metadata.drop_all(bind = engine)