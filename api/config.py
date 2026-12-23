"""환경 변수에서 설정을 읽습니다. 값은 .env에 넣습니다."""

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    anthropic_api_key: str | None
    claude_model: str
    database_url: str | None
    kakao_rest_api_key: str | None
    embedding_model: str
    rag_min_score: float
    rag_top_k: int


def get_settings() -> Settings:
    return Settings(
        anthropic_api_key=os.getenv("ANTHROPIC_API_KEY") or None,
        claude_model=os.getenv("CLAUDE_MODEL") or "claude-haiku-5-5",
        database_url=os.getenv("DATABASE_URL") or None,
        kakao_rest_api_key=os.getenv("KAKAO_REST_API_KEY") or None,
        embedding_model=os.getenv("EMBEDDING_MODEL") or "BAAI/bge-m3",
        rag_min_score=float(os.getenv("RAG_MIN_SCORE") or "0.55"),
        rag_top_k=int(os.getenv("RAG_TOP_K") or "4"),
    )
