"""병원갈까 AI 서버 (FastAPI)

실행: uvicorn api.main:app --reload
"""

import logging
from functools import lru_cache

from fastapi import Depends, FastAPI, HTTPException, Query

from .agent import AgentError, run_agent
from .config import get_settings
from .db import MemoryRepository, PostgresRepository
from .hospitals import KakaoGeocoder
from .models import ConsultIn, ConsultOut, Dog, DogIn, Record
from .pipeline import DogNotFound, Services, consult
from .rag import BGEM3Embedder

log = logging.getLogger("hospital_galkka")
app = FastAPI(title="병원갈까 API", version="0.1.0")


@lru_cache
def get_services() -> Services:
    st = get_settings()
    if st.database_url:
        repo = PostgresRepository(st.database_url)
        repo.init_schema()
    else:
        log.warning("DATABASE_URL이 없어 메모리 저장소를 씁니다. 서버를 끄면 기록이 사라집니다.")
        repo = MemoryRepository()

    # 키가 없어도 서버는 켜집니다. 응급 규칙 상담과 프로필·기록 API는 키 없이 동작합니다.
    client = None
    if st.anthropic_api_key:
        import anthropic

        client = anthropic.Anthropic(api_key=st.anthropic_api_key)
    else:
        log.warning("ANTHROPIC_API_KEY가 없습니다. AI 상담은 꺼지고 응급 규칙 상담만 동작합니다.")

    def agent(message, tools):
        if client is None:
            raise AgentError("AI 상담을 쓸 수 없습니다. 서버에 ANTHROPIC_API_KEY가 설정되지 않았습니다.", 503)
        return run_agent(client, st.claude_model, message, tools)

    geocoder = KakaoGeocoder(st.kakao_rest_api_key) if st.kakao_rest_api_key else None
    return Services(
        repo=repo,
        embedder=BGEM3Embedder(st.embedding_model),
        agent=agent,
        find_location=geocoder.find_location if geocoder else None,
        rag_top_k=st.rag_top_k,
        rag_min_score=st.rag_min_score,
    )


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/dogs", response_model=Dog)
def create_dog(dog: DogIn, s: Services = Depends(get_services)) -> Dog:
    return s.repo.create_dog(dog)


@app.get("/dogs", response_model=list[Dog])
def list_dogs(s: Services = Depends(get_services)) -> list[Dog]:
    return s.repo.list_dogs()


@app.get("/dogs/{dog_id}", response_model=Dog)
def get_dog(dog_id: int, s: Services = Depends(get_services)) -> Dog:
    dog = s.repo.get_dog(dog_id)
    if dog is None:
        raise HTTPException(404, "강아지를 찾을 수 없습니다.")
    return dog


@app.get("/dogs/{dog_id}/records", response_model=list[Record])
def list_records(dog_id: int, limit: int = Query(50, ge=1, le=1000),
                 s: Services = Depends(get_services)) -> list[Record]:
    return s.repo.list_records(dog_id, limit)


@app.post("/consult", response_model=ConsultOut)
def post_consult(req: ConsultIn, s: Services = Depends(get_services)) -> ConsultOut:
    try:
        return consult(req, s)
    except DogNotFound:
        raise HTTPException(404, "강아지를 찾을 수 없습니다.")
    except AgentError as e:
        raise HTTPException(e.status_code, e.message)
