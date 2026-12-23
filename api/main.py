"""병원갈까 AI 서버 (FastAPI)

실행: uvicorn api.main:app --reload
"""

import logging
import threading
from contextlib import asynccontextmanager
from functools import lru_cache

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .agent import AgentError, run_agent
from .config import get_settings
from .db import MemoryRepository, PostgresRepository
from .hospitals import KakaoGeocoder
from .models import ConsultIn, ConsultOut, Conversation, Dog, DogIn, Record
from .pipeline import ConversationNotFound, DogNotFound, Services, consult
from .rag import BGEM3Embedder

log = logging.getLogger("hospital_galkka")


def warm_up() -> None:
    """서버가 켜질 때 DB 연결과 임베딩 모델을 미리 준비해, 첫 상담이 느려지지 않게 합니다."""
    try:
        get_services().embedder.embed(["준비"])
        log.info("임베딩 모델을 미리 불러왔습니다.")
    except Exception:  # 미리 불러오기에 실패해도 서버는 켜 둡니다. 첫 상담 때 다시 시도합니다.
        log.exception("미리 불러오기에 실패했습니다.")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # 모델을 불러오는 15초쯤 동안에도 서버가 응답하도록 따로 실행합니다.
    threading.Thread(target=warm_up, daemon=True).start()
    yield


app = FastAPI(title="병원갈까 API", version="0.1.0", lifespan=lifespan)


@app.exception_handler(RequestValidationError)
async def validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
    """입력 오류를 422로 돌려줍니다.

    보낸 값(input)은 빼고 돌려줍니다. NaN 같은 값은 JSON으로 다시 만들 수 없어 500이 되기 때문입니다.
    """
    detail = [{k: v for k, v in e.items() if k not in ("input", "ctx", "url")} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": detail})


_services_lock = threading.Lock()


def get_services() -> Services:
    # 미리 불러오기와 첫 요청이 동시에 와도 한 번만 만듭니다 (모델을 두 번 올리면 GPU 메모리가 모자랍니다).
    with _services_lock:
        return _build_services()


def _clear_services() -> None:
    _build_services.cache_clear()


get_services.cache_clear = _clear_services  # 테스트에서 설정을 바꿔 다시 만들 때 씁니다.


@lru_cache
def _build_services() -> Services:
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

        # 다시 시도는 run_agent가 남은 시간을 보고 직접 합니다.
        client = anthropic.Anthropic(api_key=st.anthropic_api_key, max_retries=0)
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


DB_ERROR = "데이터베이스에 연결하지 못했습니다. PostgreSQL이 켜져 있는지, .env의 DATABASE_URL이 맞는지 확인해 주세요."


def _is_db_error(e: Exception) -> bool:
    try:
        import psycopg
    except ImportError:
        return False
    return isinstance(e, psycopg.OperationalError)


@app.exception_handler(Exception)
async def unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
    """DB 연결 문제는 원인을 알 수 있게 503으로, 나머지는 500으로 돌려줍니다."""
    if _is_db_error(exc):
        return JSONResponse(status_code=503, content={"detail": DB_ERROR})
    log.exception("예상하지 못한 오류", exc_info=exc)
    return JSONResponse(status_code=500, content={"detail": "Internal Server Error"})


@app.get("/health")
def health(s: Services = Depends(get_services)) -> dict:
    """서버가 켜져 있고 DB에도 연결되면 ok. DB에 못 붙으면 503입니다. (start_windows.bat이 봅니다)"""
    if isinstance(s.repo, PostgresRepository):
        s.repo._execute("SELECT 1")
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
    if s.repo.get_dog(dog_id) is None:
        raise HTTPException(404, "강아지를 찾을 수 없습니다.")
    return s.repo.list_records(dog_id, limit)


@app.get("/dogs/{dog_id}/conversations", response_model=list[Conversation])
def list_conversations(dog_id: int, s: Services = Depends(get_services)) -> list[Conversation]:
    """강아지의 대화방 목록 (최근 대화가 위)."""
    if s.repo.get_dog(dog_id) is None:
        raise HTTPException(404, "강아지를 찾을 수 없습니다.")
    return s.repo.list_conversations(dog_id)


@app.get("/conversations/{conversation_id}/turns", response_model=list[ConsultOut])
def list_turns(conversation_id: int, s: Services = Depends(get_services)) -> list[ConsultOut]:
    """대화방의 질문과 답 (오래된 순)."""
    if s.repo.get_conversation(conversation_id) is None:
        raise HTTPException(404, "대화를 찾을 수 없습니다.")
    return s.repo.list_turns(conversation_id)


@app.post("/consult", response_model=ConsultOut)
def post_consult(req: ConsultIn, s: Services = Depends(get_services)) -> ConsultOut:
    try:
        return consult(req, s)
    except DogNotFound:
        raise HTTPException(404, "강아지를 찾을 수 없습니다.")
    except ConversationNotFound:
        raise HTTPException(404, "대화를 찾을 수 없습니다. 새 대화로 다시 시작해 주세요.")
    except AgentError as e:
        raise HTTPException(e.status_code, e.message)
