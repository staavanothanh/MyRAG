"""FastAPI application factory, lifespan migrations, CORS, and optional auth middleware."""

import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from loguru import logger
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import Response

from myrag import __version__
from myrag.api.dependencies import AppContainer, build_default_container
from myrag.api.routers import chat, conflicts, health, memory, settings, system, telemetry, vault
from myrag.api.security import (
    MIN_STRONG_PASSWORD_LEN,
    CloudflareAccessVerifier,
    DefaultCloudflareAccessVerifier,
    SlidingWindowRateLimiter,
    extract_auth_token,
    extract_client_ip,
    is_cloudflare_tunnel_required,
)
from myrag.exceptions import MyRAGError, format_user_error


def _parse_cors_origins(raw: str) -> list[str]:
    if raw.strip():
        return [origin.strip() for origin in raw.split(",") if origin.strip()]
    return [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]


def create_app(
    container: AppContainer | None = None,
    *,
    rate_limiter: SlidingWindowRateLimiter | None = None,
    cf_verifier: CloudflareAccessVerifier | None = None,
) -> FastAPI:
    """Create configured MyRAG FastAPI application (supports injected test containers)."""

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI) -> AsyncIterator[None]:
        active: AppContainer = app_instance.state.container
        await active.store.initialize()
        # A running row may belong to another live process. Without durable
        # ownership, startup cannot distinguish that from an interrupted job.
        try:
            yield
        finally:
            if active.sync_jobs is not None:
                await active.sync_jobs.shutdown()

    app_instance = FastAPI(
        title="MyRAG API",
        version=__version__,
        lifespan=lifespan,
    )
    active_container = container or build_default_container()
    app_instance.state.container = active_container
    cfg = active_container.settings
    app_instance.state.rate_limiter = rate_limiter or SlidingWindowRateLimiter()
    app_instance.state.cf_verifier = cf_verifier or DefaultCloudflareAccessVerifier(
        team_domain=cfg.myrag_cf_access_team_domain,
        audience=cfg.myrag_cf_access_aud,
        allowed_emails=cfg.cf_allowed_emails_list,
    )

    app_instance.add_middleware(
        CORSMiddleware,
        allow_origins=_parse_cors_origins(cfg.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def _with_security_headers(response: Response) -> Response:
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
        )
        return response

    @app_instance.middleware("http")
    async def security_gate_middleware(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        cur_cfg = request.app.state.container.settings
        is_health_or_preflight = request.url.path == "/api/health" or request.method == "OPTIONS"

        if not is_health_or_preflight:
            remote_mode, require_cf = is_cloudflare_tunnel_required(cur_cfg)
            configured_pw = cur_cfg.myrag_app_password.strip()
            trust_cf_ip = False

            # Verify Zero Trust first in tunnel mode before trusting CF-Connecting-IP
            if require_cf:
                if (
                    remote_mode == "cloudflare_tunnel"
                    and len(configured_pw) < MIN_STRONG_PASSWORD_LEN
                ):
                    return _with_security_headers(
                        JSONResponse(
                            status_code=403,
                            content={
                                "detail": (
                                    "Cloudflare Tunnel mode requires a strong MYRAG_APP_PASSWORD "
                                    f"(>= {MIN_STRONG_PASSWORD_LEN} chars)"
                                ),
                                "error_code": "zero_trust_required",
                            },
                        )
                    )
                verifier: CloudflareAccessVerifier = request.app.state.cf_verifier
                cf_jwt = request.headers.get("cf-access-jwt-assertion", "")
                ver_res = await verifier.verify(cf_jwt)
                if not ver_res.ok:
                    return _with_security_headers(
                        JSONResponse(
                            status_code=403,
                            content={
                                "detail": f"Cloudflare Access required: {ver_res.reason}",
                                "error_code": "zero_trust_required",
                            },
                        )
                    )
                trust_cf_ip = True

            # Sliding-window RPM rate limit on authenticated CF IP or socket peer IP
            client_ip = extract_client_ip(request, trust_cf_header=trust_cf_ip)
            limiter: SlidingWindowRateLimiter = request.app.state.rate_limiter
            is_chat_stream = request.url.path == "/api/chat/stream"
            rpm_limit = (
                cur_cfg.myrag_chat_rate_limit_rpm
                if is_chat_stream
                else cur_cfg.myrag_rate_limit_rpm
            )
            allowed, retry_after = limiter.check(
                "chat_stream" if is_chat_stream else "api",
                client_ip,
                rpm_limit,
            )
            if not allowed:
                return _with_security_headers(
                    JSONResponse(
                        status_code=429,
                        headers={"Retry-After": str(retry_after)},
                        content={
                            "detail": "Rate limit exceeded",
                            "error_code": "rate_limit_error",
                        },
                    )
                )

            if configured_pw:
                token = extract_auth_token(request)
                if not token or not secrets.compare_digest(token, configured_pw):
                    return _with_security_headers(
                        JSONResponse(
                            status_code=401,
                            content={
                                "detail": "Unauthorized",
                                "error_code": "authentication_error",
                            },
                        )
                    )

        response = await call_next(request)
        return _with_security_headers(response)

    @app_instance.exception_handler(MyRAGError)
    async def handle_myrag_error(request: Request, exc: MyRAGError) -> JSONResponse:
        if exc.status_code >= 500 or exc.error_code in {
            "external_service_error",
            "rate_limit_error",
            "configuration_error",
        }:
            logger.opt(exception=exc).error(
                "API error [{} / HTTP {}] on {} {}: {}",
                exc.error_code,
                exc.status_code,
                request.method,
                request.url.path,
                exc,
            )
        else:
            logger.warning(
                "API client error [{} / HTTP {}] on {} {}: {}",
                exc.error_code,
                exc.status_code,
                request.method,
                request.url.path,
                exc,
            )
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": format_user_error(exc), "error_code": exc.error_code},
        )

    app_instance.include_router(health.router)
    app_instance.include_router(vault.router)
    app_instance.include_router(chat.router)
    app_instance.include_router(memory.router)
    app_instance.include_router(conflicts.router)
    app_instance.include_router(settings.router)
    app_instance.include_router(system.router)
    app_instance.include_router(telemetry.router)
    return app_instance


app = create_app()
