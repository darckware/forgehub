"""Unit & route tests for ForgeAuth OIDC SSO (PKCE S256 + RS256 JWKS) in ForgeHub.

Runs completely isolated (SQLite in-memory + ephemeral RSA-2048 test key + mocked httpx)
without ever touching production PostgreSQL or live ForgeAuth.
"""
from __future__ import annotations

import base64
import hashlib
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import pytest_asyncio
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from jose import jwt
from sqlalchemy import JSON, create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session, sessionmaker

from app.api.routes.auth import router as auth_router
from app.core import forgeauth_oidc
from app.core.config import settings
from app.core.security import hash_password
from app.db.base import get_db
from app.db.models.governance import AuditEvent
from app.db.models.profile import Profile, ProfileActionPermission, ProfilePermission
from app.db.models.user import User
from app.db.models.user_session import UserSession


def _b64url_uint(n: int) -> str:
    b = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")


def _generate_rsa_pair():
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub = priv.public_key().public_numbers()
    pem = priv.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    kid = "test-kid-1"
    jwk = {
        "kty": "RSA",
        "use": "sig",
        "alg": "RS256",
        "kid": kid,
        "n": _b64url_uint(pub.n),
        "e": _b64url_uint(pub.e),
    }
    return pem, kid, jwk


class _AsyncSessionAdapter:
    """Thin async wrapper over sync in-memory SQLite SQLAlchemy Session (zero external deps)."""

    def __init__(self, sync_session: Session) -> None:
        self._s = sync_session

    def add(self, obj) -> None:
        self._s.add(obj)

    async def execute(self, stmt, *args, **kwargs):
        return self._s.execute(stmt, *args, **kwargs)

    async def flush(self) -> None:
        self._s.flush()

    async def commit(self) -> None:
        self._s.commit()

    async def refresh(self, obj) -> None:
        self._s.refresh(obj)

    async def get(self, entity, ident):
        return self._s.get(entity, ident)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        self._s.close()
        return False


@pytest_asyncio.fixture
async def isolated_app(monkeypatch):
    """Isolated FastAPI app + SQLite in-memory DB (never touches production Postgres)."""
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    test_tables = [Profile.__table__, ProfilePermission.__table__, ProfileActionPermission.__table__, User.__table__, UserSession.__table__, AuditEvent.__table__]
    saved_schemas = {}
    saved_types = {}
    for tbl in test_tables:
        saved_schemas[tbl] = tbl.schema
        tbl.schema = None
        for col in tbl.columns:
            if isinstance(col.type, JSONB):
                saved_types[col] = col.type
                col.type = JSON()

    for tbl in test_tables:
        tbl.create(engine, checkfirst=True)

    SyncSession = sessionmaker(bind=engine, expire_on_commit=False)

    def SessionLocal():
        return _AsyncSessionAdapter(SyncSession())

    async def override_get_db():
        async with SessionLocal() as session:
            yield session

    test_app = FastAPI()
    test_app.include_router(auth_router)
    test_app.dependency_overrides[get_db] = override_get_db

    monkeypatch.setattr(settings, "FORGEAUTH_SSO_ENABLED", True)
    monkeypatch.setattr(settings, "FORGEAUTH_ISSUER", "https://forgeauth.darckware.net")
    monkeypatch.setattr(settings, "FORGEAUTH_CLIENT_ID", "FORGEHUB")
    monkeypatch.setattr(settings, "FORGEAUTH_REDIRECT_URI", "https://forgehub.darckware.net/auth/forgeauth/callback")
    forgeauth_oidc._jwks_cache.clear()

    try:
        yield test_app, SessionLocal
    finally:
        for col, orig in saved_types.items():
            col.type = orig
        for tbl, orig_schema in saved_schemas.items():
            tbl.schema = orig_schema
        engine.dispose()


def _patch_httpx_oidc(monkeypatch, *, priv_pem: bytes, kid: str, jwk: dict, sub: str, aud: str = "FORGEHUB", issuer: str = "https://forgeauth.darckware.net", nonce_override: str | None = None, token_use: str = "id_token"):
    captured: dict = {}

    class MockAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url, **kwargs):
            if url.endswith("/.well-known/jwks.json"):
                return httpx.Response(200, json={"keys": [jwk]})
            return httpx.Response(404)

        async def post(self, url, data=None, **kwargs):
            captured["token_request"] = dict(data or {})
            now = datetime.now(timezone.utc)
            nonce = nonce_override if nonce_override is not None else captured["expected_nonce"]
            id_token = jwt.encode(
                {
                    "iss": issuer,
                    "sub": sub,
                    "aud": aud,
                    "nonce": nonce,
                    "iat": int(now.timestamp()),
                    "exp": int((now + timedelta(minutes=5)).timestamp()),
                    "preferred_username": "marcelodarck",
                    "email": "marcelodarck@gmail.com",
                    "role": "admin",
                    "token_use": token_use,
                },
                priv_pem,
                algorithm="RS256",
                headers={"kid": kid},
            )
            return httpx.Response(200, json={"access_token": "opaque", "token_type": "Bearer", "expires_in": 600, "id_token": id_token})

    monkeypatch.setattr(forgeauth_oidc.httpx, "AsyncClient", MockAsyncClient)
    return captured


