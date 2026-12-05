"""Safe portable self-update helpers (manifest check, zip staging, and path protection)."""

from __future__ import annotations

import hashlib
import io
import json
import re
import shutil
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

import httpx

from myrag import __version__
from myrag.exceptions import ExternalServiceError, InvalidInputError

STAGING_DIR_NAME = ".update_staging"
STAGING_PAYLOAD_DIR = "payload"
STAGING_READY_FILE = "ready.json"
RESTART_FLAG_FILE = "restart_requested"
MAX_PATCH_BYTES = 300 * 1024 * 1024  # 300 MB

# Paths containing user data/credentials that an update must NEVER overwrite or remove.
PROTECTED_TOP_ITEMS = frozenset(
    {
        "data",
        ".myrag_index",
        ".update_staging",
        ".git",
        ".venv",
        ".env",
        ".env.local",
    }
)

ALLOWED_TOP_ITEMS = frozenset(
    {
        "myrag",
        "frontend",
        "runtime",
        "Start-MyRAG.bat",
        "start_myrag.ps1",
        "HUONG_DAN_SU_DUNG.txt",
        ".env.example",
        "LICENSE",
        "THIRD_PARTY_NOTICES.md",
        "VERSION",
    }
)

_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_VERSION_PART_RE = re.compile(r"\d+")


@dataclass(slots=True)
class UpdateManifest:
    """Parsed remote update manifest JSON."""

    version: str
    download_url: str
    sha256: str = ""
    notes: str = ""
    published_at: str = ""


@dataclass(slots=True)
class PendingUpdateInfo:
    """Metadata stored in `.update_staging/ready.json` for a staged patch."""

    version: str
    notes: str
    sha256: str
    staged_at: str
    source: str
    files_count: int


def resolve_app_root(override: Path | None = None) -> Path:
    """Return the installation root directory containing `myrag/` and `frontend/`."""
    if override is not None:
        return override.resolve()
    return Path(__file__).resolve().parent.parent


def is_portable_install(app_root: Path) -> bool:
    """Return True when running from a self-contained portable package."""
    return (app_root / "start_myrag.ps1").is_file() and (app_root / "runtime").is_dir()


def parse_version_tuple(raw: str) -> tuple[int, ...]:
    """Parse a version string such as `v0.2.1` into comparable integer parts."""
    clean = raw.strip().lstrip("vV")
    core = clean.split("-", 1)[0].split("+", 1)[0]
    nums = [int(m.group(0)) for m in _VERSION_PART_RE.finditer(core)]
    return tuple(nums) if nums else (0,)


def is_newer_version(candidate: str, current: str = __version__) -> bool:
    """Return True if `candidate` is strictly newer than `current`."""
    cand_parts = list(parse_version_tuple(candidate))
    curr_parts = list(parse_version_tuple(current))
    width = max(len(cand_parts), len(curr_parts))
    cand_parts.extend([0] * (width - len(cand_parts)))
    curr_parts.extend([0] * (width - len(curr_parts)))
    return tuple(cand_parts) > tuple(curr_parts)


def _validate_http_url(url: str, *, label: str) -> str:
    clean = url.strip()
    if not clean or not (clean.startswith("https://") or clean.startswith("http://")):
        raise InvalidInputError(f"{label} must be an http:// or https:// URL")
    return clean


