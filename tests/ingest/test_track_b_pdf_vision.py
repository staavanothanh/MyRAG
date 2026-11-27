"""Tests for Track B `LayoutVisionPDFTrack` (page preflight, cache, visual screening, OCR)."""

import io
import json
import os
from pathlib import Path

import pymupdf
import pytest
from PIL import Image

from myrag.ai.system_one import SystemOneJudge
from myrag.db.store import LocalStore
from myrag.exceptions import ExternalServiceError
from myrag.ingest.track_b_pdf import LayoutVisionPDFTrack
from myrag.ingest.vault_sync import LocalFolderConnector, VaultSync
from tests.fakes import FakeEmbeddingAdapter, FakeLLMAdapter, FakeSystemOneAdapter


def _make_png_bytes(width: int, height: int, color: tuple[int, int, int]) -> bytes:
    img = Image.new("RGB", (width, height), color=color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _build_pdf_bytes(*, native_text: str = "", image_size: tuple[int, int] | None = None) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    if native_text:
        page.insert_text((72, 72), native_text)
    if image_size is not None:
        png = _make_png_bytes(image_size[0], image_size[1], (30, 120, 90))
        page.insert_image(
            pymupdf.Rect(72, 120, 72 + image_size[0], 120 + image_size[1]), stream=png
        )
    out = doc.tobytes()
    doc.close()
    return out


@pytest.mark.asyncio
async def test_track_b_native_scanned_cache_and_visual_screening(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    index_dir = tmp_path / "index"
    (vault / "docs").mkdir(parents=True)

    # 1. Native PDF without images -> 0 OCR calls
    native_pdf = vault / "docs" / "plain_native.pdf"
    native_pdf.write_bytes(
        _build_pdf_bytes(
            native_text="This is a purely native text regulation exceeding 40 characters."
        )
    )

    # 2. Scanned PDF (no text) -> triggers 1 Vision OCR call, cached on repeat
    scanned_pdf = vault / "docs" / "scanned_scan.pdf"
    scanned_pdf.write_bytes(_build_pdf_bytes(native_text=""))

    # 3. Native PDF with large chart image -> triggers System One screening then Vision extract
    chart_pdf = vault / "docs" / "chart_report.pdf"
    chart_pdf.write_bytes(
        _build_pdf_bytes(
            native_text="Quarterly exports rose significantly across all sectors in Q4.",
            image_size=(220, 180),
        )
    )

    store = LocalStore(index_dir / "myrag.sqlite", embedding_dim=1024)
    await store.initialize()
    embedder = FakeEmbeddingAdapter()
    llm = FakeLLMAdapter(vision_response="## Chart / OCR Data\nExport volume = 420 units.")

    def screen_scorer(_state, questions):
        if "contains_informational_visual" in questions:
            return {"contains_informational_visual": 0.91}
        return {}

    judge = SystemOneJudge(FakeSystemOneAdapter(screen_scorer))
    pdf_track = LayoutVisionPDFTrack(store=store, llm=llm, judge=judge, index_dir=index_dir)
    syncer = VaultSync(
        connector=LocalFolderConnector(vault),
        store=store,
        embedder=embedder,
        pdf_track=pdf_track,
        index_dir=index_dir,
    )

    r1 = await syncer.sync()
    assert r1.added == 3
    assert r1.errors == []
    # Scanned PDF (1 OCR) + Chart PDF (1 Visual Extract) = 2 vision calls total
    assert len(llm.vision_calls) == 2

    # Force re-index scanned_scan.pdf with modified filename to verify SHA-256 page cache reuse
    scanned_copy = vault / "docs" / "scanned_copy.pdf"
    scanned_copy.write_bytes(scanned_pdf.read_bytes())
    r2 = await syncer.sync()
    assert r2.added == 1
    assert len(llm.vision_calls) == 2  # Hit pdf_page_cache ($0 extra OCR!)

    # Verify PNG file persisted cleanly inside index_dir/page_cache
    files = await store.list_vault_files()
    chart_file = next(f for f in files if f["title"] == "chart_report.pdf")
    rel_png = await store.get_page_image_rel_path(chart_file["id"], 1)
    assert (index_dir / rel_png).exists()


@pytest.mark.asyncio
async def test_track_b_large_embedded_image_screens_compactly_and_compresses_vision(
    tmp_path: Path,
) -> None:
    index_dir = tmp_path / "index"
    index_dir.mkdir(parents=True, exist_ok=True)

    # Create a large high-entropy RGB raster image so rendered 150-DPI PNG exceeds 800 KB
    noisy_img = Image.frombytes("RGB", (1200, 900), os.urandom(1200 * 900 * 3))
    img_buf = io.BytesIO()
    noisy_img.save(img_buf, format="PNG")
    noisy_png = img_buf.getvalue()

    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text(
        (72, 72),
        "Market regulations overview and quarterly volume distribution chart across regions.",
    )
    page.insert_image(pymupdf.Rect(50, 110, 540, 760), stream=noisy_png)
    pdf_bytes = doc.tobytes()
    doc.close()

    store = LocalStore(index_dir / "myrag.sqlite", embedding_dim=1024)
    await store.initialize()
    llm = FakeLLMAdapter(vision_response="## Chart Extraction\nRegion A = 64%, Region B = 36%.")

    def strict_screen_scorer(state, questions):
        serialized = json.dumps(state)
        if "base64" in serialized.lower() or len(serialized) > 12_000:
            raise ExternalServiceError("System One HTTP 413: token limit exceeded")
        assert state["embedded_images_count"] >= 1
        return {"contains_informational_visual": 0.92}

    judge = SystemOneJudge(FakeSystemOneAdapter(strict_screen_scorer))
    pdf_track = LayoutVisionPDFTrack(store=store, llm=llm, judge=judge, index_dir=index_dir)

    result = await pdf_track.extract(
        rel_path="docs/large_chart.pdf",
        title="large_chart.pdf",
        raw=pdf_bytes,
    )
    assert result.status == "indexed"
    assert len(result.blocks) == 1
    assert "Market regulations overview" in result.blocks[0].text
    assert "Region A = 64%" in result.blocks[0].text
    assert len(llm.vision_calls) == 1

    raw_png_path = index_dir / result.blocks[0].page_image_rel_path
    assert raw_png_path.exists()
    raw_png_size = raw_png_path.stat().st_size
    assert raw_png_size > 800_000
    assert llm.vision_calls[0][1] < raw_png_size
