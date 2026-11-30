"""Conservative recovery evidence through the real chat router and temporary SQLite."""

import asyncio
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from myrag.api.dependencies import get_container
from myrag.api.routers.chat import router
from myrag.db.store import LocalStore
from myrag.rag.chat_engine import ChatStreamEvent
from tests.acceptance.test_full_doc_stream_coverage import make_container


def make_app(store, rag):
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_container] = lambda: SimpleNamespace(store=store, chat_rag=rag)
    return app


class FakeProviderRAG:
    def __init__(self, store, marker, crash=False):
        self.store = store
        self.marker = marker
        self.crash = crash

    async def stream_answer(self, *, session_id, user_query, **kwargs):
        await self.store.add_message(session_id, "user", user_query)
        self.marker.write_text("provider called", encoding="utf-8")
        if self.crash == "before":
            os._exit(17)
        saved = await self.store.add_message(session_id, "assistant", "fake answer")
        if self.crash == "after":
            os._exit(18)
        yield ChatStreamEvent("done", {"message_id": saved["id"]})


def crash_worker(db, session_id, marker, phase):
    store = LocalStore(Path(db))
    asyncio.run(store.initialize())
    with TestClient(make_app(store, FakeProviderRAG(store, Path(marker), crash=phase))) as client:
        client.post("/api/chat/stream", json={"session_id": session_id, "query": "Question"})


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "phase,exit_code,roles", [("before", 17, ["user"]), ("after", 18, ["user", "assistant"])]
)
async def test_crash_then_restart_does_not_retry_provider(tmp_path, phase, exit_code, roles):
    db, marker = tmp_path / "index.sqlite", tmp_path / "called.txt"
    store = LocalStore(db)
    await store.initialize()
    session = await store.create_session()
    child = subprocess.run(
        [
            sys.executable,
            "-m",
            "tests.acceptance.test_chat_attempt_recovery",
            str(db),
            session["id"],
            str(marker),
            phase,
        ],
        cwd=Path(__file__).resolve().parents[2],
        env={key: value for key, value in os.environ.items() if key != "PYTHONPATH"},
        timeout=30,
        check=False,
        capture_output=True,
    )
    assert child.returncode == exit_code, child.stderr.decode(errors="replace")
    assert marker.read_text(encoding="utf-8") == "provider called"
    marker.unlink()
    restarted = LocalStore(db)
    await restarted.initialize()
    with TestClient(make_app(restarted, FakeProviderRAG(restarted, marker))) as client:
        response = client.get(f"/api/chat/sessions/{session['id']}/unresolved-attempts")
        assert response.status_code == 200
        rows = response.json()
        assert len(rows) == 1
        assert rows[0]["query"] == "Question"
        assert rows[0]["status"] == "unresolved"
        assert not marker.exists()
        messages = client.get(f"/api/chat/sessions/{session['id']}/messages").json()
        assert [message["role"] for message in messages] == roles
        result = client.post(
            "/api/chat/stream", json={"session_id": session["id"], "query": "Question"}
        )
        assert result.status_code == 200
        assert "event: attempt" in result.text and "event: done" in result.text
        assert marker.exists()
        assert (
            len(client.get(f"/api/chat/sessions/{session['id']}/unresolved-attempts").json()) == 1
        )


@pytest.mark.asyncio
async def test_real_chat_engine_completes_attempt(tmp_path):
    container, session, llm = await make_container(tmp_path, 1, "Fake answer")
    with TestClient(make_app(container.store, container.chat_rag)) as client:
        response = client.post(
            "/api/chat/stream", json={"session_id": session["id"], "query": "Question"}
        )
        assert response.status_code == 200
        assert "event: done" in response.text
        assert llm.synthesis_messages
        attempts = client.get(f"/api/chat/sessions/{session['id']}/unresolved-attempts")
        assert attempts.json() == []


if __name__ == "__main__":
    crash_worker(*sys.argv[1:])
