"""Read-only inspection of Vault freshness without invoking model providers."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

from myrag.db.store import LocalStore
from myrag.ingest.vault_sync import SourceConnector


class KnowledgeMaintenance:
    """Compare a complete Vault snapshot with the last successfully indexed manifest."""

    def __init__(self, *, store: LocalStore, connector: SourceConnector) -> None:
        self.store = store
        self.connector = connector

    async def inspect(self) -> dict[str, Any]:
        checked_at = datetime.now(UTC).isoformat()
        scanned, diagnostics = await asyncio.to_thread(self.connector.scan_snapshot)
        rows = await self.store.list_vault_files()
        existing = {row["rel_path"]: row for row in rows}
        observed = {item.rel_path for item in scanned}
        complete = diagnostics.complete and diagnostics.root_exists
        last_sync = await self.store.get_latest_async_job("vault_sync")
        added = sorted(item.rel_path for item in scanned if item.rel_path not in existing)
        modified = sorted(
            item.rel_path
            for item in scanned
            if item.rel_path in existing and existing[item.rel_path]["sha256"] != item.sha256
        )
        deleted = sorted(set(existing) - observed) if complete else []
        result: dict[str, Any] = {
            "checked_at": checked_at,
            "last_sync_status": str(last_sync["status"]) if last_sync else None,
            "last_sync_at": str(last_sync["updated_at"]) if last_sync else None,
            "last_sync_errors": list((last_sync.get("result") or {}).get("errors") or [])
            if last_sync
            else [],
            "scan_complete": complete,
            "root_accessible": diagnostics.root_exists,
            "scan_errors": list(diagnostics.errors),
            "scan_skipped": list(diagnostics.skipped),
            "added": added,
            "modified": modified,
            "deleted": deleted,
            "pending_changes": len(added) + len(modified) + len(deleted) if complete else None,
            "file_errors": [
                {"rel_path": row["rel_path"], "status": row["status"]}
                for row in rows
                if row["status"] not in {"indexed", "skipped_unsupported"}
            ],
            "unsupported": [
                row["rel_path"] for row in rows if row["status"] == "skipped_unsupported"
            ],
            "integrity": "unknown",
            "compatibility": "unknown",
            "conflict_coverage": "unknown",
            "generation": None,
        }
        await self.store.put_maintenance_state("last_inspection", result)
        return result

    async def last_inspection(self) -> dict[str, Any] | None:
        return await self.store.get_maintenance_state("last_inspection")
