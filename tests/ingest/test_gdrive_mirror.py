"""Tests for `GoogleDriveMirror` (1-way selective export and mirror into `Vault/gdrive`)."""

from pathlib import Path

import pytest

from myrag.db.store import LocalStore
from myrag.exceptions import ConfigurationError
from myrag.ingest.gdrive_mirror import (
    GDriveChange,
    GDriveRemoteFile,
    GoogleDriveMirror,
    HttpxGoogleDriveClient,
)
from myrag.ingest.vault_sync import LocalFolderConnector, VaultSync
from tests.fakes import FakeEmbeddingAdapter


class FakeGoogleDriveClient:
    def __init__(self) -> None:
        self.token = "tok_1"
        self.folder_files: list[GDriveRemoteFile] = [
            GDriveRemoteFile(
                file_id="gd1",
                name="Company_Notes",
                mime_type="application/vnd.google-apps.document",
                folder_id="fld_alpha",
            ),
            GDriveRemoteFile(
                file_id="gd2",
                name="readme_drive.md",
                mime_type="text/markdown",
                folder_id="fld_alpha",
            ),
        ]
        self.changes: list[GDriveChange] = []

    async def get_start_page_token(self) -> str:
        return self.token

    async def list_folder_files(self, folder_id: str) -> list[GDriveRemoteFile]:
        return [f for f in self.folder_files if f.folder_id == folder_id]

    async def list_changes(self, page_token: str) -> tuple[list[GDriveChange], str]:
        return self.changes, "tok_2"

    async def download_file(self, file_id: str) -> bytes:
        if file_id == "gd2":
            return b"# Drive Note\nMirrored markdown file from Drive.\n"
        return b"# New File\nAdded incrementally via changes.list.\n"

    async def export_file(self, file_id: str, export_mime: str) -> bytes:
        # Build minimal valid DOCX bytes via python-docx
        import io

        import docx

        d = docx.Document()
        d.add_paragraph("Exported Google Doc content for offline MyRAG search.")
        buf = io.BytesIO()
        d.save(buf)
        return buf.getvalue()


@pytest.mark.asyncio
async def test_gdrive_mirror_initial_incremental_and_unconfigured(tmp_path: Path) -> None:
    # Unconfigured Httpx client raises ConfigurationError cleanly
    bad_client = HttpxGoogleDriveClient(credentials_file="")
    with pytest.raises(ConfigurationError):
        await bad_client.get_start_page_token()

    vault = tmp_path / "vault"
    store = LocalStore(tmp_path / "index" / "myrag.sqlite", embedding_dim=1024)
    await store.initialize()
    embedder = FakeEmbeddingAdapter()
    syncer = VaultSync(connector=LocalFolderConnector(vault), store=store, embedder=embedder)

    fake_drive = FakeGoogleDriveClient()
    mirror = GoogleDriveMirror(client=fake_drive, store=store, vault_sync=syncer, vault_dir=vault)

    # 1. Initial mirror exports Google Doc -> .docx + downloads .md into Vault/gdrive/fld_alpha/
    rep1 = await mirror.sync_folders(["fld_alpha"])
    assert rep1.folders_synced == 1
    assert rep1.exported == 1
    assert rep1.downloaded == 1
    assert rep1.vault_sync.added == 2
    assert (vault / "gdrive" / "fld_alpha" / "Company_Notes.docx").exists()
    assert (vault / "gdrive" / "fld_alpha" / "readme_drive.md").exists()

    # 2. Incremental changes.list adds 1 file and deletes gd2 cleanly inside Vault/gdrive/
    fake_drive.changes = [
        GDriveChange(file_id="gd2", removed=True),
        GDriveChange(
            file_id="gd3",
            removed=False,
            file=GDriveRemoteFile(
                file_id="gd3",
                name="added_memo.txt",
                mime_type="text/plain",
                folder_id="fld_alpha",
            ),
        ),
    ]
    rep2 = await mirror.sync_folders(["fld_alpha"])
    assert rep2.deleted == 1
    assert rep2.downloaded == 1
    assert not (vault / "gdrive" / "fld_alpha" / "readme_drive.md").exists()
    assert (vault / "gdrive" / "fld_alpha" / "added_memo.txt").exists()
    assert rep2.vault_sync.deleted == 1
    assert rep2.vault_sync.added == 1
