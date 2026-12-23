-- 병원갈까 데이터베이스 (PostgreSQL + pgvector)
CREATE EXTENSION IF NOT EXISTS vector;

-- 강아지 프로필
CREATE TABLE IF NOT EXISTS dogs (
    id          SERIAL PRIMARY KEY,
    name        TEXT NOT NULL,
    breed       TEXT,
    age_years   REAL,
    weight_kg   REAL,
    sex         TEXT,
    neutered    BOOLEAN,
    conditions  TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- 데모 스크립트가 넣은 강아지 표시 (--reset은 이 강아지만 지웁니다)
ALTER TABLE dogs ADD COLUMN IF NOT EXISTS is_demo BOOLEAN NOT NULL DEFAULT false;

-- 상담 이력 = 증상 기록
CREATE TABLE IF NOT EXISTS consultations (
    id          SERIAL PRIMARY KEY,
    dog_id      INTEGER NOT NULL REFERENCES dogs(id) ON DELETE CASCADE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    message     TEXT NOT NULL,
    symptoms    TEXT[] NOT NULL DEFAULT '{}',
    level       TEXT NOT NULL CHECK (level IN ('응급', '주의', '관찰')),
    answer      TEXT NOT NULL,
    reasons     JSONB NOT NULL DEFAULT '[]',
    sources     JSONB NOT NULL DEFAULT '[]',
    hospitals   JSONB NOT NULL DEFAULT '[]',
    rule        TEXT
);
CREATE INDEX IF NOT EXISTS consultations_dog_time ON consultations (dog_id, created_at DESC);

-- 대화방 (강아지마다 여러 개). 같은 방의 앞 대화를 AI가 보고 이어서 답합니다.
CREATE TABLE IF NOT EXISTS conversations (
    id          SERIAL PRIMARY KEY,
    dog_id      INTEGER NOT NULL REFERENCES dogs(id) ON DELETE CASCADE,
    title       TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS conversations_dog_time ON conversations (dog_id, updated_at DESC);

-- 대화 한 턴 = 보호자 질문 + 상담 결과. 증상 기록에 남지 않는 질문(묻기만 한 질문 등)도 저장합니다.
CREATE TABLE IF NOT EXISTS chat_turns (
    id              SERIAL PRIMARY KEY,
    conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    result          JSONB NOT NULL
);
CREATE INDEX IF NOT EXISTS chat_turns_conversation ON chat_turns (conversation_id, created_at);

-- 증상 기록이 나온 대화방 (기록에서 그 대화를 다시 열 때 씁니다)
ALTER TABLE consultations ADD COLUMN IF NOT EXISTS conversation_id INTEGER REFERENCES conversations(id) ON DELETE SET NULL;

-- RAG용 상담 자료 (BGE-M3 = 1024차원)
CREATE TABLE IF NOT EXISTS vet_docs (
    id          SERIAL PRIMARY KEY,
    title       TEXT NOT NULL,
    question    TEXT,
    answer      TEXT NOT NULL,
    source_name TEXT NOT NULL,
    source_url  TEXT,
    embedding   vector(1024) NOT NULL
);
CREATE INDEX IF NOT EXISTS vet_docs_embedding ON vet_docs USING hnsw (embedding vector_cosine_ops);

-- 동물병원 (공공데이터를 불러와 저장)
CREATE TABLE IF NOT EXISTS hospitals (
    id          SERIAL PRIMARY KEY,
    name        TEXT NOT NULL,
    address     TEXT,
    phone       TEXT,
    lat         DOUBLE PRECISION NOT NULL,
    lon         DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS hospitals_lat_lon ON hospitals (lat, lon);
