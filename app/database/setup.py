from sqlalchemy import inspect, text

from app.database.models import Base


statements = {
    "final_decision": "ALTER TABLE telemetry ADD COLUMN final_decision VARCHAR",
    "risk": "ALTER TABLE telemetry ADD COLUMN risk JSON",
    "review": "ALTER TABLE telemetry ADD COLUMN review VARCHAR",
    "execution_status": """
        ALTER TABLE telemetry
        ADD COLUMN execution_status VARCHAR
        NOT NULL DEFAULT 'NOT_EXECUTED'
    """,
    "error_type": """
        ALTER TABLE telemetry
        ADD COLUMN error_type VARCHAR
    """,
    "execution_time_ms": """
        ALTER TABLE telemetry
        ADD COLUMN execution_time_ms FLOAT
    """
}


def prepare_database(engine):
    Base.metadata.create_all(bind=engine)
    with engine.begin() as connection:
        columns = {column["name"] for column in inspect(connection).get_columns("telemetry")}
        for name, sql in statements.items():
            if name not in columns:
                connection.execute(text(sql))
