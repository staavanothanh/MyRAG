"""Full-app and isolated database checks for chat-attempt safety."""

import asyncio
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from myrag.api.main import create_app
from myrag.config import MyRAGSettings
from myrag.db.store import LocalStore
from myrag.rag.chat_engine import ChatStreamEvent


class SavedAnswerRag:
    def __init__(self, store):
        self.store = store

    async def stream_answer(self, *, session_id, user_query, **kwargs):
        message = await self.store.add_message(session_id, "assistant", "fixture answer")
        yield ChatStreamEvent("done", {"message_id": message["id"]})


def test_full_app_auth_session_scoping_and_persistence_error(tmp_path: Path, monkeypatch) -> None:
    store = LocalStore(tmp_path / "index.sqlite")
    asyncio.run(store.initialize())
    first = asyncio.run(store.create_session())
    second = asyncio.run(store.create_session())
    asyncio.run(store.create_chat_attempt(first["id"], "one"))
    asyncio.run(store.create_chat_attempt(second["id"], "two"))
    settings = MyRAGSettings(_env_file=None, MYRAG_APP_PASSWORD="fixture-password")
    container = SimpleNamespace(
        settings=settings, store=store, chat_rag=SavedAnswerRag(store), sync_jobs=None
    )
    app = create_app(container)
    with TestClient(app) as client:
        path = f"/api/chat/sessions/{first['id']}/unresolved-attempts/page"
        assert client.get(path).status_code == 401
        client.headers.update({"Authorization": "Bearer fixture-password"})
        first_rows = client.get(path).json()["items"]
        assert [row["query"] for row in first_rows] == ["one"]
        second_path = f"/api/chat/sessions/{second['id']}/unresolved-attempts/page"
        assert [row["query"] for row in client.get(second_path).json()["items"]] == ["two"]
        assert client.get("/api/chat/sessions/missing/unresolved-attempts/page").status_code == 404

        async def fail(*args, **kwargs):
            raise sqlite3.OperationalError("fixture failure")

        monkeypatch.setattr(store, "complete_chat_attempt", fail)
        response = client.post(
            "/api/chat/stream", json={"session_id": first["id"], "query": "three"}
        )
        assert "event: error" in response.text
        assert "event: done" not in response.text
        assert [row["query"] for row in client.get(path).json()["items"]] == ["three", "one"]
        assert any(
            m["content"] == "fixture answer"
            for m in client.get(f"/api/chat/sessions/{first['id']}/messages").json()
        )


@pytest.mark.asyncio
async def test_completion_with_wrong_session_and_deleted_session(tmp_path: Path) -> None:
    store = LocalStore(tmp_path / "db.sqlite")
    await store.initialize()
    first, second = await store.create_session(), await store.create_session()
    attempt = await store.create_chat_attempt(first["id"], "question")
    other_message = await store.add_message(second["id"], "assistant", "other")
    await store.complete_chat_attempt(attempt, other_message["id"])
    assert len(await store.list_unresolved_chat_attempts(first["id"])) == 1
    own_message = await store.add_message(first["id"], "assistant", "answer")
    await store.delete_session(first["id"])
    await store.complete_chat_attempt(attempt, own_message["id"])
    assert await store.list_unresolved_chat_attempts(first["id"]) == []
    assert await store.get_session(second["id"])


@pytest.mark.asyncio
async def test_concurrent_delete_and_completion_leave_no_orphan(tmp_path: Path) -> None:
    path = tmp_path / "race.sqlite"
    first = LocalStore(path)
    await first.initialize()
    other = LocalStore(path)
    session = await first.create_session()
    attempt = await first.create_chat_attempt(session["id"], "question")
    answer = await first.add_message(session["id"], "assistant", "answer")
    results = await asyncio.gather(
        first.complete_chat_attempt(attempt, answer["id"]),
        other.delete_session(session["id"]),
        return_exceptions=True,
    )
    assert all(not isinstance(result, BaseException) for result in results)
    with sqlite3.connect(path) as conn:
        assert (
            conn.execute("SELECT count(*) FROM chat_attempts WHERE id = ?", (attempt,)).fetchone()[
                0
            ]
            == 0
        )
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


@pytest.mark.asyncio
async def test_legacy_upgrade_preserves_new_operational_writes(tmp_path: Path, monkeypatch) -> None:
    import myrag.db.store as store_module

    migrations = tmp_path / "legacy-migrations"
    migrations.mkdir()
    source = Path(store_module.__file__).parent / "migrations"
    for item in source.glob("*.sql"):
        if item.name < "009":
            (migrations / item.name).write_bytes(item.read_bytes())
    db = tmp_path / "db.sqlite"
    monkeypatch.setattr(store_module, "_MIGRATIONS_DIR", migrations)
    store = LocalStore(db)
    await store.initialize()
    session = await store.create_session()
    old = await store.add_message(session["id"], "user", "before upgrade")
    monkeypatch.setattr(store_module, "_MIGRATIONS_DIR", source)
    await store.initialize()
    attempt = await store.create_chat_attempt(session["id"], "after upgrade")
    newer = await store.add_message(session["id"], "user", "after upgrade")
    await store.initialize()
    assert {m["id"] for m in await store.list_messages(session["id"])} >= {old["id"], newer["id"]}
    assert (await store.list_unresolved_chat_attempts(session["id"]))[0]["id"] == attempt
