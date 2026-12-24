"""Only locally linked accounts can use a configured identity provider."""

import os
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request
from fastapi.responses import RedirectResponse

from app.core.security import hash_api_key

from .auth import issue_session, session
from .store import User, lock


def external_id(issuer, subject):
    if not issuer or not subject or not isinstance(subject, str) or len(subject) > 255:
        raise ValueError("Kimlik bilgisi eksik.")
    return hash_api_key(issuer + "\0" + subject)


def validate_issuer(issuer):
    parsed = urlsplit(issuer)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Kurumsal kimlik sağlayıcısı için HTTPS adresi gerekli.")


def linked_user(db, claims, issuer):
    # Called only with Authlib-validated ID token claims. Never trust an email or client-supplied role.
    methods = claims.get("amr", [])
    if (
        claims.get("iss") != issuer
        or not isinstance(methods, list)
        or "mfa" not in methods
        or not claims.get("sub")
        or not isinstance(claims["sub"], str)
    ):
        raise HTTPException(403, "Kurumsal kimlik ve çok faktörlü doğrulama gerekli.")
    user = (
        db.query(User)
        .filter_by(external_id=external_id(issuer, claims["sub"]), active=True)
        .first()
    )
    if not user:
        raise HTTPException(403, "Bu kurumsal kimlik için etkin bir hesap yok.")
    return user


def configure(app, origin):
    issuer = os.getenv("AGENTGATE_ISSUER")
    app.state.oidc = bool(issuer)

    @app.get("/v1/access")
    def access():
        return {
            "oidc": app.state.oidc,
            **({"sandbox": True} if app.state.sandbox else {}),
            **({"shop": True} if app.state.source.store == "kiyi" else {}),
        }

    if not issuer:
        if app.state.secure:
            raise ValueError(
                "HTTPS kurulumu için kurumsal kimlik sağlayıcısı ve MFA gerekli."
            )
        return
    validate_issuer(issuer)
    from authlib.integrations.starlette_client import OAuth
    from starlette.middleware.sessions import SessionMiddleware

    key = os.environ["AGENTGATE_SESSION_SECRET"]
    if len(key) < 32:
        raise ValueError("OIDC oturum anahtarı çok kısa.")
    app.add_middleware(
        SessionMiddleware,
        secret_key=key,
        session_cookie="ag_oidc",
        max_age=300,
        same_site="lax",
        https_only=app.state.secure,
    )
    oauth = OAuth()
    provider = oauth.register(
        "corporate",
        client_id=os.environ["AGENTGATE_CLIENT_ID"],
        client_secret=os.environ["AGENTGATE_CLIENT_SECRET"],
        server_metadata_url=issuer.rstrip("/") + "/.well-known/openid-configuration",
        client_kwargs={"scope": "openid", "code_challenge_method": "S256"},
    )

    @app.get("/v1/oidc/start")
    async def start(request: Request):
        try:
            return await provider.authorize_redirect(
                request, origin + "/v1/oidc/callback"
            )
        except Exception:
            raise HTTPException(503, "Kimlik sağlayıcısına ulaşılamadı.") from None

    @app.get("/v1/oidc/callback")
    async def callback(request: Request, db=Depends(session)):
        try:
            token = await provider.authorize_access_token(request)
            claims = token["userinfo"]
        except Exception:
            raise HTTPException(401, "Kurumsal oturum doğrulanamadı.") from None
        lock(db)
        user = linked_user(db, claims, issuer)
        response = RedirectResponse("/", status_code=303)
        issue_session(db, user, request, response, method="oidc")
        return response
