"""Deep module for 1-way Google Drive Mirror into `Vault/gdrive/` (ADR-04)."""

from __future__ import annotations

import asyncio
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

import httpx

from myrag.db.store import LocalStore
from myrag.exceptions import ConfigurationError, ExternalServiceError
from myrag.ingest.vault_sync import SyncReport, VaultSync

GOOGLE_WORKSPACE_EXPORT_MAP: dict[str, tuple[str, str]] = {
    "application/vnd.google-apps.document": (
        ".docx",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ),
    "application/vnd.google-apps.spreadsheet": (
        ".xlsx",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ),
    "application/vnd.google-apps.presentation": (".pdf", "application/pdf"),
}


def _sanitize_name(raw_name: str, fallback: str = "file") -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", raw_name).strip(" .")
    return cleaned or fallback


@dataclass(slots=True)
class GDriveRemoteFile:
    """Normalized metadata for a Google Drive file."""

    file_id: str
    name: str
    mime_type: str
    folder_id: str
    trashed: bool = False


@dataclass(slots=True)
class GDriveChange:
    """One incremental entry from Google Drive `changes.list`."""

    file_id: str
    removed: bool
    file: GDriveRemoteFile | None = None


@dataclass(slots=True)
class GDriveMirrorReport:
    """Summary returned by `GoogleDriveMirror.sync_folders`."""

    folders_synced: int = 0
    downloaded: int = 0
    exported: int = 0
    deleted: int = 0
    unchanged: int = 0
    errors: list[str] = field(default_factory=list)
    vault_sync: SyncReport = field(default_factory=SyncReport)
    duration_ms: float = 0.0


class GoogleDriveClient(Protocol):
    """Seam decoupling Google Drive HTTP transport from mirror & vault sync logic."""

    async def get_start_page_token(self) -> str:
        """Obtain initial `changes.list` page token."""
        ...

    async def list_folder_files(self, folder_id: str) -> list[GDriveRemoteFile]:
        """List non-trashed files directly inside `folder_id`."""
        ...

    async def list_changes(self, page_token: str) -> tuple[list[GDriveChange], str]:
        """Fetch incremental changes since `page_token` and return `(changes, new_token)`."""
        ...

    async def download_file(self, file_id: str) -> bytes:
        """Download binary file content (`alt=media`)."""
        ...

    async def export_file(self, file_id: str, export_mime: str) -> bytes:
        """Export a native Google Workspace file to a target Office/PDF MIME type."""
        ...


