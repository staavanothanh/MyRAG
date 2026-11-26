"""FastAPI application factory, lifespan migrations, CORS, and optional auth middleware."""

import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import Response

from myrag import __version__
from myrag.api.dependencies import AppContainer, build_default_container
from myrag.api.routers import chat, conflicts, health, memory, settings, vault
from myrag.exceptions import MyRAGError


def _parse_cors_origins(raw: str) -> list[str]:
    if raw.strip():
        return [origin.strip() for origin in raw.split(",") if origin.strip()]
    return [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]


def create_app(container: AppContainer | None = None) -> FastAPI:
    """Create configured MyRAG FastAPI application (supports injected test containers)."""

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI) -> AsyncIterator[None]:
        active: AppContainer = app_instance.state.container
        active.settings.myrag_vault_dir.mkdir(parents=True, exist_ok=True)
        await active.store.initialize()
        yield

    app_instance = FastAPI(
        title="MyRAG API",
        version=__version__,
        lifespan=lifespan,
    )
    active_container = container or build_default_container()
    app_instance.state.container = active_container

    app_instance.add_middleware(
        CORSMiddleware,
        allow_origins=_parse_cors_origins(active_container.settings.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app_instance.middleware("http")
    async def optional_password_auth(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        configured_pw = request.app.state.container.settings.myrag_app_password.strip()
        if configured_pw and request.url.path != "/api/health" and request.method != "OPTIONS":
            auth = request.headers.get("authorization", "")
            token = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
            if not token or not secrets.compare_digest(token, configured_pw):
                return JSONResponse(
                    status_code=401,
                    content={"detail": "Unauthorized", "error_code": "authentication_error"},
                )
        return await call_next(request)

    @app_instance.exception_handler(MyRAGError)
    async def handle_myrag_error(_request: Request, exc: MyRAGError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": str(exc), "error_code": exc.error_code},
        )

    app_instance.include_router(health.router)
    app_instance.include_router(vault.router)
    app_instance.include_router(chat.router)
    app_instance.include_router(memory.router)
    app_instance.include_router(conflicts.router)
    app_instance.include_router(settings.router)
    return app_instance


app = create_app()
