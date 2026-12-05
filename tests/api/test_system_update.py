"""Tests for hybrid self-updater (`myrag.updater` and `/api/system/*` routes)."""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from myrag import __version__
from myrag.ai.system_one import SystemOneJudge
from myrag.api.dependencies import AppContainer
from myrag.api.main import create_app
from myrag.config import MyRAGSettings
from myrag.db.store import LocalStore
from myrag.db.tabular_store import TabularStore
from myrag.ingest.gdrive_mirror import GoogleDriveMirror
from myrag.ingest.track_b_pdf import LayoutVisionPDFTrack
from myrag.ingest.vault_sync import LocalFolderConnector, VaultSync
from myrag.rag.chat_engine import UnifiedChatRAG
from myrag.rag.conflict_resolver import ConflictResolver
from myrag.rag.memory_manager import MemoryManager
from myrag.rag.tabular_query import TabularQueryEngine
from myrag.rag.verifier import AnswerVerifier
from myrag.updater import (
    RESTART_FLAG_FILE,
    STAGING_DIR_NAME,
    apply_staged_update_sync,
    is_newer_version,
)
from tests.api.test_api_vertical_slice import _NoopDriveClient
from tests.fakes import FakeEmbeddingAdapter, FakeLLMAdapter, FakeSystemOneAdapter


