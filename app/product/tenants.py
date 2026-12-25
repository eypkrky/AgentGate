"""Isolated multi-tenant provisioning and ASGI mounting (one DB/schema per tenant)."""

from __future__ import annotations

import os
import re
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit

from fastapi import FastAPI
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from . import auth
from .store import ROOT, Installation, connect, migrate

SLUG_RE = re.compile(r"^[a-z][a-z0-9-]{1,31}$")
RESERVED_SLUGS = frozenset(
    {"default", "system", "admin", "health", "v1", "static", "public", "api"}
)


def validate_slug(slug: str) -> str:
    value = (slug or "").strip()
    if not SLUG_RE.fullmatch(value) or value in RESERVED_SLUGS or "--" in value:
        raise ValueError("Geçersiz kiracı kimliği.")
    return value


def _tenants_root(root: Path | None = None) -> Path:
    return (root or (ROOT / ".local" / "tenants")).resolve()


def _schema_name(slug: str) -> str:
    return "tenant_" + validate_slug(slug).replace("-", "_")


def resolve_pg_url(pg_url: str | None = None) -> str | None:
    for candidate in (
        pg_url,
        os.getenv("AGENTGATE_POSTGRES_URL"),
        os.getenv("AGENTGATE_DB"),
    ):
        value = (candidate or "").strip()
        if value.startswith("postgresql"):
            return value
    return None


def safe_db_label(db_url: str) -> str:
    """Redact credentials before printing any database target to logs or terminals."""
    if not db_url:
        return ""
    if db_url.startswith("sqlite"):
        return db_url
    parsed = urlsplit(db_url)
    host = parsed.hostname or ""
    if parsed.port:
        host = f"{host}:{parsed.port}"
    netloc = f"***@{host}" if (parsed.username or parsed.password) else host
    return urlunsplit((parsed.scheme, netloc, parsed.path, parsed.query, ""))


def tenant_db_url(
    slug: str, *, base_url: str | None = None, root: Path | None = None
) -> str:
    clean = validate_slug(slug)
    pg = resolve_pg_url(base_url)
    if pg:
        sep = "&" if "?" in pg else "?"
        return f"{pg}{sep}options={quote(f'-csearch_path={_schema_name(clean)}', safe='')}"
    directory = _tenants_root(root) / clean
    return "sqlite:///" + (directory / "workspace.db").as_posix()


def provision_tenant(
    slug: str,
    *,
    store: str = "local",
    admin_name: str,
    password: str,
    root: Path | None = None,
    pg_url: str | None = None,
) -> dict:
    clean = validate_slug(slug)
    pg = resolve_pg_url(pg_url)
    if pg:
        import psycopg
        from psycopg import sql

        schema = _schema_name(clean)
        raw_pg = pg.replace("postgresql+psycopg://", "postgresql://", 1)
        with psycopg.connect(raw_pg, autocommit=True) as conn:
            conn.execute(
                sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(schema))
            )
        db_url = tenant_db_url(clean, base_url=pg)
        engine = create_engine(
            pg,
            connect_args={"options": f"-csearch_path={schema}"},
            hide_parameters=True,
            pool_pre_ping=True,
        )
        sessions = sessionmaker(engine, expire_on_commit=False)
        workspace_dir = None
    else:
        base_dir = _tenants_root(root) / clean
        workspace_dir = base_dir / "workspace.db.files"
        workspace_dir.mkdir(parents=True, exist_ok=True)
        sample = workspace_dir / "ornek.txt"
        if not sample.exists():
            sample.write_text(f"{clean} çalışma alanı örnek notu.\n", encoding="utf-8")
        db_url = tenant_db_url(clean, root=root)
        sessions = connect(db_url)
        engine = sessions.kw["bind"]

    migrate(engine)
    with sessions() as db:
        if db.get(Installation, 1) is None:
            auth.bootstrap(db, store, admin_name, password)
    return {
        "slug": clean,
        "store": store,
        "db_url": db_url,
        "display_target": safe_db_label(db_url),
        "workspace_dir": str(workspace_dir) if workspace_dir else None,
    }


def list_tenants(*, root: Path | None = None, pg_url: str | None = None) -> list[dict]:
    pg = resolve_pg_url(pg_url)
    if pg:
        import psycopg

        raw_pg = pg.replace("postgresql+psycopg://", "postgresql://", 1)
        with psycopg.connect(raw_pg) as conn:
            rows = conn.execute(
                "SELECT schema_name FROM information_schema.schemata "
                "WHERE schema_name LIKE 'tenant_%' ORDER BY schema_name"
            ).fetchall()
        items = []
        for (schema_name,) in rows:
            slug = schema_name[len("tenant_") :].replace("_", "-")
            try:
                clean = validate_slug(slug)
            except ValueError:
                continue
            url = tenant_db_url(clean, base_url=pg)
            items.append(
                {
                    "slug": clean,
                    "schema": schema_name,
                    "db_url": url,
                    "display_target": safe_db_label(url),
                    "workspace_dir": None,
                }
            )
        return items

    base = _tenants_root(root)
    if not base.is_dir():
        return []
    items = []
    for entry in sorted(base.iterdir()):
        if not entry.is_dir():
            continue
        try:
            clean = validate_slug(entry.name)
        except ValueError:
            continue
        db_file = entry / "workspace.db"
        if db_file.is_file():
            url = "sqlite:///" + db_file.as_posix()
            items.append(
                {
                    "slug": clean,
                    "db_url": url,
                    "display_target": safe_db_label(url),
                    "workspace_dir": str(entry / "workspace.db.files"),
                }
            )
    return items


def create_multi_tenant_app(tenant_apps: dict[str, FastAPI]) -> FastAPI:
    parent = FastAPI(
        title="AgentGate Multi-Tenant",
        version="0.6.0-dev",
        docs_url=None,
        redoc_url=None,
    )
    mounted: list[str] = []
    for slug, app in tenant_apps.items():
        clean = validate_slug(slug)
        parent.mount(f"/t/{clean}", app)
        mounted.append(clean)

    @parent.get("/health")
    def health():
        return {"tenants": sorted(mounted)}

    return parent
