"""Separate entry point. Never mount the demo or legacy endpoints here."""

import os
import secrets
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import SQLAlchemyError

from . import (
    admin,
    auth,
    gateway,
    insights,
    operations,
    payments,
    planner,
    shop,
    version_api,
)
from .proposals import Proposals
from .recovery import lifespan
from .source import Orders
from .store import Installation, connect
from .tools import Registry, order_tool


def create_app(sessions=None, source=None, plan=None, *, sandbox=None, tools=()):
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
    if source.store == shop.SHOP:
        if not isinstance(source, Orders) or source.url or source.file:
            raise ValueError("Kıyı kurulumu harici veri kaynağı kabul etmez.")
        source = shop.bind(sessions)
    app = FastAPI(
        title="AgentGate",
        version="0.5.0-dev",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
    )
    app.state.sessions, app.state.source = sessions, source
    app.state.registry = Registry([order_tool(lambda: app.state.source), *tools])
    app.state.proposals = Proposals()
    app.state.sandbox = sandbox
    if sandbox and not isinstance(source, shop.PickupSource):
        raise ValueError("Ödeme testi yalnızca Kıyı mağazası içindir.")
    app.state.planner = plan or planner.plan
    app.state.dummy = auth.hasher.hash(secrets.token_urlsafe(40))
    app.state.secure = secure
    from .oidc import configure

    configure(app, origin)

    @app.middleware("http")
    async def protect(request: Request, call_next):
        host = request.headers.get("host", "")
        callback = (
            app.state.sandbox is not None
            and request.method == "POST"
            and request.url.path == payments.CALLBACK
        )
        if host.lower() != parsed.netloc.lower() or (
            not callback and request.headers.get("origin", origin) != origin
        ):
            return JSONResponse({"detail": "Kaynak doğrulanamadı."}, status_code=403)
        if request.method not in ("GET", "HEAD"):
            if not callback and request.headers.get("x-agentgate") != "1":
                return JSONResponse(
                    {"detail": "İstemci doğrulaması gerekli."}, status_code=403
                )
            size = request.headers.get("content-length", "")
            if (
                not size.isdecimal()
                or len(size) > 6
                or int(size) > (400000 if request.url.path == "/v1/requests" else 8192)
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

    for module in (auth, gateway, admin, operations, insights, version_api):
        app.include_router(module.router)
    if isinstance(source, shop.PickupSource):
        app.include_router(shop.router)
        if sandbox:
            app.include_router(payments.router)
        app.mount(
            "/shop",
            StaticFiles(directory=Path(__file__).parent / "storefront", html=True),
        )
    app.mount("/", StaticFiles(directory=Path(__file__).parent / "web", html=True))
    return app
