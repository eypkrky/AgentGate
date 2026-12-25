"""Separate migration and runtime database roles for the local Compose stack."""

import os
import sys
from pathlib import Path
from urllib.parse import quote

import psycopg
import uvicorn
from psycopg import sql


def read_secret(name):
    value = (Path("/run/secrets") / name).read_text(encoding="utf8").strip()
    if len(value) < 32:
        raise ValueError("Veritabanı parolası en az 32 karakter gerektirir.")
    return value


def provision(connection, password):
    # Invoked only by the explicit setup container. Never include the password in CLI arguments.
    if not connection.execute(
        "SELECT 1 FROM pg_roles WHERE rolname='ag_web'"
    ).fetchone():
        connection.execute(
            sql.SQL("CREATE ROLE ag_web LOGIN PASSWORD {}").format(
                sql.Literal(password)
            )
        )
    connection.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
    connection.execute("GRANT USAGE ON SCHEMA public TO ag_web")
    connection.execute("GRANT SELECT ON ALL TABLES IN SCHEMA public TO ag_web")
    connection.execute(
        "GRANT INSERT, UPDATE ON users,workers,assignments,tool_grants,jobs,file_versions,quarantine_items,alert_reads,ml_settings TO ag_web"
    )
    connection.execute(
        "GRANT INSERT, UPDATE, DELETE ON logins,firewall_rules,session_taints,webhooks,login_attempts,agent_budgets,budget_usage TO ag_web"
    )
    connection.execute(
        "GRANT INSERT ON audit_events,policies,daily_reports,firewall_revisions TO ag_web"
    )
    connection.execute("GRANT UPDATE ON installation TO ag_web")
    connection.execute("GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO ag_web")


def run():
    setup = sys.argv[1:] != ["serve"]
    webpass = read_secret("runtime_password")
    user, password = (
        ("postgres", read_secret("db_password")) if setup else ("ag_web", webpass)
    )
    os.environ["AGENTGATE_DB"] = (
        f"postgresql+psycopg://{user}:{quote(password, safe='')}@db:5432/agentgate"
    )
    if setup:
        from .manage import main

        main()
        with psycopg.connect(
            host="db", dbname="agentgate", user=user, password=password
        ) as db:
            provision(db, webpass)
    else:
        uvicorn.run(
            "app.product.main:create_app",
            factory=True,
            host="0.0.0.0",
            port=8765,
            proxy_headers=False,
            access_log=False,
        )


if __name__ == "__main__":
    run()