def read_pending_update(app_root: Path) -> PendingUpdateInfo | None:
    """Return staged update metadata if `.update_staging/ready.json` exists and is valid."""
    ready_path = app_root / STAGING_DIR_NAME / STAGING_READY_FILE
    if not ready_path.is_file():
        return None
    try:
        data = json.loads(ready_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return None
        return PendingUpdateInfo(
            version=str(data.get("version") or "unknown"),
            notes=str(data.get("notes") or ""),
            sha256=str(data.get("sha256") or ""),
            staged_at=str(data.get("staged_at") or ""),
            source=str(data.get("source") or "patch"),
            files_count=int(data.get("files_count") or 0),
        )
    except (OSError, ValueError, TypeError):
        return None


def mark_restart_requested(app_root: Path) -> Path:
    """Write the launcher restart-flag file inside `.update_staging/`."""
    staging_dir = app_root / STAGING_DIR_NAME
    staging_dir.mkdir(parents=True, exist_ok=True)
    flag_path = staging_dir / RESTART_FLAG_FILE
    flag_path.write_text(datetime.now(UTC).isoformat(), encoding="utf-8")
    return flag_path


async def fetch_remote_manifest(
    manifest_url: str,
    *,
    timeout_sec: float = 8.0,
    transport: httpx.AsyncBaseTransport | None = None,
) -> UpdateManifest:
    """Fetch and parse remote `version.json` update manifest."""
    clean_url = _validate_http_url(manifest_url, label="MYRAG_UPDATE_MANIFEST_URL")
    try:
        async with httpx.AsyncClient(
            timeout=timeout_sec,
            follow_redirects=True,
            transport=transport,
        ) as client:
            resp = await client.get(clean_url)
            resp.raise_for_status()
            raw = resp.json()
    except httpx.HTTPError as exc:
        raise ExternalServiceError(f"Không thể kiểm tra bản cập nhật: {exc}") from exc
    except ValueError as exc:
        raise ExternalServiceError(f"Manifest cập nhật không đúng định dạng JSON: {exc}") from exc

    if not isinstance(raw, dict):
        raise ExternalServiceError("Manifest cập nhật phải là một JSON object")
    version = str(raw.get("version") or "").strip()
    download_url = str(raw.get("download_url") or "").strip()
    if not version or not download_url:
        raise ExternalServiceError("Manifest cập nhật thiếu trường 'version' hoặc 'download_url'")
    _validate_http_url(download_url, label="download_url")

    sha256 = str(raw.get("sha256") or "").strip().lower()
    if sha256 and not _SHA256_RE.match(sha256):
        raise ExternalServiceError("Trường 'sha256' trong manifest không hợp lệ")

    return UpdateManifest(
        version=version,
        download_url=download_url,
        sha256=sha256,
        notes=str(raw.get("notes") or "").strip(),
        published_at=str(raw.get("published_at") or "").strip(),
    )


def _detect_wrapper_prefix(names: list[str]) -> str:
    """Strip a single outer wrapper folder (e.g. `MyRAG-Patch-0.2.0/`) if present."""
    top_segments: set[str] = set()
    for raw in names:
        norm = raw.replace("\\", "/").lstrip("./")
        if not norm:
            continue
        top = norm.split("/", 1)[0]
        top_segments.add(top)
    if len(top_segments) == 1:
        only_top = next(iter(top_segments))
        if only_top not in ALLOWED_TOP_ITEMS and only_top not in PROTECTED_TOP_ITEMS:
            return f"{only_top}/"
    return ""


def _sanitize_archive_relpath(raw_name: str, wrapper_prefix: str) -> PurePosixPath | None:
    """Validate an archive entry path; return None for safely skipped protected paths."""
    norm = raw_name.replace("\\", "/")
    if norm.endswith("/"):
        return None
    if norm.startswith("/") or (len(norm) >= 2 and norm[1] == ":"):
        raise InvalidInputError(f"Đường dẫn không an toàn trong gói cập nhật: {raw_name}")
    while norm.startswith("./"):
        norm = norm[2:]
    if wrapper_prefix and norm.startswith(wrapper_prefix):
        norm = norm[len(wrapper_prefix) :]
    if not norm:
        return None

    rel = PurePosixPath(norm)
    if any(part in ("..", "") for part in rel.parts):
        raise InvalidInputError(f"Đường dẫn không hợp lệ trong gói cập nhật: {raw_name}")

    top = rel.parts[0]
    if top in PROTECTED_TOP_ITEMS:
        return None
    if top not in ALLOWED_TOP_ITEMS:
        raise InvalidInputError(f"Mục không được phép ghi đè trong gói cập nhật: {top}")
    return rel


def stage_update_zip_bytes(
    zip_bytes: bytes,
    *,
    app_root: Path,
    expected_sha256: str = "",
    target_version: str = "",
    notes: str = "",
    source: str = "manifest",
) -> PendingUpdateInfo:
    """Validate and extract a patch `.zip` into `.update_staging/payload/`."""
    if not zip_bytes:
        raise InvalidInputError("Gói cập nhật rỗng")
    if len(zip_bytes) > MAX_PATCH_BYTES:
        raise InvalidInputError("Gói cập nhật vượt quá dung lượng cho phép (300 MB)")

    actual_sha256 = hashlib.sha256(zip_bytes).hexdigest().lower()
    if expected_sha256:
        if actual_sha256 != expected_sha256.strip().lower():
            raise InvalidInputError("Mã kiểm tra SHA-256 của gói cập nhật không khớp")

    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes), "r")
    except zipfile.BadZipFile as exc:
        raise InvalidInputError("Tệp cập nhật không phải định dạng .zip hợp lệ") from exc

    staging_dir = app_root / STAGING_DIR_NAME
    payload_dir = staging_dir / STAGING_PAYLOAD_DIR
    if payload_dir.exists():
        shutil.rmtree(payload_dir)
    payload_dir.mkdir(parents=True, exist_ok=True)
    (staging_dir / RESTART_FLAG_FILE).unlink(missing_ok=True)

    extracted = 0
    detected_version = target_version.strip()
    with zf:
        infos = zf.infolist()
        wrapper_prefix = _detect_wrapper_prefix([info.filename for info in infos])
        for info in infos:
            rel = _sanitize_archive_relpath(info.filename, wrapper_prefix)
            if rel is None:
                continue
            dest = (payload_dir / Path(*rel.parts)).resolve()
            if payload_dir.resolve() not in dest.parents and dest != payload_dir.resolve():
                raise InvalidInputError(f"Đường dẫn giải nén vượt phạm vi: {info.filename}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            data = zf.read(info.filename)
            dest.write_bytes(data)
            extracted += 1
            if not detected_version and rel.as_posix() == "VERSION":
                detected_version = data.decode("utf-8", errors="ignore").strip()

    if extracted == 0:
        shutil.rmtree(payload_dir, ignore_errors=True)
        raise InvalidInputError("Gói .zip không chứa tệp ứng dụng hợp lệ nào để cập nhật")

    pending = PendingUpdateInfo(
        version=detected_version or "patch",
        notes=notes.strip(),
        sha256=actual_sha256,
        staged_at=datetime.now(UTC).isoformat(),
        source=source,
        files_count=extracted,
    )
    ready_payload: dict[str, Any] = {
        "version": pending.version,
        "notes": pending.notes,
        "sha256": pending.sha256,
        "staged_at": pending.staged_at,
        "source": pending.source,
        "files_count": pending.files_count,
    }
    (staging_dir / STAGING_READY_FILE).write_text(
        json.dumps(ready_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return pending


async def download_and_stage_update(
    manifest: UpdateManifest,
    *,
    app_root: Path,
    transport: httpx.AsyncBaseTransport | None = None,
) -> PendingUpdateInfo:
    """Download the patch `.zip` from `manifest.download_url` and stage it safely."""
    url = _validate_http_url(manifest.download_url, label="download_url")
    try:
        async with httpx.AsyncClient(
            timeout=120.0,
            follow_redirects=True,
            transport=transport,
        ) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            payload = resp.content
    except httpx.HTTPError as exc:
        raise ExternalServiceError(f"Không thể tải gói cập nhật: {exc}") from exc

    return stage_update_zip_bytes(
        payload,
        app_root=app_root,
        expected_sha256=manifest.sha256,
        target_version=manifest.version,
        notes=manifest.notes,
        source="manifest",
    )


def apply_staged_update_sync(app_root: Path) -> int:
    """Copy staged payload files over `app_root`, keeping protected user data untouched."""
    staging_dir = app_root / STAGING_DIR_NAME
    payload_dir = staging_dir / STAGING_PAYLOAD_DIR
    if not payload_dir.is_dir():
        return 0

    copied = 0
    for src_path in payload_dir.rglob("*"):
        if src_path.is_dir():
            continue
        rel = src_path.relative_to(payload_dir)
        if not rel.parts:
            continue
        if rel.parts[0] in PROTECTED_TOP_ITEMS or rel.parts[0] not in ALLOWED_TOP_ITEMS:
            continue
        dest = app_root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_path, dest)
        copied += 1

    shutil.rmtree(staging_dir, ignore_errors=True)
    return copied
