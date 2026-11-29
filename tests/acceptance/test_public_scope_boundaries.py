"""Source scope survives the public chat stream, repair, and targeted catalog budget."""

import json

import pytest

from myrag.db.store import LocalStore
from myrag.db.tabular_store import TabularStore
from myrag.ingest.vault_sync import LocalFolderConnector, VaultSync
from tests.acceptance.conftest import CatalogSQLAdapter, write_workbook
from tests.acceptance.test_sheet_identity import chat_events, citations_of
from tests.fakes import FakeEmbeddingAdapter


@pytest.mark.asyncio
async def test_explicit_empty_file_scope_does_not_mean_all_files(workbook_pair):
    store, tstore, _vault, _syncer = workbook_pair
    adapter = CatalogSQLAdapter(title="A.xlsx")
    events = await chat_events(store, tstore, adapter, file_ids=[])
    assert not citations_of(events), "Explicit empty scope must not retrieve A or B"
    assert not adapter.sql_catalogs, "Explicit empty scope must stop before SQL generation"
    assert any(e.event == "done" for e in events)


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["initial", "repair", "valid-repair"])
async def test_chat_sql_target_binding_also_applies_to_repair(workbook_pair, stage):
    store, tstore, _vault, _syncer = workbook_pair
    catalog = await store.list_tabular_catalog()
    a = next(sh for sh in catalog if sh["title"] == "A.xlsx")
    b = next(sh for sh in catalog if sh["title"] == "B.xlsx")

    class SQLAdapter(CatalogSQLAdapter):
        def __init__(self):
            super().__init__(title="A.xlsx")
            self.generated = []
            self.repairs = []

        async def complete(self, messages, **kwargs):
            prompt = messages[-1]["content"]
            if "Catalog:\n" in prompt:
                offered = json.loads(prompt.split("Catalog:\n", 1)[1].split("\n\nQuestion:", 1)[0])
                self.sql_catalogs.append(offered)
                sql = (
                    f'SELECT * FROM "{b["table_name"]}"'
                    if stage == "initial"
                    else f'SELECT missing_column FROM "{a["table_name"]}"'
                )
                self.generated.append(sql)
                return sql
            if "Target Table Schema:\n" in prompt:
                self.repairs.append(prompt)
                target = a if stage == "valid-repair" else b
                sql = f'SELECT * FROM "{target["table_name"]}"'
                self.generated.append(sql)
                return sql
            return await super().complete(messages, **kwargs)

    adapter = SQLAdapter()
    events = await chat_events(store, tstore, adapter, file_ids=[a["file_id"]])
    assert adapter.sql_catalogs
    assert all(
        {sh["table_name"] for sh in offered} == {a["table_name"]}
        for offered in adapter.sql_catalogs
    )
    assert len(adapter.repairs) == (0 if stage == "initial" else 1)
    citations = citations_of(events)
    if stage == "valid-repair":
        assert citations, "Corrected in-scope SQL must still work"
        assert all(c["file_id"] == a["file_id"] and c["row_index"] == 2 for c in citations)
        assert all("11" in c["content"] and "97" not in c["content"] for c in citations)
    else:
        assert not citations, "Rejected SQL must not become out-of-scope chat evidence"
    assert any(e.event == "done" for e in events)


@pytest.mark.asyncio
async def test_four_explicit_sheet_targets_are_not_silently_cut_to_three(tmp_path):
    vault = tmp_path / "vault"
    vault.mkdir()
    for i in range(1, 5):
        write_workbook(
            vault / f"Book{i}.xlsx",
            [["Item", "Description", "Value"], ["item", "Widget", str(i * 11)]],
            sheet=f"Data{i}",
        )
    store = LocalStore(tmp_path / "index" / "myrag.sqlite", embedding_dim=1024)
    await store.initialize()
    tstore = TabularStore(tmp_path / "index" / "myrag.duckdb")
    syncer = VaultSync(
        connector=LocalFolderConnector(vault),
        store=store,
        embedder=FakeEmbeddingAdapter(),
        tabular_store=tstore,
        index_dir=tmp_path / "index",
    )
    report = await syncer.sync()
    assert not report.errors
    assert report.added == 4

    class FourSheetAdapter(CatalogSQLAdapter):
        async def complete(self, messages, **kwargs):
            if "Catalog:\n" in messages[-1]["content"]:
                return await super().complete(messages, **kwargs)
            return json.dumps(
                {
                    "standalone_query": "Read all four selected sheets",
                    "mode": "tabular",
                    "intent": "compare",
                    "target_files": [f"Book{i}.xlsx" for i in range(1, 5)],
                    "target_sheets": [f"Data{i}" for i in range(1, 5)],
                }
            )

    adapter = FourSheetAdapter()
    events = await chat_events(store, tstore, adapter)
    # Budget refusal is allowed; executing with an incomplete target inventory is not.
    if adapter.sql_catalogs:
        assert all(
            {sh["sheet_name"] for sh in offered} == {f"Data{i}" for i in range(1, 5)}
            for offered in adapter.sql_catalogs
        ), "Fourth explicit target silently vanished"
    else:
        assert not citations_of(events)
        assert any(e.event == "done" and e.data.get("abstained") for e in events)
