"""Isolated multi-tenant provisioning and ASGI mounting (one DB/schema per tenant)."""

from __future__ import annotations

import os
import re
from contextlib import AsyncExitStack, asynccontextmanager
from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit, urlunsplit

from fastapi import FastAPI
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from . import auth
from .recovery import lifespan as app_lifespan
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
    """Redact credentials and arbitrary query parameters before printing any DB target."""
    if not db_url:
        return ""
    parsed = urlsplit(db_url)
    if db_url.startswith("sqlite"):
        return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", ""))
    host = parsed.hostname or ""
    if parsed.port:
        host = f"{host}:{parsed.port}"
    netloc = f"***@{host}" if (parsed.username or parsed.password) else host
    schema_query = ""
    if parsed.query:
        opts = parse_qs(parsed.query).get("options", [])
        for item in opts:
            match = re.search(r"search_path=(tenant_[a-z0-9_]+)", item)
            if match:
                schema_query = f"schema={match.group(1)}"
                break
    return urlunsplit((parsed.scheme, netloc, parsed.path, schema_query, ""))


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

    try:
        migrate(engine)
        with sessions() as db:
            installed = db.get(Installation, 1)
            if installed is None:
                auth.bootstrap(db, store, admin_name, password)
            elif installed.store != store:
                raise ValueError("Bu kiracı farklı bir mağazaya kayıtlı.")
    finally:
        # Provisioning owns its pool. Do not keep a Windows file handle open.
        engine.dispose()
    return {
        "slug": clean,
        "store": store,
        "created": installed is None,
        "ready": True,
        "db_url": db_url,
        "display_target": safe_db_label(db_url),
        "workspace_dir": str(workspace_dir) if workspace_dir else None,
    }


@lru_cache(maxsize=1)
def _schema_head() -> str:
    from alembic.script import ScriptDirectory

    return ScriptDirectory(str(Path(__file__).parent / "migrations")).get_current_head()


def _read_installation(sessions):
    try:
        with sessions() as db:
            row = db.execute(
                text("SELECT store, (SELECT version_num FROM alembic_version) "
                     "FROM installation WHERE id = 1")
            ).first()
            return tuple(row) if row else (None, None)
    finally:
        engine = sessions.kw.get("bind")
        if engine is not None:
            engine.dispose()


