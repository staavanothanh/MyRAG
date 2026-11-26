"""Pre-Phase 4 Security Gate: sliding-window rate limiting, Cloudflare Access JWT, & posture."""

from __future__ import annotations

import base64
import json
import threading
import time
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Protocol

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from fastapi import Request

from myrag.config import MyRAGSettings

MIN_STRONG_PASSWORD_LEN = 16


def _b64url_decode(segment: str) -> bytes:
    pad_len = (-len(segment)) % 4
    return base64.urlsafe_b64decode(segment + ("=" * pad_len))


def _b64url_uint(segment: str) -> int:
    return int.from_bytes(_b64url_decode(segment), "big")


@dataclass(slots=True)
class AccessVerifyResult:
    """Result of verifying a Cloudflare Access Zero-Trust assertion header."""

    ok: bool
    email: str = ""
    reason: str = ""


class CloudflareAccessVerifier(Protocol):
    """Seam allowing tests or custom Zero-Trust deployments to swap JWT verification."""

    async def verify(self, token: str, header_email: str = "") -> AccessVerifyResult:
        """Validate a `Cf-Access-Jwt-Assertion` token and return verification verdict."""
        ...


class DefaultCloudflareAccessVerifier:
    """Verifies Cloudflare Access RS256 JWT assertions via cached JWKS certs + claims."""

    def __init__(
        self,
        *,
        team_domain: str,
        audience: str,
        allowed_emails: list[str] | None = None,
        jwks_loader: Callable[[], Awaitable[list[dict[str, Any]]]] | None = None,
        clock: Callable[[], float] | None = None,
        cache_ttl_seconds: float = 300.0,
    ) -> None:
        self.team_domain = team_domain.strip().removeprefix("https://").removeprefix("http://")
        self.audience = audience.strip()
        self.allowed_emails = {em.strip().lower() for em in (allowed_emails or []) if em.strip()}
        self._jwks_loader = jwks_loader
        self._clock = clock or time.time
        self._cache_ttl_seconds = cache_ttl_seconds
        self._cached_keys: list[dict[str, Any]] = []
        self._cached_at: float = 0.0

    async def _load_jwks(self, *, force_refresh: bool = False) -> list[dict[str, Any]]:
        now = self._clock()
        if (
            not force_refresh
            and self._cached_keys
            and (now - self._cached_at) < self._cache_ttl_seconds
        ):
            return self._cached_keys
        if self._jwks_loader is not None:
            keys = await self._jwks_loader()
            self._cached_keys = list(keys)
            self._cached_at = now
            return self._cached_keys
        if not self.team_domain:
            return []
        url = f"https://{self.team_domain}/cdn-cgi/access/certs"
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            payload = resp.json()
        raw_keys = payload.get("keys")
        keys_list = (
            [k for k in raw_keys if isinstance(k, dict)] if isinstance(raw_keys, list) else []
        )
        self._cached_keys = keys_list
        self._cached_at = now
        return keys_list

    def _verify_rs256_with_jwk(
        self, signing_input: bytes, signature: bytes, jwk: dict[str, Any]
    ) -> bool:
        if jwk.get("kty") != "RSA" or "n" not in jwk or "e" not in jwk:
            return False
        pub = rsa.RSAPublicNumbers(
            e=_b64url_uint(str(jwk["e"])),
            n=_b64url_uint(str(jwk["n"])),
        ).public_key()
        try:
            pub.verify(signature, signing_input, padding.PKCS1v15(), hashes.SHA256())
            return True
        except InvalidSignature:
            return False

    async def verify(self, token: str, header_email: str = "") -> AccessVerifyResult:
        clean_token = token.strip()
        if not clean_token:
            return AccessVerifyResult(ok=False, reason="Missing Cf-Access-Jwt-Assertion header")

        parts = clean_token.split(".")
        if len(parts) != 3:
            return AccessVerifyResult(ok=False, reason="Malformed Cloudflare Access JWT")

        try:
            header = json.loads(_b64url_decode(parts[0]).decode("utf-8"))
            claims = json.loads(_b64url_decode(parts[1]).decode("utf-8"))
            signature = _b64url_decode(parts[2])
        except Exception:
            return AccessVerifyResult(ok=False, reason="Unreadable Cloudflare Access JWT payload")

        if str(header.get("alg", "")) != "RS256":
            return AccessVerifyResult(ok=False, reason="Unsupported JWT signing algorithm")

        # Validate audience tag (`aud` may be list or string)
        if not self.audience:
            return AccessVerifyResult(ok=False, reason="Server MYRAG_CF_ACCESS_AUD is not set")
        aud_claim = claims.get("aud")
        aud_values = (
            {str(a) for a in aud_claim} if isinstance(aud_claim, list) else {str(aud_claim or "")}
        )
        if self.audience not in aud_values:
            return AccessVerifyResult(ok=False, reason="JWT audience mismatch")

        now = self._clock()
        try:
            exp = float(claims["exp"])
        except (KeyError, TypeError, ValueError):
            return AccessVerifyResult(ok=False, reason="Missing or invalid JWT exp claim")
        if now >= exp:
            return AccessVerifyResult(ok=False, reason="Cloudflare Access JWT expired")

        nbf = claims.get("nbf")
        if nbf is not None:
            try:
                nbf_val = float(nbf)
            except (TypeError, ValueError):
                return AccessVerifyResult(ok=False, reason="Invalid JWT nbf claim")
            if now + 30 < nbf_val:
                return AccessVerifyResult(ok=False, reason="Cloudflare Access JWT not yet valid")

        _ = header_email
        email = str(claims.get("email") or "").strip().lower()
        if self.allowed_emails and email not in self.allowed_emails:
            return AccessVerifyResult(ok=False, reason="Authenticated email not in allowlist")

        try:
            keys = await self._load_jwks()
        except Exception as exc:
            return AccessVerifyResult(ok=False, reason=f"Unable to fetch JWKS certs: {exc}")

        if not keys:
            return AccessVerifyResult(ok=False, reason="No Cloudflare Access JWKS keys available")

        kid = str(header.get("kid", ""))
        signing_input = f"{parts[0]}.{parts[1]}".encode("ascii")
        candidate_keys = [k for k in keys if not kid or str(k.get("kid", "")) == kid]
        if kid and not candidate_keys:
            try:
                keys = await self._load_jwks(force_refresh=True)
            except Exception as exc:
                return AccessVerifyResult(ok=False, reason=f"Unable to refresh JWKS certs: {exc}")
            candidate_keys = [k for k in keys if str(k.get("kid", "")) == kid] or keys
        elif not candidate_keys:
            candidate_keys = keys
        if not any(
            self._verify_rs256_with_jwk(signing_input, signature, k) for k in candidate_keys
        ):
            return AccessVerifyResult(ok=False, reason="Invalid Cloudflare Access JWT signature")

        return AccessVerifyResult(ok=True, email=email)


