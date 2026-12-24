"""Exercise the real RP against an isolated, in-process OpenID provider."""

import secrets
from urllib.parse import parse_qs, urlsplit

import httpx2
from fastapi.testclient import TestClient
from joserfc import jwt
from joserfc.jwk import RSAKey
from test_workspace import BASE
from test_workspace import env as env

from app.product.main import create_app
from app.product.oidc import external_id
from app.product.store import User, now


def test_local_signed_identity_flow(env, monkeypatch):
    issuer = "https://login.example.invalid"
    key = RSAKey.generate_key(2048, parameters={"kid": "integration"})
    for name, value in {
        "ISSUER": issuer,
        "CLIENT_ID": "local",
        "CLIENT_SECRET": secrets.token_urlsafe(32),
        "SESSION_SECRET": secrets.token_urlsafe(40),
    }.items():
        monkeypatch.setenv("AGENTGATE_" + name, value)
    with env.sessions() as db:
        db.get(User, env.uid).external_id = external_id(issuer, "alice")
        db.commit()
    calls = []

    async def request(self, req, **kwargs):
        assert req.url.host == "login.example.invalid"
        calls.append(req.url.path)
        if req.url.path == "/.well-known/openid-configuration":
            payload = {
                "issuer": issuer,
                "authorization_endpoint": issuer + "/login",
                "token_endpoint": issuer + "/token",
                "jwks_uri": issuer + "/keys",
                "id_token_signing_alg_values_supported": ["RS256"],
            }
        elif req.url.path == "/keys":
            payload = {"keys": [key.as_dict(private=False)]}
        elif req.url.path == "/token":
            form = parse_qs(req.content.decode())
            assert form["code"] == ["test-code"] and form["code_verifier"]
            claims = {
                "iss": issuer,
                "sub": "alice",
                "aud": "local",
                "nonce": params["nonce"][0],
                "iat": now(),
                "exp": now() + 120,
                "amr": ["mfa"],
            }
            payload = {
                "access_token": "provider-test",
                "token_type": "Bearer",
                "id_token": jwt.encode(
                    {"alg": "RS256", "kid": "integration"}, claims, key
                ),
            }
        else:
            raise AssertionError(req.url.path)
        return httpx2.Response(200, json=payload, request=req)

    monkeypatch.setattr(httpx2.AsyncClient, "send", request)
    app = create_app(env.sessions, env.source)
    with TestClient(app, base_url=BASE, headers={"X-AgentGate": "1"}) as c:
        start = c.get("/v1/oidc/start", follow_redirects=False)
        assert start.status_code in (302, 307), (start.text, calls)
        params = parse_qs(urlsplit(start.headers["location"]).query)
        assert params["code_challenge_method"] == ["S256"] and params["nonce"]
        callback = "/v1/oidc/callback"
        data = {"state": params["state"][0], "code": "test-code"}
        response = c.get(callback, params=data, follow_redirects=False)
        assert response.status_code == 303, (response.text, calls)
        assert c.get("/v1/state").json()["user"]["id"] == env.uid
        assert c.post("/v1/logout").status_code == 200
        assert c.get(callback, params=data, follow_redirects=False).status_code == 401
        assert c.get("/v1/state").status_code == 401
