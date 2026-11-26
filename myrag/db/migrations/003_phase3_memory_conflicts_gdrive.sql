-- Phase 3 schema additions: file lifecycle, memory metadata/embeddings, conflict diff details, Google Drive sync state

ALTER TABLE vault_files ADD COLUMN lifecycle_status TEXT NOT NULL DEFAULT 'active';
ALTER TABLE vault_files ADD COLUMN effective_note TEXT NOT NULL DEFAULT '';

ALTER TABLE user_memories ADD COLUMN category TEXT NOT NULL DEFAULT 'general';
ALTER TABLE user_memories ADD COLUMN embedding_json TEXT NOT NULL DEFAULT '[]';
ALTER TABLE user_memories ADD COLUMN superseded_by TEXT NOT NULL DEFAULT '';

ALTER TABLE doc_conflicts ADD COLUMN conflict_type TEXT NOT NULL DEFAULT 'semantic';
ALTER TABLE doc_conflicts ADD COLUMN rel_path_a TEXT NOT NULL DEFAULT '';
ALTER TABLE doc_conflicts ADD COLUMN rel_path_b TEXT NOT NULL DEFAULT '';
ALTER TABLE doc_conflicts ADD COLUMN excerpt_a TEXT NOT NULL DEFAULT '';
ALTER TABLE doc_conflicts ADD COLUMN excerpt_b TEXT NOT NULL DEFAULT '';
ALTER TABLE doc_conflicts ADD COLUMN resolution_action TEXT NOT NULL DEFAULT '';
ALTER TABLE doc_conflicts ADD COLUMN resolution_note TEXT NOT NULL DEFAULT '';
ALTER TABLE doc_conflicts ADD COLUMN s1_scores_json TEXT NOT NULL DEFAULT '{}';

CREATE TABLE IF NOT EXISTS gdrive_sync_state (
    folder_id TEXT PRIMARY KEY,
    start_page_token TEXT NOT NULL DEFAULT '',
    last_sync_at TEXT NOT NULL,
    files_synced INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_vault_files_lifecycle ON vault_files(lifecycle_status);
CREATE INDEX IF NOT EXISTS idx_user_memories_status ON user_memories(status);
CREATE INDEX IF NOT EXISTS idx_doc_conflicts_status ON doc_conflicts(resolution_status);
