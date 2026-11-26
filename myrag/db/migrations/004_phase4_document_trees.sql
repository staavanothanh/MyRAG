-- Phase 4: Document hierarchical trees for long-document navigation (DecisionRAG / PageIndex)

CREATE TABLE IF NOT EXISTS document_trees (
    file_id TEXT PRIMARY KEY REFERENCES vault_files(id) ON DELETE CASCADE,
    rel_path TEXT NOT NULL,
    collection TEXT NOT NULL,
    title TEXT NOT NULL,
    node_count INTEGER NOT NULL DEFAULT 0,
    max_depth INTEGER NOT NULL DEFAULT 0,
    tree_json TEXT NOT NULL,
    tree_file_rel_path TEXT NOT NULL DEFAULT '',
    indexed_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_document_trees_collection ON document_trees(collection);
