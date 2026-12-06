CREATE TABLE IF NOT EXISTS ai_settings (
    id SMALLINT PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    provider VARCHAR(30) NOT NULL
        CHECK (provider IN ('groq', 'openai', 'gemini')),
    model VARCHAR(150) NOT NULL,
    encrypted_api_key TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
