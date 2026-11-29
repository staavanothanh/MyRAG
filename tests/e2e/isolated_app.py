"""Bounded browser fixture API. Run with uvicorn; never imports the default application.

Uses actual chat/resolver routes and UnifiedChatRAG with fake model adapters.
Only supporting UI read endpoints are fixture stubs. No settings/env loader is called.
"""

import tempfile
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from myrag.api.dependencies import get_container
from myrag.api.routers.chat import router
from myrag.api.routers.telemetry import router as telemetry_router
from tests.acceptance.test_full_doc_stream_coverage import make_container


@asynccontextmanager
async def lifespan(app):
    with tempfile.TemporaryDirectory(prefix="myrag-browser-") as root:
        container, session, _ = await make_container(
            Path(root), 20, "Fixture answer [manual.pdf | Trang 1]."
        )
        app.state.fixture_container = container
        citations = [
            {
                "title": "manual.pdf",
                "file_id": "fixture-manual",
                "source_type": "chunk",
                "chunk_id": -1,
                "label": "manual.pdf | Trang 5",
                "page_start": 5,
                "page_end": 5,
                "content": "Synthetic page five",
            }
        ]
        scenarios = [
            (
                "Complete [Trang 5].",
                {
                    "status": "verified",
                    "risk": 0.01,
                    "coverage": {
                        "checked": 1,
                        "total": 1,
                        "answer_checked_chars": 20,
                        "answer_total_chars": 20,
                    },
                },
                citations,
            ),
            ("Legacy [Trang 5].", {"status": "verified", "risk": 0.01}, citations),
            (
                "Partial [Trang 5].",
                {
                    "status": "caution",
                    "risk": 0.01,
                    "coverage": {
                        "checked": 16,
                        "total": 20,
                        "answer_checked_chars": 20,
                        "answer_total_chars": 20,
                    },
                },
                citations,
            ),
            ("Invalid [manual.pdf | Trang 50].", {"status": "caution", "risk": 0.8}, citations),
            (
                "Ambiguous [Trang 5].",
                {"status": "caution", "risk": 0.8},
                citations
                + [
                    {
                        **citations[0],
                        "title": "second.pdf",
                        "file_id": "fixture-second",
                        "label": "second.pdf | Trang 5",
                    }
                ],
            ),
        ]
        for text, verification, evidence in scenarios:
            await container.store.add_message(
                session_id=session["id"],
                role="assistant",
                content=text,
                metadata={"verification": verification},
                citations=evidence,
            )
        yield


app = FastAPI(lifespan=lifespan)
app.include_router(router)
app.include_router(telemetry_router)
app.dependency_overrides[get_container] = lambda: app.state.fixture_container
app.state.resolver_unavailable = False


@app.middleware("http")
async def resolver_outage(request, call_next):
    if request.url.path == "/api/chat/resolve-citation" and app.state.resolver_unavailable:
        return JSONResponse({"detail": "Synthetic resolver outage"}, status_code=503)
    return await call_next(request)


@app.post("/api/fixture-resolver-outage")
async def enable_outage():
    app.state.resolver_unavailable = True
    return {"outage": True}


@app.get("/api/fixture-marker")
async def marker():
    return {"isolated": True, "model_adapters": "fake", "default_settings_loaded": False}


@app.get("/api/vault/tree")
async def tree():
    return {"collections": [], "total_files": 0, "total_chunks": 0}


@app.get("/api/settings")
async def settings():
    return {
        "memory_mode": "command_only",
        "docs_update_mode": "command_only",
        "daily_budget_usd": 0,
        "llm_model": "fixture",
        "system_one_model": "fixture",
        "embedding_model": "fixture",
        "s1_thresholds": {},
    }


@app.get("/api/memories")
@app.get("/api/conflicts")
async def empty_list():
    return []


@app.get("/api/conflicts/pending-diff")
async def pending():
    return {"added": [], "modified": [], "deleted": [], "has_changes": False}


@app.get("/api/vault/sync/status")
async def sync_status():
    return {"status": "idle", "job_id": None}
