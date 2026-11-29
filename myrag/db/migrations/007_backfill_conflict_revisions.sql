-- Conservatively schedule existing active indexed documents for a conflict scan.
-- Existing queued revisions are preserved, including newer pending work.
INSERT INTO conflict_revision_queue(file_id, sha256, queued_at)
SELECT vf.id, vf.sha256, COALESCE(vf.indexed_at, CURRENT_TIMESTAMP)
FROM vault_files vf
WHERE vf.status = 'indexed' AND vf.lifecycle_status = 'active'
  AND NOT EXISTS (
      SELECT 1 FROM conflict_revision_queue q
      WHERE q.file_id = vf.id AND q.sha256 = vf.sha256
  );
