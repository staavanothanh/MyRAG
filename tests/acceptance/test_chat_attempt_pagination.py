"""Unresolved attempt pagination remains complete and session-scoped."""

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from myrag.api.dependencies import get_container
from myrag.api.routers.chat import router
from myrag.db.store import LocalStore
from myrag.exceptions import NotFoundError


@pytest.mark.asyncio
async def test_pages_cover_tied_timestamps_and_isolate_sessions(tmp_path):
    store = LocalStore(tmp_path / "test.sqlite")
    await store.initialize()
    session = await store.create_session()
    other = await store.create_session()
    conn = store._connect()
    try:
        conn.executemany(
            "INSERT INTO chat_attempts(id, session_id, query, status, created_at) "
            "VALUES (?, ?, 'question', 'unresolved', ?)",
            [(f"id-{i:03}", session["id"], "2026-01-01T00:00:00Z") for i in range(205)]
            + [("other-id", other["id"], "2026-01-01T00:00:00Z")],
        )
        conn.commit()
    finally:
        conn.close()
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_container] = lambda: SimpleNamespace(store=store)
    with TestClient(app) as client:
        base = f"/api/chat/sessions/{session['id']}/unresolved-attempts"
        assert client.get(base).status_code == 409
        assert client.get(base + "/page", params={"before_id": "id-001"}).status_code == 422
        assert client.get(base + "/page", params={"limit": 101}).status_code == 422
        found = []
        params = {"limit": 37}
        while True:
            response = client.get(base + "/page", params=params)
            assert response.status_code == 200
            page = response.json()
            found.extend(row["id"] for row in page["items"])
            cursor = page["next_cursor"]
            if cursor is None:
                break
            params = {
                "limit": 37,
                "before_created_at": cursor["created_at"],
                "before_id": cursor["id"],
            }
        assert found == [f"id-{i:03}" for i in reversed(range(205))]
        other_page = client.get(f"/api/chat/sessions/{other['id']}/unresolved-attempts/page").json()
        assert [row["id"] for row in other_page["items"]] == ["other-id"]
        with pytest.raises(NotFoundError):
            client.get("/api/chat/sessions/missing/unresolved-attempts/page")
