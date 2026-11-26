"""Tests for API Security Gate, Cloudflare Access RS256 JWT verification, and Rate Limiter."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from fastapi.testclient import TestClient

from myrag.ai.system_one import SystemOneJudge
from myrag.api.dependencies import AppContainer
from myrag.api.main import create_app
from myrag.api.security import DefaultCloudflareAccessVerifier, SlidingWindowRateLimiter
from myrag.config import MyRAGSettings
from myrag.db.store import LocalStore
from myrag.db.tabular_store import TabularStore
from myrag.ingest.gdrive_mirror import GoogleDriveMirror
from myrag.ingest.vault_sync import LocalFolderConnector, VaultSync
from myrag.rag.chat_engine import UnifiedChatRAG
from myrag.rag.conflict_resolver import ConflictResolver
from myrag.rag.memory_manager import MemoryManager
from tests.fakes import FakeEmbeddingAdapter, FakeLLMAdapter, FakeSystemOneAdapter


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _int_to_b64url(val: int) -> str:
    byte_len = max(1, (val.bit_length() + 7) // 8)
    return _b64url(val.to_bytes(byte_len, "big"))


def _make_rsa_jwk_and_signer() -> tuple[dict[str, Any], Any]:
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub_nums = priv.public_key().public_numbers()
    jwk = {
        "kty": "RSA",
        "kid": "test-kid-1",
        "use": "sig",
        "alg": "RS256",
        "n": _int_to_b64url(pub_nums.n),
        "e": _int_to_b64url(pub_nums.e),
    }
    return jwk, priv


def _sign_jwt(priv_key: Any, claims: dict[str, Any], *, kid: str = "test-kid-1") -> str:
    header = {"alg": "RS256", "typ": "JWT", "kid": kid}
    h_b64 = _b64url(json.dumps(header).encode("utf-8"))
    c_b64 = _b64url(json.dumps(claims).encode("utf-8"))
    signing_input = f"{h_b64}.{c_b64}".encode("ascii")
    sig = priv_key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
    return f"{h_b64}.{c_b64}.{_b64url(sig)}"


def _container_with_settings(tmp_path: Path, **overrides: Any) -> AppContainer:
    vault_dir = tmp_path / "vault"
    index_dir = tmp_path / "index"
    vault_dir.mkdir(parents=True, exist_ok=True)
    cfg = MyRAGSettings(
        LLM_API_KEY="fake-llm",
        DECISION_MODEL_API_KEY="fake-s1",
        EMBEDDING_MODEL_API_KEY="fake-emb",
        MYRAG_VAULT_DIR=vault_dir,
        MYRAG_INDEX_DIR=index_dir,
        **overrides,
    )
    store = LocalStore(cfg.sqlite_path, embedding_dim=1024)
    tstore = TabularStore(cfg.duckdb_path)
    embedder = FakeEmbeddingAdapter()
    llm = FakeLLMAdapter()
    judge = SystemOneJudge(FakeSystemOneAdapter())
    vault_sync = VaultSync(
        connector=LocalFolderConnector(vault_dir),
        store=store,
        embedder=embedder,
        tabular_store=tstore,
        index_dir=index_dir,
    )
    memory_manager = MemoryManager(
        store=store, embedder=embedder, judge=judge, llm=llm, vault_dir=vault_dir
    )
    conflict_resolver = ConflictResolver(
        store=store, vault_sync=vault_sync, embedder=embedder, judge=judge
    )
    gdrive_mirror = GoogleDriveMirror(
        client=object(),  # type: ignore[arg-type]
        store=store,
        vault_sync=vault_sync,
        vault_dir=vault_dir,
    )
    chat_rag = UnifiedChatRAG(
        store=store,
        embedder=embedder,
        judge=judge,
        llm=llm,
        memory_manager=memory_manager,
        conflict_resolver=conflict_resolver,
    )
    return AppContainer(
        settings=cfg,
        store=store,
        tabular_store=tstore,
        embedder=embedder,
        llm=llm,
        judge=judge,
        vault_sync=vault_sync,
        memory_manager=memory_manager,
        conflict_resolver=conflict_resolver,
        gdrive_mirror=gdrive_mirror,
        chat_rag=chat_rag,
    )


def test_security_headers_and_bearer_auth_gate(tmp_path: Path) -> None:
    container = _container_with_settings(
        tmp_path,
        MYRAG_REMOTE_ACCESS_MODE="lan_tailscale",
        MYRAG_APP_PASSWORD="very-strong-passphrase-1234",
    )
    with TestClient(create_app(container)) as client:
        # Health stays reachable for liveness probes and includes hardening headers
        h = client.get("/api/health")
        assert h.status_code == 200
        assert h.headers.get("x-content-type-options") == "nosniff"
        assert h.headers.get("x-frame-options") == "DENY"

        # Protected endpoints reject missing/wrong credentials with 401 + security headers
        unauth = client.get("/api/settings")
        assert unauth.status_code == 401
        assert unauth.headers.get("x-content-type-options") == "nosniff"
        assert unauth.headers.get("x-frame-options") == "DENY"
        assert (
            client.get("/api/settings", headers={"Authorization": "Bearer wrong"}).status_code
            == 401
        )
        # Accept Bearer or X-MyRAG-Token
        ok1 = client.get(
            "/api/settings",
            headers={"Authorization": "Bearer very-strong-passphrase-1234"},
        )
        assert ok1.status_code == 200
        ok2 = client.get(
            "/api/settings",
            headers={"X-MyRAG-Token": "very-strong-passphrase-1234"},
        )
        assert ok2.status_code == 200


def test_cloudflare_tunnel_fail_closed_and_valid_jwt(tmp_path: Path) -> None:
    jwk, priv = _make_rsa_jwk_and_signer()
    now_holder = [1_800_000_000.0]

    async def _load_jwks() -> list[dict[str, Any]]:
        return [jwk]

    # 1. Fail-closed when tunnel mode is enabled WITHOUT strong MYRAG_APP_PASSWORD
    weak_container = _container_with_settings(
        tmp_path / "weak",
        MYRAG_REMOTE_ACCESS_MODE="cloudflare_tunnel",
        MYRAG_APP_PASSWORD="short",
        MYRAG_CF_ACCESS_AUD="aud-tag-xyz",
    )
    with TestClient(create_app(weak_container)) as weak_client:
        res = weak_client.get("/api/settings")
        assert res.status_code == 403
        assert res.json()["error_code"] == "zero_trust_required"

    # 2. Full Cloudflare Tunnel with RS256 JWKS verification + strong app password
    verifier = DefaultCloudflareAccessVerifier(
        team_domain="myrag-team.cloudflareaccess.com",
        audience="aud-tag-xyz",
        allowed_emails=["owner@example.com"],
        jwks_loader=_load_jwks,
        clock=lambda: now_holder[0],
    )
    strong_pw = "strong-tunnel-token-987654321"
    container = _container_with_settings(
        tmp_path / "strong",
        MYRAG_REMOTE_ACCESS_MODE="cloudflare_tunnel",
        MYRAG_CF_ACCESS_ENABLED=True,
        MYRAG_CF_ACCESS_TEAM_DOMAIN="myrag-team.cloudflareaccess.com",
        MYRAG_CF_ACCESS_AUD="aud-tag-xyz",
        MYRAG_CF_ACCESS_ALLOWED_EMAILS="owner@example.com",
        MYRAG_APP_PASSWORD=strong_pw,
    )
    with TestClient(create_app(container, cf_verifier=verifier)) as client:
        auth_hdr = {"Authorization": f"Bearer {strong_pw}"}
        # Missing JWT -> 403
        assert client.get("/api/settings", headers=auth_hdr).status_code == 403

        # Disallowed email -> 403
        bad_email_jwt = _sign_jwt(
            priv, {"aud": ["aud-tag-xyz"], "exp": now_holder[0] + 300, "email": "stranger@bad.io"}
        )
        assert (
            client.get(
                "/api/settings",
                headers={**auth_hdr, "Cf-Access-Jwt-Assertion": bad_email_jwt},
            ).status_code
            == 403
        )

        # Wrong audience -> 403
        bad_aud_jwt = _sign_jwt(
            priv, {"aud": ["wrong-aud"], "exp": now_holder[0] + 300, "email": "owner@example.com"}
        )
        assert (
            client.get(
                "/api/settings",
                headers={**auth_hdr, "Cf-Access-Jwt-Assertion": bad_aud_jwt},
            ).status_code
            == 403
        )

        # Expired JWT -> 403
        expired_jwt = _sign_jwt(
            priv, {"aud": ["aud-tag-xyz"], "exp": now_holder[0] - 5, "email": "owner@example.com"}
        )
        assert (
            client.get(
                "/api/settings",
                headers={**auth_hdr, "Cf-Access-Jwt-Assertion": expired_jwt},
            ).status_code
            == 403
        )

        # Malformed nbf claim -> clean 403 (not 500)
        bad_nbf_jwt = _sign_jwt(
            priv,
            {
                "aud": ["aud-tag-xyz"],
                "exp": now_holder[0] + 600,
                "nbf": "not-a-number",
                "email": "owner@example.com",
            },
        )
        assert (
            client.get(
                "/api/settings",
                headers={**auth_hdr, "Cf-Access-Jwt-Assertion": bad_nbf_jwt},
            ).status_code
            == 403
        )

        # Valid signed RS256 JWT + allowed email + strong app password -> 200
        good_jwt = _sign_jwt(
            priv,
            {"aud": ["aud-tag-xyz"], "exp": now_holder[0] + 600, "email": "owner@example.com"},
        )
        ok = client.get(
            "/api/settings",
            headers={**auth_hdr, "Cf-Access-Jwt-Assertion": good_jwt},
        )
        assert ok.status_code == 200


def test_rate_limiter_enforces_rpm_and_recovers(tmp_path: Path) -> None:
    clock_now = [1000.0]
    limiter = SlidingWindowRateLimiter(clock=lambda: clock_now[0])
    container = _container_with_settings(
        tmp_path,
        MYRAG_RATE_LIMIT_RPM=2,
        MYRAG_CHAT_RATE_LIMIT_RPM=1,
    )
    with TestClient(create_app(container, rate_limiter=limiter)) as client:
        assert client.get("/api/settings").status_code == 200
        assert client.get("/api/settings").status_code == 200
        limited = client.get("/api/settings")
        assert limited.status_code == 429
        assert "retry-after" in limited.headers
        assert limited.json()["error_code"] == "rate_limit_error"

        # Advance past 60-second sliding window -> allowed again
        clock_now[0] += 61.0
        assert client.get("/api/settings").status_code == 200