def list_tenants(*, root: Path | None = None, pg_url: str | None = None) -> list[dict]:
    pg = resolve_pg_url(pg_url)
    if pg:
        import psycopg
        from psycopg import sql

        raw_pg = pg.replace("postgresql+psycopg://", "postgresql://", 1)
        # Each schema is independently provisioned. An incomplete one must
        # not abort the transaction used for every subsequent lookup.
        with psycopg.connect(raw_pg, autocommit=True) as conn:
            rows = conn.execute(
                "SELECT schema_name FROM information_schema.schemata "
                "WHERE left(schema_name, 7) = 'tenant_' ORDER BY schema_name"
            ).fetchall()
            items = []
            for (schema_name,) in rows:
                slug = schema_name[len("tenant_") :].replace("_", "-")
                try:
                    clean = validate_slug(slug)
                except ValueError:
                    continue
                store_name, revision = None, None
                try:
                    row = conn.execute(
                        sql.SQL(
                            "SELECT store, (SELECT version_num FROM {schema}.alembic_version) "
                            "FROM {schema}.installation WHERE id = 1"
                        ).format(schema=sql.Identifier(schema_name))
                    ).fetchone()
                    if row:
                        store_name, revision = row
                except (psycopg.ProgrammingError, psycopg.errors.CardinalityViolation):
                    pass
                url = tenant_db_url(clean, base_url=pg)
                items.append(
                    {
                        "slug": clean,
                        "schema": schema_name,
                        "store": store_name,
                        "revision": revision,
                        "ready": bool(store_name) and revision == _schema_head(),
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
            try:
                store_name, revision = _read_installation(connect(url))
            except SQLAlchemyError:
                store_name, revision = None, None
            items.append(
                {
                    "slug": clean,
                    "store": store_name,
                    "revision": revision,
                    "ready": bool(store_name) and revision == _schema_head(),
                    "db_url": url,
                    "display_target": safe_db_label(url),
                    "workspace_dir": str(entry / "workspace.db.files"),
                }
            )
    return items


def migrate_tenant(slug: str, *, root: Path | None = None, pg_url: str | None = None):
    """Only upgrade a previously identified installation. Never initialize a typo."""
    clean = validate_slug(slug)
    items = list_tenants(root=root, pg_url=pg_url)
    item = next((t for t in items if t["slug"] == clean), None)
    if not item or not item["store"] or not item["revision"]:
        raise ValueError("Geçerli bir kiracı kurulumu bulunamadı.")
    engine = connect(item["db_url"]).kw["bind"]
    try:
        migrate(engine)
    finally:
        engine.dispose()


def create_tenant_app(
    info: dict, *, source=None, tools=(), plan=None
) -> FastAPI:
    """Create a tenant app explicitly pinned to its own workspace (never global env)."""
    if info.get("ready") is False:
        if info.get("revision") and info.get("store"):
            raise ValueError("Kiracı şeması farklı. tenant-migrate ile güncelleyin.")
        raise ValueError("Kiracı kurulumu eksik veya veritabanı okunamadı.")
    sessions = connect(info["db_url"])
    try:
        return _build_tenant_app(sessions, info, source, tools, plan)
    except Exception:
        sessions.kw["bind"].dispose()
        raise


def _build_tenant_app(sessions, info, source, tools, plan):
    from .main import create_app
    from .source import Orders

    if source is None:
        store_name = info.get("store")
        if not store_name:
            with sessions() as db:
                inst = db.get(Installation, 1)
                store_name = inst.store if inst else None
        if not store_name:
            raise ValueError("Kiracı mağaza bilgisi bulunamadı.")
        tenant_source = Orders(store_name, {})
    else:
        tenant_source = source
    workspace = info.get("workspace_dir") or ""
    return create_app(
        sessions, tenant_source, plan=plan, tools=tools, workspace_dir=workspace
    )


def _normalize_dir(path_str: str) -> str:
    return os.path.normcase(os.path.realpath(path_str))


def _dirs_overlap(a: str, b: str) -> bool:
    if a == b:
        return True
    try:
        return os.path.commonpath([a, b]) in (a, b)
    except ValueError:
        return False


def _app_workspace_dirs(app: FastAPI) -> set[str]:
    dirs: set[str] = set()
    ws = getattr(app.state, "workspace_dir", None)
    if ws:
        dirs.add(_normalize_dir(ws))
    for item in getattr(app.state, "workspace_dirs", ()) or ():
        if item:
            dirs.add(_normalize_dir(item))
    registry = getattr(app.state, "registry", None)
    if registry is not None:
        for tool in registry.tools.values():
            root_dir = getattr(tool, "root_dir", None)
            if root_dir:
                dirs.add(_normalize_dir(root_dir))
            elif tool.name.startswith("files.") and isinstance(tool.scope, str):
                parts = tool.scope.split(":", 1)
                if len(parts) == 2:
                    candidate = parts[1].rsplit(":", 2)[0]
                    if candidate and Path(candidate).is_absolute():
                        dirs.add(_normalize_dir(candidate))
    return dirs


def create_multi_tenant_app(tenant_apps: dict[str, FastAPI]) -> FastAPI:
    seen_dirs: list[tuple[str, str]] = []
    validated: list[tuple[str, FastAPI]] = []
    for slug, app in tenant_apps.items():
        clean = validate_slug(slug)
        if getattr(app.state, "agent_watch", None) is not None:
            raise ValueError("Yerel ajan takibi kiracı uygulamalarında kullanılamaz.")
        directories = sorted(_app_workspace_dirs(app))
        for norm in directories:
            for other_slug, other_norm in seen_dirs:
                if _dirs_overlap(norm, other_norm):
                    raise ValueError(
                        f"İki kiracı aynı veya iç içe çalışma dizinini paylaşamaz ({other_slug}, {clean})."
                    )
        seen_dirs.extend((clean, norm) for norm in directories)
        validated.append((clean, app))

    @asynccontextmanager
    async def parent_lifespan(_parent: FastAPI):
        async with AsyncExitStack() as stack:
            for _slug, sub_app in validated:
                await stack.enter_async_context(app_lifespan(sub_app))
            yield

    parent = FastAPI(
        title="AgentGate Multi-Tenant",
        version="0.6.0-dev",
        lifespan=parent_lifespan,
        docs_url=None,
        redoc_url=None,
    )
    mounted: list[str] = []
    for clean, app in validated:
        parent.mount(f"/t/{clean}", app)
        mounted.append(clean)

    @parent.get("/health")
    def health():
        return {"tenants": sorted(mounted)}

    return parent
