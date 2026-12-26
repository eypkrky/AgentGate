"""AgentGate AI Firewall entry point."""

import os
import secrets
from pathlib import Path
from threading import Lock
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import SQLAlchemyError

from . import (
    admin,
    auth,
    budgets,
    firewall,
    gateway,
    insights,
    ml_ops,
    operations,
    planner,
    rule_history,
    version_api,
    webhooks,
)
from .mcp_proxy import load_configured_upstreams
from .proposals import Proposals
from .recovery import lifespan
from .source import Orders
from .store import Installation, connect
from .tools import Registry, order_tool


def create_app(
    sessions=None,
    source=None,
    plan=None,
    *,
    tools=(),
    workspace_dir: str | Path | None = None,
):
    sessions = sessions or connect()
    source = source or Orders.configured()
    origin = os.environ.get("AGENTGATE_ORIGIN", "http://127.0.0.1:8765")
    parsed = urlsplit(origin)
    secure = parsed.scheme == "https"
    if (
        not parsed.netloc
        or parsed.path
        or parsed.query
        or parsed.fragment
        or parsed.username
        or (not secure and origin != "http://127.0.0.1:8765")
    ):
        raise ValueError("Geçerli bir HTTPS adresi gerekli.")
    if secure and sessions.kw["bind"].dialect.name != "postgresql":
        raise ValueError("Sunucu profili PostgreSQL gerektirir.")
    with sessions() as db:
        installation = db.get(Installation, 1)
        if not installation or installation.store != source.store:
            raise ValueError("Kurulum eksik veya kayıtlı mağaza farklı.")
    workspace_tools = tuple(tools)
    folder_name = None
    bound_workspace: str | None = None
    if not workspace_tools:
        raw_workspace = (
            os.getenv("AGENTGATE_WORKSPACE_DIR", "").strip()
            if workspace_dir is None
            else str(workspace_dir).strip()
        )
        if raw_workspace:
            from .desktop import local_tools

            directory = Path(raw_workspace).resolve()
            workspace_tools = local_tools(directory)
            folder_name = directory.name
            bound_workspace = str(directory)
    elif workspace_dir:
        directory = Path(workspace_dir).resolve()
        folder_name = directory.name
        bound_workspace = str(directory)
    upstream_tools = load_configured_upstreams()
    app = FastAPI(
        title="AgentGate",
        version="0.6.0-dev",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
    )
    app.state.sessions, app.state.source = sessions, source
    app.state.registry = Registry(
        [order_tool(lambda: app.state.source), *workspace_tools, *upstream_tools]
    )
    app.state.proposals = Proposals()
    app.state.ml_model = None
    app.state.ml_model_lock = Lock()
    app.state.ml_revision = None
    app.state.ml_retry_after = 0.0
    app.state.planner = plan or planner.plan
    app.state.dummy = auth.hasher.hash(secrets.token_urlsafe(40))
    tool_dirs = sorted(
        {
            str(Path(t.root_dir).resolve())
            for t in app.state.registry.tools.values()
            if getattr(t, "root_dir", None)
        }
        | ({bound_workspace} if bound_workspace else set())
    )
    app.state.secure = secure
    app.state.workspace_dirs = tuple(tool_dirs)
    app.state.workspace_dir = bound_workspace or (
        tool_dirs[0] if len(tool_dirs) == 1 else None
    )
    if folder_name:
        app.state.folder_name = folder_name
    from .oidc import configure

    configure(app, origin)

    @app.middleware("http")
    async def protect(request: Request, call_next):
        host = request.headers.get("host", "")
        if host.lower() != parsed.netloc.lower() or (
            request.headers.get("origin", origin) != origin
        ):
            return JSONResponse({"detail": "Kaynak doğrulanamadı."}, status_code=403)
        if request.method not in ("GET", "HEAD"):
            if request.headers.get("x-agentgate") != "1":
                return JSONResponse(
                    {"detail": "İstemci doğrulaması gerekli."}, status_code=403
                )
            size = request.headers.get("content-length", "")
            root_path = (request.scope.get("root_path") or "").rstrip("/")
            route_path = request.scope.get("path", request.url.path)
            if root_path and route_path.startswith(root_path + "/"):
                route_path = route_path[len(root_path) :]
            max_size = {
                "/v1/requests": 400000,
                "/v1/firewall/import": firewall.IMPORT_BYTES,
                "/v1/firewall/evaluate": firewall.EVALUATE_BYTES,
            }.get(route_path, 8192)
            if (
                not size.isdecimal()
                or len(size) > 7
                or int(size) > max_size
                or request.headers.get("transfer-encoding")
            ):
                return JSONResponse(
                    {"detail": "Geçersiz istek boyutu."}, status_code=413
                )
        result = await call_next(request)
        result.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "X-Frame-Options": "DENY",
                "Referrer-Policy": "no-referrer",
                "Content-Security-Policy": "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
            }
        )
        return result

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        return JSONResponse(
            {"detail": "Alanları ve uzunluklarını kontrol edin."}, status_code=422
        )

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request, exc):
        return JSONResponse(
            {"detail": "Kayıt servisi kullanılamıyor. İşlem durumunu kontrol edin."},
            status_code=503,
        )

    @app.get("/health")
    def health():
        with sessions() as db:
            ready = db.get(Installation, 1) is not None
        return JSONResponse({"database": ready}, status_code=200 if ready else 503)

    webhooks.install_listeners()
    for module in (
        auth,
        gateway,
        budgets,
        admin,
        firewall,
        rule_history,
        ml_ops,
        webhooks,
        operations,
        insights,
        version_api,
    ):
        app.include_router(module.router)
    app.mount("/", StaticFiles(directory=Path(__file__).parent / "web", html=True))
    return app
