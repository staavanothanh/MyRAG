CREATE TABLE IF NOT EXISTS chat_attempts (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES chat_sessions(id) ON DELETE CASCADE,
    query TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('unresolved', 'completed')),
    created_at TEXT NOT NULL,
    assistant_message_id TEXT REFERENCES chat_messages(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS idx_chat_attempts_session ON chat_attempts(session_id, created_at);