class HttpxGoogleDriveClient:
    """Minimal read-only Google Drive v3 client using OAuth JSON token credentials."""

    _DRIVE_API = "https://www.googleapis.com/drive/v3"

    def __init__(self, *, credentials_file: str, timeout_seconds: float = 60.0) -> None:
        self.credentials_file = credentials_file
        self.timeout_seconds = timeout_seconds

    def _read_creds_sync(self) -> dict[str, Any]:
        if not self.credentials_file.strip():
            raise ConfigurationError("GOOGLE_DRIVE_CREDENTIALS_FILE is not configured")
        path = Path(self.credentials_file)
        if not path.exists():
            raise ConfigurationError("GOOGLE_DRIVE_CREDENTIALS_FILE path does not exist")
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ConfigurationError(
                f"Failed reading Google Drive credentials JSON: {exc}"
            ) from exc
        if not isinstance(data, dict):
            raise ConfigurationError("Invalid Google Drive credentials JSON structure")
        return data

    async def _get_access_token(self) -> str:
        creds = await asyncio.to_thread(self._read_creds_sync)
        if isinstance(creds.get("access_token"), str) and creds["access_token"].strip():
            return str(creds["access_token"]).strip()
        if creds.get("refresh_token") and creds.get("client_id") and creds.get("client_secret"):
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                resp = await client.post(
                    "https://oauth2.googleapis.com/token",
                    data={
                        "client_id": creds["client_id"],
                        "client_secret": creds["client_secret"],
                        "refresh_token": creds["refresh_token"],
                        "grant_type": "refresh_token",
                    },
                )
            if resp.status_code >= 400:
                raise ExternalServiceError(f"Google OAuth refresh HTTP {resp.status_code}")
            tok = resp.json().get("access_token")
            if tok:
                return str(tok)
        raise ConfigurationError(
            "Google Drive credentials require 'access_token' or OAuth 'refresh_token' fields"
        )

    async def get_start_page_token(self) -> str:
        tok = await self._get_access_token()
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            resp = await client.get(
                f"{self._DRIVE_API}/changes/startPageToken",
                headers={"Authorization": f"Bearer {tok}"},
            )
        if resp.status_code >= 400:
            raise ExternalServiceError(f"Drive startPageToken HTTP {resp.status_code}")
        return str(resp.json()["startPageToken"])

    async def list_folder_files(self, folder_id: str) -> list[GDriveRemoteFile]:
        tok = await self._get_access_token()
        out: list[GDriveRemoteFile] = []
        page_token: str | None = None
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            while True:
                params: dict[str, Any] = {
                    "q": f"'{folder_id}' in parents and trashed = false",
                    "fields": "nextPageToken,files(id,name,mimeType,trashed,parents)",
                    "pageSize": 100,
                }
                if page_token:
                    params["pageToken"] = page_token
                resp = await client.get(
                    f"{self._DRIVE_API}/files",
                    headers={"Authorization": f"Bearer {tok}"},
                    params=params,
                )
                if resp.status_code >= 400:
                    raise ExternalServiceError(f"Drive files.list HTTP {resp.status_code}")
                body = resp.json()
                for item in body.get("files", []):
                    out.append(
                        GDriveRemoteFile(
                            file_id=str(item["id"]),
                            name=str(item["name"]),
                            mime_type=str(item["mimeType"]),
                            folder_id=folder_id,
                            trashed=bool(item.get("trashed", False)),
                        )
                    )
                page_token = body.get("nextPageToken")
                if not page_token:
                    break
        return out

    async def list_changes(self, page_token: str) -> tuple[list[GDriveChange], str]:
        tok = await self._get_access_token()
        changes: list[GDriveChange] = []
        next_page: str | None = page_token
        new_start = page_token
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            while next_page:
                resp = await client.get(
                    f"{self._DRIVE_API}/changes",
                    headers={"Authorization": f"Bearer {tok}"},
                    params={
                        "pageToken": next_page,
                        "fields": (
                            "nextPageToken,newStartPageToken,"
                            "changes(fileId,removed,file(id,name,mimeType,trashed,parents))"
                        ),
                    },
                )
                if resp.status_code >= 400:
                    raise ExternalServiceError(f"Drive changes.list HTTP {resp.status_code}")
                body = resp.json()
                for ch in body.get("changes", []):
                    f_raw = ch.get("file")
                    r_file = None
                    if isinstance(f_raw, dict):
                        parents = f_raw.get("parents") or [""]
                        r_file = GDriveRemoteFile(
                            file_id=str(f_raw["id"]),
                            name=str(f_raw["name"]),
                            mime_type=str(f_raw["mimeType"]),
                            folder_id=str(parents[0]),
                            trashed=bool(f_raw.get("trashed", False)),
                        )
                    changes.append(
                        GDriveChange(
                            file_id=str(ch["fileId"]),
                            removed=bool(ch.get("removed", False)),
                            file=r_file,
                        )
                    )
                next_page = body.get("nextPageToken")
                if body.get("newStartPageToken"):
                    new_start = str(body["newStartPageToken"])
        return changes, new_start

    async def download_file(self, file_id: str) -> bytes:
        tok = await self._get_access_token()
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            resp = await client.get(
                f"{self._DRIVE_API}/files/{file_id}",
                headers={"Authorization": f"Bearer {tok}"},
                params={"alt": "media"},
            )
        if resp.status_code >= 400:
            raise ExternalServiceError(f"Drive download HTTP {resp.status_code}")
        return resp.content

    async def export_file(self, file_id: str, export_mime: str) -> bytes:
        tok = await self._get_access_token()
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            resp = await client.get(
                f"{self._DRIVE_API}/files/{file_id}/export",
                headers={"Authorization": f"Bearer {tok}"},
                params={"mimeType": export_mime},
            )
        if resp.status_code >= 400:
            raise ExternalServiceError(f"Drive export HTTP {resp.status_code}")
        return resp.content


