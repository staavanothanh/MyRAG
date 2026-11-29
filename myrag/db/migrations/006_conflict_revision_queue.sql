-- Enqueue indexed revisions in the same SQLite transaction as the manifest write.
CREATE TABLE conflict_revision_queue (
    revision INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    queued_at TEXT NOT NULL
);
CREATE INDEX idx_conflict_revision_file ON conflict_revision_queue(file_id, revision);
CREATE TRIGGER enqueue_conflict_revision_insert AFTER INSERT ON vault_files
WHEN NEW.status = 'indexed'
BEGIN
    INSERT INTO conflict_revision_queue(file_id, sha256, queued_at)
    VALUES (NEW.id, NEW.sha256, NEW.indexed_at);
END;
CREATE TRIGGER enqueue_conflict_revision_update AFTER UPDATE OF sha256, status ON vault_files
WHEN NEW.status = 'indexed' AND (OLD.sha256 != NEW.sha256 OR OLD.status != 'indexed')
BEGIN
    INSERT INTO conflict_revision_queue(file_id, sha256, queued_at)
    VALUES (NEW.id, NEW.sha256, NEW.indexed_at);
END;