@pytest.mark.asyncio
async def test_forgeauth_sso_happy_path_skips_double_2fa_and_issues_session(isolated_app, monkeypatch):
    app, SessionLocal = isolated_app
    identity_id = uuid.uuid4()
    async with SessionLocal() as db:
        db.add(User(
            username="marcelodarck",
            email="marcelodarck@gmail.com",
            hashed_password=hash_password("LocalEmergency#2026!"),
            is_active=True,
            is_admin=True,
            user_type="admin",
            totp_enabled=True,  # Mesmo com TOTP ativo no ForgeHub, SSO não pede 2FA de novo
            forgeauth_identity_id=identity_id,
        ))
        await db.commit()

    priv_pem, kid, jwk = _generate_rsa_pair()
    captured = _patch_httpx_oidc(monkeypatch, priv_pem=priv_pem, kid=kid, jwk=jwk, sub=str(identity_id))

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="https://forgehub.darckware.net",
        headers={"Origin": "https://forgehub.darckware.net"},
    ) as ac:
        cfg = await ac.get("/api/v1/auth/forgeauth/config")
        assert cfg.status_code == 200
        assert cfg.json()["enabled"] is True

        start = await ac.post("/api/v1/auth/forgeauth/start", json={"remember_me": True})
        assert start.status_code == 200
        auth_url = start.json()["authorize_url"]
        qs = parse_qs(urlsplit(auth_url).query)
        assert qs["client_id"] == ["FORGEHUB"]
        assert qs["code_challenge_method"] == ["S256"]
        assert qs["response_type"] == ["code"]
        state = qs["state"][0]
        captured["expected_nonce"] = qs["nonce"][0]

        exchange = await ac.post(
            "/api/v1/auth/forgeauth/exchange",
            json={"code": "a" * 43, "state": state},
        )
        assert exchange.status_code == 200, exchange.text
        body = exchange.json()
        assert body["access_token"]
        assert not body.get("requires_totp")
        assert body["user"]["username"] == "marcelodarck"

        # Verifica PKCE S256 verifier enviado no back-channel corresponde ao challenge enviado no start
        verifier = captured["token_request"]["code_verifier"]
        expected_challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
        assert expected_challenge == qs["code_challenge"][0]


@pytest.mark.asyncio
async def test_forgeauth_sso_rejects_state_mismatch_nonce_mismatch_unlinked_and_agent(isolated_app, monkeypatch):
    app, SessionLocal = isolated_app
    agent_identity_id = uuid.uuid4()
    unlinked_identity_id = uuid.uuid4()
    async with SessionLocal() as db:
        db.add(User(
            username="lia-agente",
            email="lia@darckware.net",
            hashed_password=hash_password("Agent#Secret2026!"),
            is_active=True,
            is_admin=False,
            user_type="agent",
            forgeauth_identity_id=agent_identity_id,
        ))
        await db.commit()

    priv_pem, kid, jwk = _generate_rsa_pair()

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="https://forgehub.darckware.net",
        headers={"Origin": "https://forgehub.darckware.net"},
    ) as ac:
        # 1) State mismatch → 400
        start = await ac.post("/api/v1/auth/forgeauth/start", json={"remember_me": True})
        resp = await ac.post("/api/v1/auth/forgeauth/exchange", json={"code": "a" * 43, "state": "wrong-state-123456"})
        assert resp.status_code == 400

        # 2) Nonce mismatch → 401
        captured = _patch_httpx_oidc(monkeypatch, priv_pem=priv_pem, kid=kid, jwk=jwk, sub=str(unlinked_identity_id), nonce_override="tampered-nonce")
        start2 = await ac.post("/api/v1/auth/forgeauth/start", json={"remember_me": True})
        qs2 = parse_qs(urlsplit(start2.json()["authorize_url"]).query)
        captured["expected_nonce"] = qs2["nonce"][0]
        resp2 = await ac.post("/api/v1/auth/forgeauth/exchange", json={"code": "b" * 43, "state": qs2["state"][0]})
        assert resp2.status_code == 401

        # 3) Unlinked identity → 403 (sem JIT provisioning)
        captured = _patch_httpx_oidc(monkeypatch, priv_pem=priv_pem, kid=kid, jwk=jwk, sub=str(unlinked_identity_id))
        start3 = await ac.post("/api/v1/auth/forgeauth/start", json={"remember_me": True})
        qs3 = parse_qs(urlsplit(start3.json()["authorize_url"]).query)
        captured["expected_nonce"] = qs3["nonce"][0]
        resp3 = await ac.post("/api/v1/auth/forgeauth/exchange", json={"code": "c" * 43, "state": qs3["state"][0]})
        assert resp3.status_code == 403

        # 4) Agent account (lia-agente) blocked from human SSO → 403 + cookie cleared
        captured = _patch_httpx_oidc(monkeypatch, priv_pem=priv_pem, kid=kid, jwk=jwk, sub=str(agent_identity_id))
        start4 = await ac.post("/api/v1/auth/forgeauth/start", json={"remember_me": True})
        qs4 = parse_qs(urlsplit(start4.json()["authorize_url"]).query)
        captured["expected_nonce"] = qs4["nonce"][0]
        resp4 = await ac.post("/api/v1/auth/forgeauth/exchange", json={"code": "d" * 43, "state": qs4["state"][0]})
        assert resp4.status_code == 403
        assert any("forgehub_oidc_tx=" in h and "Max-Age=0" in h for h in resp4.headers.get_list("set-cookie"))
        assert resp4.headers.get("cache-control") == "no-store"

        # 5) Cross-origin Login-CSRF rejected with 403
        csrf_resp = await ac.post(
            "/api/v1/auth/forgeauth/start",
            json={"remember_me": True},
            headers={"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"},
        )
        assert csrf_resp.status_code == 403