class GoogleDriveMirror:
    """Strictly 1-way mirror from configured Google Drive folders into `Vault/gdrive/`."""

    def __init__(
        self,
        *,
        client: GoogleDriveClient,
        store: LocalStore,
        vault_sync: VaultSync,
        vault_dir: Path,
    ) -> None:
        self.client = client
        self.store = store
        self.vault_sync = vault_sync
        self.vault_dir = vault_dir

    @property
    def gdrive_root(self) -> Path:
        return self.vault_dir / "gdrive"

    def _safe_mirror_path(self, folder_id: str, filename: str) -> Path:
        safe_folder = _sanitize_name(folder_id, "folder")
        safe_file = _sanitize_name(filename, "document")
        root_resolved = self.gdrive_root.resolve()
        target = (root_resolved / safe_folder / safe_file).resolve()
        if not target.is_relative_to(root_resolved):
            raise ValueError(f"Unsafe mirror target path: {filename}")
        return target

    @staticmethod
    def _target_filename(rfile: GDriveRemoteFile) -> tuple[str, tuple[str, str] | None]:
        export_spec = GOOGLE_WORKSPACE_EXPORT_MAP.get(rfile.mime_type)
        if export_spec is not None:
            ext = export_spec[0]
            fname = rfile.name if rfile.name.lower().endswith(ext) else f"{rfile.name}{ext}"
            return _sanitize_name(fname, "document"), export_spec
        return _sanitize_name(rfile.name, "document"), None

    async def _fetch_and_write(self, rfile: GDriveRemoteFile, folder_id: str) -> tuple[str, str]:
        fname, export_spec = self._target_filename(rfile)
        if export_spec is not None:
            raw = await self.client.export_file(rfile.file_id, export_spec[1])
            kind = "exported"
        else:
            raw = await self.client.download_file(rfile.file_id)
            kind = "downloaded"

        target = self._safe_mirror_path(folder_id, fname)

        def _write_sync() -> bool:
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists() and target.read_bytes() == raw:
                return False
            target.write_bytes(raw)
            return True

        changed = await asyncio.to_thread(_write_sync)
        return (kind if changed else "unchanged"), fname

    def _manifest_path(self, folder_id: str) -> Path:
        return self.gdrive_root / _sanitize_name(folder_id, "folder") / ".gdrive_map.json"

    def _read_folder_map_sync(self, folder_id: str) -> dict[str, str]:
        p = self._manifest_path(folder_id)
        if not p.exists():
            return {}
        try:
            loaded = json.loads(p.read_text(encoding="utf-8"))
            return dict(loaded) if isinstance(loaded, dict) else {}
        except Exception:
            return {}

    def _write_folder_map_sync(self, folder_id: str, mapping: dict[str, str]) -> None:
        p = self._manifest_path(folder_id)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(mapping, indent=2, ensure_ascii=False), encoding="utf-8")

    async def _remove_old_mirror_file(
        self, folder_id: str, id_to_filename: dict[str, str], file_id: str
    ) -> bool:
        old_fname = id_to_filename.pop(file_id, None)
        if not old_fname:
            return False
        old_target = self._safe_mirror_path(folder_id, old_fname)
        if await asyncio.to_thread(old_target.exists):
            await asyncio.to_thread(old_target.unlink)
            return True
        return False

    async def sync_folders(self, folder_ids: list[str]) -> GDriveMirrorReport:
        t0 = time.perf_counter()
        clean_folders = [fid.strip() for fid in folder_ids if fid.strip()]
        if not clean_folders:
            raise ConfigurationError("GOOGLE_DRIVE_SYNC_FOLDER_IDS is empty")

        report = GDriveMirrorReport()
        await asyncio.to_thread(self.gdrive_root.mkdir, parents=True, exist_ok=True)

        for folder_id in clean_folders:
            state = await self.store.get_gdrive_state(folder_id)
            id_to_filename = await asyncio.to_thread(self._read_folder_map_sync, folder_id)

            if state is None or not state["start_page_token"]:
                token = await self.client.get_start_page_token()
                remote_files = await self.client.list_folder_files(folder_id)
                for rfile in remote_files:
                    if rfile.trashed or rfile.mime_type == "application/vnd.google-apps.folder":
                        continue
                    try:
                        kind, fname = await self._fetch_and_write(rfile, folder_id)
                        if kind == "exported":
                            report.exported += 1
                        elif kind == "downloaded":
                            report.downloaded += 1
                        else:
                            report.unchanged += 1
                        id_to_filename[rfile.file_id] = fname
                    except Exception as exc:
                        report.errors.append(f"{rfile.name}: {exc}")
                new_token = token
            else:
                changes, new_token = await self.client.list_changes(str(state["start_page_token"]))
                for ch in changes:
                    if ch.removed or (ch.file is not None and ch.file.trashed):
                        if await self._remove_old_mirror_file(
                            folder_id, id_to_filename, ch.file_id
                        ):
                            report.deleted += 1
                    elif ch.file is not None and ch.file.folder_id == folder_id:
                        if ch.file.mime_type == "application/vnd.google-apps.folder":
                            continue
                        try:
                            prev_fname = id_to_filename.get(ch.file.file_id)
                            kind, written_fname = await self._fetch_and_write(ch.file, folder_id)
                            if prev_fname and prev_fname != written_fname:
                                old_target = self._safe_mirror_path(folder_id, prev_fname)
                                if await asyncio.to_thread(old_target.exists):
                                    await asyncio.to_thread(old_target.unlink)
                            if kind == "exported":
                                report.exported += 1
                            elif kind == "downloaded":
                                report.downloaded += 1
                            else:
                                report.unchanged += 1
                            id_to_filename[ch.file.file_id] = written_fname
                        except Exception as exc:
                            report.errors.append(f"{ch.file.name}: {exc}")
                    elif ch.file_id in id_to_filename:
                        # Remote file moved out of this mirrored folder
                        if await self._remove_old_mirror_file(
                            folder_id, id_to_filename, ch.file_id
                        ):
                            report.deleted += 1

            await asyncio.to_thread(self._write_folder_map_sync, folder_id, id_to_filename)
            await self.store.upsert_gdrive_state(
                folder_id=folder_id,
                start_page_token=new_token,
                files_synced=len(id_to_filename),
            )
            report.folders_synced += 1

        report.vault_sync = await self.vault_sync.sync()
        report.duration_ms = (time.perf_counter() - t0) * 1000.0
        return report
