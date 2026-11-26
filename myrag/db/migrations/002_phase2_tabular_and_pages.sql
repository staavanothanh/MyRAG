-- Phase 2 schema additions: Tabular sheet catalog, PDF page cache, and chunk page image path

CREATE TABLE IF NOT EXISTS tabular_sheets (
    id TEXT PRIMARY KEY,
    file_id TEXT NOT NULL REFERENCES vault_files(id) ON DELETE CASCADE,
    rel_path TEXT NOT NULL,
    collection TEXT NOT NULL,
    title TEXT NOT NULL,
    sheet_name TEXT NOT NULL,
    table_name TEXT UNIQUE NOT NULL,
    row_count INTEGER NOT NULL,
    data_start_row INTEGER NOT NULL,
    banner TEXT NOT NULL DEFAULT '',
    columns_json TEXT NOT NULL,
    sample_rows_json TEXT NOT NULL,
    indexed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pdf_page_cache (
    page_sha256 TEXT PRIMARY KEY,
    rel_path TEXT NOT NULL,
    page_num INTEGER NOT NULL,
    png_rel_path TEXT NOT NULL,
    ocr_markdown TEXT NOT NULL DEFAULT '',
    is_scanned INTEGER NOT NULL DEFAULT 0,
    has_visual_content INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

ALTER TABLE chunks ADD COLUMN page_image_rel_path TEXT NOT NULL DEFAULT '';

CREATE INDEX IF NOT EXISTS idx_tabular_sheets_file_id ON tabular_sheets(file_id);
CREATE INDEX IF NOT EXISTS idx_tabular_sheets_collection ON tabular_sheets(collection);
CREATE INDEX IF NOT EXISTS idx_pdf_page_cache_rel_page ON pdf_page_cache(rel_path, page_num);