class SlidingWindowRateLimiter:
    """Thread-safe 60-second sliding-window RPM rate limiter per bucket + client IP."""

    def __init__(self, clock: Callable[[], float] | None = None) -> None:
        self._clock = clock or time.monotonic
        self._lock = threading.Lock()
        self._events: dict[tuple[str, str], deque[float]] = {}

    def check(self, bucket: str, client_key: str, limit_rpm: int) -> tuple[bool, int]:
        """Record a request if under `limit_rpm`; return `(allowed, retry_after_seconds)`."""
        if limit_rpm <= 0:
            return True, 0
        now = self._clock()
        cutoff = now - 60.0
        key = (bucket, client_key or "unknown")
        with self._lock:
            dq = self._events.setdefault(key, deque())
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if len(dq) >= limit_rpm:
                retry_after = max(1, int(60.0 - (now - dq[0])) + 1)
                return False, retry_after
            dq.append(now)
            return True, 0


def extract_auth_token(request: Request) -> str:
    """Extract bearer token from `Authorization` or `X-MyRAG-Token` header."""
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.headers.get("x-myrag-token", "").strip()


def extract_client_ip(request: Request, *, trust_cf_header: bool) -> str:
    """Extract client IP, trusting `CF-Connecting-IP` only when Cloudflare Access is enabled."""
    if trust_cf_header:
        cf_ip = request.headers.get("cf-connecting-ip", "").strip()
        if cf_ip:
            return cf_ip
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def is_cloudflare_tunnel_required(settings: MyRAGSettings) -> tuple[str, bool]:
    """Return normalized `(remote_access_mode, cf_access_required)` from settings."""
    mode = settings.myrag_remote_access_mode.strip() or "local_only"
    require_cf = bool(settings.myrag_cf_access_enabled or mode == "cloudflare_tunnel")
    return mode, require_cf


def build_security_posture(settings: MyRAGSettings) -> dict[str, Any]:
    """Produce non-secret security posture audit and operator warnings."""
    pw = settings.myrag_app_password.strip()
    pw_configured = bool(pw)
    pw_strong = len(pw) >= MIN_STRONG_PASSWORD_LEN
    mode, cf_enabled = is_cloudflare_tunnel_required(settings)
    cf_configured = bool(
        cf_enabled
        and settings.myrag_cf_access_aud.strip()
        and settings.myrag_cf_access_team_domain.strip()
    )

    warnings: list[str] = []
    if mode != "local_only" and not pw_strong:
        warnings.append(
            f"Remote access ({mode}) should set MYRAG_APP_PASSWORD "
            f"(>= {MIN_STRONG_PASSWORD_LEN} chars)."
        )
    if mode == "cloudflare_tunnel":
        if not settings.myrag_cf_access_enabled:
            warnings.append(
                "cloudflare_tunnel mode enforces Cloudflare Access Zero Trust automatically."
            )
        if (
            not settings.myrag_cf_access_aud.strip()
            or not settings.myrag_cf_access_team_domain.strip()
        ):
            warnings.append(
                "MYRAG_CF_ACCESS_TEAM_DOMAIN and MYRAG_CF_ACCESS_AUD are required "
                "for fail-closed Cloudflare Tunnel access."
            )
    if mode == "local_only" and not pw_configured:
        warnings.append(
            "Local-only mode active; set MYRAG_APP_PASSWORD before exposing over LAN/Tailscale."
        )

    return {
        "remote_access_mode": mode,
        "app_password_configured": pw_configured,
        "app_password_strong": pw_strong,
        "cf_access_enabled": cf_enabled,
        "cf_access_configured": cf_configured,
        "cf_allowed_emails_count": len(settings.cf_allowed_emails_list),
        "rate_limit_rpm": settings.myrag_rate_limit_rpm,
        "chat_rate_limit_rpm": settings.myrag_chat_rate_limit_rpm,
        "warnings": warnings,
    }
