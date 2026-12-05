"""Build portable Windows distribution (`MyRAG-Portable.zip`) and patch releases.

Usage:
    # Full portable package + zip (with clean .env from .env.example)
    .venv\\Scripts\\python.exe scripts/build_portable.py ^
        --out-dir D:\\Learning_Programing\\my-project

    # Full portable package + zip copying repo .env silently (preserving API keys)
    .venv\\Scripts\\python.exe scripts/build_portable.py ^
        --out-dir D:\\Learning_Programing\\my-project --copy-env

    # Lightweight patch zip (~20 MB) + version.json for existing portable customers
    .venv\\Scripts\\python.exe scripts/build_portable.py --patch-only ^
        --out-dir D:\\Learning_Programing\\my-project\\releases --notes "Mô tả cập nhật"
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import zipfile
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = Path(__file__).resolve().parent / "portable_templates"

_EXCLUDE_PY_SITE_DIRS = {
    "_pytest",
    "mypy",
    "mypyc",
    "ruff",
    "pluggy",
    "iniconfig",
    "types_requests",
    "requests-stubs",
    "_duckdb-stubs",
    "myrag-0.1.0.dist-info",
    "__pycache__",
}


def _read_app_version() -> str:
    init_text = (REPO_ROOT / "myrag" / "__init__.py").read_text(encoding="utf-8")
    m = re.search(r'__version__\s*=\s*["\']([^"\']+)["\']', init_text)
    return m.group(1) if m else "0.1.0"


def _build_frontend_standalone(stage_dir: Path, dest_frontend: Path) -> None:
    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    shutil.copytree(
        REPO_ROOT / "frontend",
        stage_dir,
        ignore=shutil.ignore_patterns(".next", "node_modules", "tests"),
    )
    shutil.copytree(REPO_ROOT / "frontend" / "node_modules", stage_dir / "node_modules")

    cfg_path = stage_dir / "next.config.ts"
    cfg_text = cfg_path.read_text(encoding="utf-8")
    cfg_text = cfg_text.replace(
        "const nextConfig: NextConfig = {",
        'const nextConfig: NextConfig = {\n  output: "standalone",',
        1,
    )
    cfg_path.write_text(cfg_text, encoding="utf-8")

    npm_cmd = "npm.cmd" if os.name == "nt" else "npm"
    subprocess.run([npm_cmd, "run", "build"], cwd=stage_dir, check=True)

    if dest_frontend.exists():
        shutil.rmtree(dest_frontend)
    shutil.copytree(stage_dir / ".next" / "standalone", dest_frontend)
    shutil.copytree(stage_dir / ".next" / "static", dest_frontend / ".next" / "static")
    if (stage_dir / "public").is_dir():
        shutil.copytree(stage_dir / "public", dest_frontend / "public")
    shutil.rmtree(stage_dir, ignore_errors=True)


def _copy_python_runtime(dest_py: Path) -> None:
    base_py = Path(sys.base_prefix)
    dest_py.mkdir(parents=True, exist_ok=True)
    for fname in (
        "python.exe",
        "pythonw.exe",
        "python3.dll",
        "python312.dll",
        "vcruntime140.dll",
        "vcruntime140_1.dll",
        "LICENSE.txt",
    ):
        src = base_py / fname
        if src.is_file():
            shutil.copy2(src, dest_py / fname)

    shutil.copytree(
        base_py / "DLLs",
        dest_py / "DLLs",
        ignore=shutil.ignore_patterns("*_test*.pyd", "_tkinter.pyd", "tcl*.dll", "tk*.dll"),
    )
    shutil.copytree(
        base_py / "Lib",
        dest_py / "Lib",
        ignore=shutil.ignore_patterns(
            "site-packages", "test", "tkinter", "idlelib", "turtledemo", "__pycache__"
        ),
    )

    venv_site = REPO_ROOT / ".venv" / "Lib" / "site-packages"
    dest_site = dest_py / "Lib" / "site-packages"
    shutil.copytree(
        venv_site,
        dest_site,
        ignore=shutil.ignore_patterns(
            *sorted(_EXCLUDE_PY_SITE_DIRS),
            "pytest*",
            "mypy*",
            "ruff*",
            "pip*",
            "types_requests*",
            "__editable__*",
        ),
    )
    (dest_site / "myrag_portable.pth").write_text("..\\..\\..\n", encoding="ascii")


def _write_clean_env(dest_env: Path, *, copy_existing: bool) -> None:
    if copy_existing and (REPO_ROOT / ".env").is_file():
        txt = (REPO_ROOT / ".env").read_text(encoding="utf-8")
    else:
        txt = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
        txt = re.sub(
            r"(?m)^OPEN_NOTEBOOK_ENCRYPTION_KEY=.*$",
            f"OPEN_NOTEBOOK_ENCRYPTION_KEY={secrets.token_hex(32)}",
            txt,
        )
    txt, n1 = re.subn(r"(?m)^MYRAG_VAULT_DIR=.*$", "MYRAG_VAULT_DIR=./data/vault", txt)
    if n1 == 0:
        txt += "\nMYRAG_VAULT_DIR=./data/vault\n"
    txt, n2 = re.subn(r"(?m)^MYRAG_INDEX_DIR=.*$", "MYRAG_INDEX_DIR=./.myrag_index", txt)
    if n2 == 0:
        txt += "\nMYRAG_INDEX_DIR=./.myrag_index\n"
    example_manifest = ""
    m_ex = re.search(
        r"(?m)^MYRAG_UPDATE_MANIFEST_URL=(.+)$",
        (REPO_ROOT / ".env.example").read_text(encoding="utf-8"),
    )
    if m_ex:
        example_manifest = m_ex.group(1).strip()
    if example_manifest:
        m_cur = re.search(r"(?m)^MYRAG_UPDATE_MANIFEST_URL=(.*)$", txt)
        if m_cur is None:
            txt += f"\nMYRAG_UPDATE_MANIFEST_URL={example_manifest}\n"
        elif not m_cur.group(1).strip():
            txt = re.sub(
                r"(?m)^MYRAG_UPDATE_MANIFEST_URL=.*$",
                f"MYRAG_UPDATE_MANIFEST_URL={example_manifest}",
                txt,
            )
    dest_env.write_text(txt, encoding="utf-8")


def _zip_directory(root_dir: Path, zip_path: Path, *, include_root_folder: bool) -> int:
    parent = root_dir.parent if include_root_folder else root_dir
    count = 0
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for dirpath, dirnames, filenames in os.walk(root_dir):
            dpath = Path(dirpath)
            if not dirnames and not filenames and dpath != root_dir:
                zf.write(dpath, dpath.relative_to(parent))
            for fn in filenames:
                fpath = dpath / fn
                zf.write(fpath, fpath.relative_to(parent))
                count += 1
    return count


def _write_common_app_files(target_dir: Path, version: str) -> None:
    shutil.copytree(
        REPO_ROOT / "myrag",
        target_dir / "myrag",
        ignore=shutil.ignore_patterns("__pycache__", "eval"),
    )
    shutil.copy2(REPO_ROOT / ".env.example", target_dir / ".env.example")
    shutil.copy2(REPO_ROOT / "LICENSE", target_dir / "LICENSE")
    shutil.copy2(REPO_ROOT / "THIRD_PARTY_NOTICES.md", target_dir / "THIRD_PARTY_NOTICES.md")
    (target_dir / "VERSION").write_text(version + "\n", encoding="utf-8")
    for tpl_name in ("Start-MyRAG.bat", "start_myrag.ps1", "HUONG_DAN_SU_DUNG.txt"):
        shutil.copy2(TEMPLATES_DIR / tpl_name, target_dir / tpl_name)


def build_patch(out_dir: Path, *, notes: str, download_url: str) -> Path:
    """Build a lightweight patch zip + `version.json` manifest (no user data or runtime)."""
    version = _read_app_version()
    out_dir.mkdir(parents=True, exist_ok=True)
    patch_stage = out_dir / f"_patch_stage_{version}"
    fe_stage = out_dir / "_myrag_fe_stage"
    if patch_stage.exists():
        shutil.rmtree(patch_stage)
    patch_stage.mkdir(parents=True, exist_ok=True)

    _write_common_app_files(patch_stage, version)
    _build_frontend_standalone(fe_stage, patch_stage / "frontend")

    patch_zip = out_dir / f"MyRAG-Patch-{version}.zip"
    if patch_zip.exists():
        patch_zip.unlink()
    count = _zip_directory(patch_stage, patch_zip, include_root_folder=False)
    shutil.rmtree(patch_stage, ignore_errors=True)

    sha256 = hashlib.sha256(patch_zip.read_bytes()).hexdigest()
    manifest = {
        "version": version,
        "download_url": download_url or f"./{patch_zip.name}",
        "sha256": sha256,
        "notes": notes,
        "published_at": datetime.now(UTC).isoformat(),
    }
    (out_dir / "version.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"PATCH_READY: {patch_zip} ({count} files, sha256={sha256})")
    return patch_zip


def build_full_portable(out_dir: Path, *, copy_env: bool) -> Path:
    """Build the full self-contained portable folder and `.zip` archive."""
    version = _read_app_version()
    out_dir.mkdir(parents=True, exist_ok=True)
    pkg_dir = out_dir / "MyRAG-Portable"
    fe_stage = out_dir / "_myrag_fe_stage"
    if pkg_dir.exists():
        shutil.rmtree(pkg_dir)
    pkg_dir.mkdir(parents=True, exist_ok=True)

    _write_common_app_files(pkg_dir, version)
    _build_frontend_standalone(fe_stage, pkg_dir / "frontend")

    node_src = shutil.which("node")
    if not node_src:
        raise RuntimeError("node executable not found on PATH")
    node_dir = pkg_dir / "runtime" / "node"
    node_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(node_src, node_dir / "node.exe")

    _copy_python_runtime(pkg_dir / "runtime" / "python")
    (pkg_dir / "data" / "vault").mkdir(parents=True, exist_ok=True)
    _write_clean_env(pkg_dir / ".env", copy_existing=copy_env)

    zip_path = out_dir / "MyRAG-Portable.zip"
    if zip_path.exists():
        zip_path.unlink()
    count = _zip_directory(pkg_dir, zip_path, include_root_folder=True)
    size_mb = round(zip_path.stat().st_size / (1024 * 1024), 1)
    print(f"PORTABLE_READY: {zip_path} ({count} files, {size_mb} MB)")
    return zip_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Build MyRAG portable package or patch zip")
    parser.add_argument("--out-dir", type=Path, required=True, help="Output parent directory")
    parser.add_argument(
        "--copy-env",
        action="store_true",
        help="Silently copy repo .env into portable package (updating vault/index paths only)",
    )
    parser.add_argument("--patch-only", action="store_true", help="Build lightweight patch zip")
    parser.add_argument("--notes", default="", help="Release notes for version.json")
    parser.add_argument("--download-url", default="", help="Public download URL for version.json")
    args = parser.parse_args()

    if args.patch_only:
        build_patch(args.out_dir.resolve(), notes=args.notes, download_url=args.download_url)
    else:
        build_full_portable(args.out_dir.resolve(), copy_env=args.copy_env)


if __name__ == "__main__":
    main()
