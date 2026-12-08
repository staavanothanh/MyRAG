-- Separate local search sessions ('search') from AI chat sessions ('chat') and track origin
ALTER TABLE chat_sessions ADD COLUMN mode TEXT NOT NULL DEFAULT 'chat' CHECK (mode IN ('chat', 'search'));
ALTER TABLE chat_sessions ADD COLUMN source_session_id TEXT;
CREATE INDEX IF NOT EXISTS idx_chat_sessions_mode_updated ON chat_sessions(mode, updated_at DESC);