def _make_zip_bytes(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


def _build_container(tmp_path: Path, *, manifest_url: str = "") -> tuple[AppContainer, Path]:
    app_root = tmp_path / "portable_root"
    vault_dir = app_root / "data" / "vault"
    index_dir = app_root / ".myrag_index"
    (app_root / "myrag").mkdir(parents=True, exist_ok=True)
    (app_root / "frontend").mkdir(parents=True, exist_ok=True)
    (app_root / "runtime").mkdir(parents=True, exist_ok=True)
    (app_root / "start_myrag.ps1").write_text("# launcher\n", encoding="utf-8")
    (app_root / ".env").write_text("LLM_API_KEY=keep-my-secret\n", encoding="utf-8")
    vault_dir.mkdir(parents=True, exist_ok=True)
    (vault_dir / "customer_doc.md").write_text(
        "Customer data must survive update", encoding="utf-8"
    )
    index_dir.mkdir(parents=True, exist_ok=True)

    cfg = MyRAGSettings(
        LLM_API_KEY="fake-llm",
        DECISION_MODEL_API_KEY="fake-s1",
        EMBEDDING_MODEL_API_KEY="fake-emb",
        MYRAG_VAULT_DIR=vault_dir,
        MYRAG_INDEX_DIR=index_dir,
        MYRAG_APP_ROOT=app_root,
        MYRAG_UPDATE_MANIFEST_URL=manifest_url,
    )
    store = LocalStore(cfg.sqlite_path, embedding_dim=1024)
    tabular_store = TabularStore(cfg.duckdb_path)
    embedder = FakeEmbeddingAdapter()
    llm = FakeLLMAdapter(["ok"])
    judge = SystemOneJudge(FakeSystemOneAdapter())
    pdf_track = LayoutVisionPDFTrack(store=store, llm=llm, judge=judge, index_dir=index_dir)
    vault_sync = VaultSync(
        connector=LocalFolderConnector(vault_dir),
        store=store,
        embedder=embedder,
        tabular_store=tabular_store,
        pdf_track=pdf_track,
        index_dir=index_dir,
    )
    return (
        AppContainer(
            settings=cfg,
            store=store,
            tabular_store=tabular_store,
            embedder=embedder,
            llm=llm,
            judge=judge,
            vault_sync=vault_sync,
            memory_manager=MemoryManager(
                store=store, embedder=embedder, judge=judge, llm=llm, vault_dir=vault_dir
            ),
            conflict_resolver=ConflictResolver(
                store=store, vault_sync=vault_sync, embedder=embedder, judge=judge
            ),
            gdrive_mirror=GoogleDriveMirror(
                client=_NoopDriveClient(),
                store=store,
                vault_sync=vault_sync,
                vault_dir=vault_dir,
            ),
            chat_rag=UnifiedChatRAG(
                store=store,
                embedder=embedder,
                judge=judge,
                llm=llm,
                tabular_engine=TabularQueryEngine(
                    store=store, tabular_store=tabular_store, llm=llm
                ),
                verifier=AnswerVerifier(judge=judge, store=store),
            ),
        ),
        app_root,
    )


def test_version_comparison() -> None:
    assert is_newer_version("0.2.0", "0.1.0")
    assert is_newer_version("v1.0.0", "0.9.9")
    assert not is_newer_version("0.1.0", "0.1.0")
    assert not is_newer_version("0.0.9", "0.1.0")


def test_upload_patch_preserves_user_data_and_applies_cleanly(tmp_path: Path) -> None:
    container, app_root = _build_container(tmp_path)
    app = create_app(container)
    restarted: list[bool] = []
    app.state.update_restart_callback = lambda: restarted.append(True)

    patch_bytes = _make_zip_bytes(
        {
            "MyRAG-Patch-0.2.0/myrag/new_feature.py": b"FEATURE = 'v2'\n",
            "MyRAG-Patch-0.2.0/frontend/server.js": b"// updated server\n",
            "MyRAG-Patch-0.2.0/VERSION": b"0.2.0\n",
            # Attempted protected paths must be silently skipped
            "MyRAG-Patch-0.2.0/.env": b"LLM_API_KEY=OVERWRITTEN\n",
            "MyRAG-Patch-0.2.0/data/vault/customer_doc.md": b"WIPED\n",
            "MyRAG-Patch-0.2.0/.myrag_index/myrag.sqlite": b"CORRUPT",
        }
    )

    with TestClient(app) as client:
        ver_res = client.get("/api/system/version")
        assert ver_res.status_code == 200
        assert ver_res.json()["current_version"] == __version__
        assert ver_res.json()["is_portable"] is True
        assert ver_res.json()["manifest_configured"] is False

        up_res = client.post(
            "/api/system/update/upload",
            content=patch_bytes,
            headers={"Content-Type": "application/zip"},
        )
        assert up_res.status_code == 200
        body = up_res.json()
        assert body["version"] == "0.2.0"
        assert body["files_count"] == 3
        assert body["source"] == "upload"

        rst_res = client.post("/api/system/update/restart")
        assert rst_res.status_code == 200
        assert rst_res.json()["restarting"] is True
        assert restarted == [True]
        assert (app_root / STAGING_DIR_NAME / RESTART_FLAG_FILE).is_file()

    applied = apply_staged_update_sync(app_root)
    assert applied == 3
    assert (app_root / "myrag" / "new_feature.py").read_text(encoding="utf-8") == "FEATURE = 'v2'\n"
    srv_text = (app_root / "frontend" / "server.js").read_text(encoding="utf-8")
    assert srv_text == "// updated server\n"
    # Protected user files must remain untouched
    assert (app_root / ".env").read_text(encoding="utf-8") == "LLM_API_KEY=keep-my-secret\n"
    assert (app_root / "data" / "vault" / "customer_doc.md").read_text(
        encoding="utf-8"
    ) == "Customer data must survive update"
    assert (app_root / ".myrag_index" / "myrag.sqlite").is_file()


def test_upload_patch_rejects_zip_slip_and_disallowed_paths(tmp_path: Path) -> None:
    container, _ = _build_container(tmp_path)
    app = create_app(container)

    bad_zip = _make_zip_bytes({"../escape.txt": b"boom"})
    disallowed_zip = _make_zip_bytes({"random_dir/payload.exe": b"nope"})

    with TestClient(app) as client:
        r1 = client.post("/api/system/update/upload", content=bad_zip)
        assert r1.status_code == 400
        r2 = client.post("/api/system/update/upload", content=disallowed_zip)
        assert r2.status_code == 400


def test_manifest_check_and_stage_download(tmp_path: Path, monkeypatch) -> None:
    patch_bytes = _make_zip_bytes({"myrag/patch_ok.py": b"OK = True\n"})
    patch_sha = hashlib.sha256(patch_bytes).hexdigest()
    manifest_url = "https://updates.example.com/version.json"
    download_url = "https://updates.example.com/MyRAG-Patch-9.9.9.zip"

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == manifest_url:
            return httpx.Response(
                200,
                json={
                    "version": "9.9.9",
                    "download_url": download_url,
                    "sha256": patch_sha,
                    "notes": "Cập nhật tìm kiếm bảng tính",
                },
            )
        if str(request.url) == download_url:
            return httpx.Response(200, content=patch_bytes)
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    import myrag.updater as updater_mod

    orig_fetch = updater_mod.fetch_remote_manifest
    orig_download = updater_mod.download_and_stage_update

    async def patched_fetch(url: str, *, timeout_sec: float = 8.0, **_kwargs):
        return await orig_fetch(url, timeout_sec=timeout_sec, transport=transport)

    async def patched_download(manifest, *, app_root: Path, **_kwargs):
        return await orig_download(manifest, app_root=app_root, transport=transport)

    monkeypatch.setattr("myrag.api.routers.system.fetch_remote_manifest", patched_fetch)
    monkeypatch.setattr("myrag.api.routers.system.download_and_stage_update", patched_download)

    container, app_root = _build_container(tmp_path, manifest_url=manifest_url)
    app = create_app(container)

    with TestClient(app) as client:
        chk = client.post("/api/system/update/check")
        assert chk.status_code == 200
        chk_data = chk.json()
        assert chk_data["update_available"] is True
        assert chk_data["latest_version"] == "9.9.9"
        assert chk_data["notes"] == "Cập nhật tìm kiếm bảng tính"

        stg = client.post("/api/system/update/stage", json={"expected_version": "9.9.9"})
        assert stg.status_code == 200
        stg_data = stg.json()
        assert stg_data["version"] == "9.9.9"
        assert stg_data["sha256"] == patch_sha
        ready_json = json.loads(
            (app_root / STAGING_DIR_NAME / "ready.json").read_text(encoding="utf-8")
        )
        assert ready_json["version"] == "9.9.9"
