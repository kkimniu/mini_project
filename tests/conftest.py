import pytest

from api.agent import AgentResult
from api.db import MemoryRepository
from api.models import DogIn
from api.pipeline import Services


class FakeEmbedder:
    """글자 몇 개로 만든 가짜 벡터. 같은 단어가 많을수록 비슷하게 나옵니다."""

    VOCAB = ["구토", "토", "노란", "설사", "기침", "밥", "피부"]

    def embed(self, texts):
        return [[float(t.count(w)) + 0.01 for w in self.VOCAB] for t in texts]


class FakeAgent:
    """Claude 대신 쓰는 가짜 상담. 도구를 실제로 불러 보고 정해진 답을 돌려줍니다."""

    def __init__(self, level="관찰"):
        self.level = level
        self.calls = []

    def __call__(self, message, tools):
        self.calls.append(message)
        profile = tools["get_pet_profile"]({})
        found = tools["search_vet_docs"]({"query": message})
        docs = {d["doc_id"]: d for d in found["docs"]}
        return AgentResult(
            level=self.level,
            answer="집에서 지켜봐 주세요.",
            reasons=[f"최근 기록 {len(profile['recent_records'])}건을 확인했습니다."],
            used_doc_ids=list(docs)[:1],
            retrieved_docs=docs,
        )


@pytest.fixture
def repo():
    r = MemoryRepository()
    r.create_dog(DogIn(name="콩이", breed="말티즈", age_years=3, weight_kg=3.2))
    emb = FakeEmbedder()
    q = "강아지가 노란 토를 해요"
    r.add_doc(q, q, "공복 시간이 길면 노란 토를 할 수 있습니다.", "AI Hub", "https://example.org/aihub",
              emb.embed([q])[0])
    r.add_hospital("가까운동물병원", "서울 강남구", "02-000-0000", 37.5000, 127.0360)
    r.add_hospital("먼동물병원", "부산", None, 35.1, 129.0)
    return r


@pytest.fixture
def services(repo):
    return Services(
        repo=repo,
        embedder=FakeEmbedder(),
        agent=FakeAgent(),
        find_location=lambda q: {"lat": 37.4979, "lon": 127.0276, "label": q},
        rag_min_score=0.5,
    )
