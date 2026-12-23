"""PostgreSQL + pgvector 통합 테스트.

TEST_DATABASE_URL이 있을 때만 돕니다. 테스트마다 테이블을 비우고 시작합니다.
반드시 테스트 전용 DB를 쓰세요. 예:
    TEST_DATABASE_URL=postgresql://postgres:postgres@localhost:5432/sub3_test pytest tests/test_postgres.py
"""

import os
from datetime import datetime, timedelta, timezone

import pytest

from api.db import PostgresRepository
from api.models import ConsultIn, DogIn, Hospital, Record, Source
from api.pipeline import Services, consult
from tests.conftest import FakeAgent, FakeEmbedder

URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL이 없어 건너뜁니다.")

NOW = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)


def unit_vec(i: int) -> list[float]:
    """i번째 칸만 1인 1024차원 벡터."""
    v = [0.0] * 1024
    v[i] = 1.0
    return v


@pytest.fixture
def repo():
    r = PostgresRepository(URL)
    r.init_schema()
    r.conn.execute("TRUNCATE consultations, dogs, vet_docs, hospitals RESTART IDENTITY CASCADE")
    yield r
    r.conn.close()


def make_record(dog_id, when, **kw) -> Record:
    base = dict(dog_id=dog_id, created_at=when, message="토했어요", symptoms=["구토"],
                level="관찰", answer="답", reasons=["이유"])
    return Record(**{**base, **kw})


def test_dog_roundtrip(repo):
    dog = repo.create_dog(DogIn(name="콩이", breed="말티즈", age_years=3, weight_kg=3.2,
                                sex="수컷", neutered=True, conditions="슬개골"))
    assert dog.id == 1
    assert repo.get_dog(1) == dog
    assert repo.get_dog(99) is None
    repo.create_dog(DogIn(name="초코"))
    assert [d.name for d in repo.list_dogs()] == ["콩이", "초코"]


def test_record_roundtrip_keeps_json_fields(repo):
    repo.create_dog(DogIn(name="콩이"))
    rec = make_record(
        1, NOW, rule="초콜릿 섭취", level="응급",
        sources=[Source(title="자료", url="https://example.org", snippet="요약")],
        hospitals=[Hospital(name="가까운병원", address="서울", phone=None, lat=37.5, lon=127.0, distance_km=0.4)],
    )
    saved = repo.save_record(rec)
    assert saved.id == 1
    [got] = repo.list_records(1)
    assert got == saved
    assert got.sources[0].title == "자료" and got.hospitals[0].distance_km == 0.4
    assert got.reasons == ["이유"] and got.symptoms == ["구토"]


def test_records_since_and_list_order(repo):
    repo.create_dog(DogIn(name="콩이"))
    repo.create_dog(DogIn(name="초코"))
    for days in (5, 2, 1):
        repo.save_record(make_record(1, NOW - timedelta(days=days), message=f"{days}일 전"))
    repo.save_record(make_record(2, NOW - timedelta(days=1), message="다른 강아지"))

    since = repo.records_since(1, NOW - timedelta(days=3))
    assert [r.message for r in since] == ["2일 전", "1일 전"]  # 오래된 순, 다른 강아지 제외
    assert [r.message for r in repo.list_records(1)] == ["1일 전", "2일 전", "5일 전"]  # 최신 순
    assert len(repo.list_records(1, limit=2)) == 2


def test_search_docs_orders_by_cosine_similarity(repo):
    near = repo.add_doc("가까운 자료", "q", "a", "AI Hub", "https://example.org", unit_vec(0))
    far = repo.add_doc("먼 자료", None, "a", "AI Hub", None, unit_vec(1))
    query = [0.0] * 1024
    query[0], query[1] = 0.9, 0.1
    docs = repo.search_docs(query, 2)
    assert [d["id"] for d in docs] == [near, far]
    assert docs[0]["score"] > 0.99 and docs[1]["score"] < 0.2
    assert docs[0]["source_url"] == "https://example.org" and docs[1]["source_url"] is None
    assert len(repo.search_docs(query, 1)) == 1


def test_nearby_hospitals_sorted_and_limited(repo):
    repo.add_hospital("가까운동물병원", "서울 강남구", "02-000-0000", 37.5000, 127.0360)
    repo.add_hospital("조금먼동물병원", None, None, 37.5300, 127.0276)
    repo.add_hospital("부산동물병원", "부산", None, 35.1, 129.0)  # 반경 밖
    found = repo.nearby_hospitals(37.4979, 127.0276, 5.0, 5)
    assert [h.name for h in found] == ["가까운동물병원", "조금먼동물병원"]
    assert found[0].distance_km < found[1].distance_km <= 5.0
    assert [h.name for h in repo.nearby_hospitals(37.4979, 127.0276, 5.0, 1)] == ["가까운동물병원"]
    assert repo.nearby_hospitals(37.4979, 127.0276, 0.1, 5) == []


def test_consult_repeat_rule_with_real_db(repo):
    """같은 증상 3번이면 응급도가 오르고, 기록이 DB에 남습니다."""
    repo.create_dog(DogIn(name="콩이", breed="말티즈", age_years=3, weight_kg=3.2))
    repo.add_hospital("가까운동물병원", "서울 강남구", "02-000-0000", 37.5000, 127.0360)
    s = Services(repo=repo, embedder=FakeEmbedder(), agent=FakeAgent(),
                 find_location=lambda q: {"lat": 37.4979, "lon": 127.0276, "label": q}, rag_min_score=0.5)

    for days in (2, 1):
        first = consult(ConsultIn(dog_id=1, message="토를 했어요"), s, NOW - timedelta(days=days))
        assert first.level == "관찰"
    out = consult(ConsultIn(dog_id=1, message="또 토했어요", location="강남역"), s, NOW)

    assert out.level == "주의"
    assert any("최근 3일 동안 구토 3번" in r for r in out.reasons)
    assert [h.name for h in out.hospitals] == ["가까운동물병원"]
    assert len(repo.list_records(1)) == 3
    assert repo.list_records(1)[0].level == "주의"


def test_reconnects_after_connection_is_killed(repo):
    """DB를 다시 켠 것처럼 서버 쪽에서 연결을 끊어도, 다음 요청에서 새로 연결합니다."""
    import psycopg

    repo.create_dog(DogIn(name="콩이"))
    pid = repo.conn.info.backend_pid
    with psycopg.connect(URL, autocommit=True) as admin:
        admin.execute("SELECT pg_terminate_backend(%s)", (pid,))
    assert [d.name for d in repo.list_dogs()] == ["콩이"]
    assert repo.conn.info.backend_pid != pid


def test_seed_reset_keeps_users_dog_with_same_name(repo):
    from api.scripts import seed_demo

    mine = repo.create_dog(DogIn(name="초코", breed="진돗개"))
    repo.save_record(make_record(mine.id, NOW))
    assert not seed_demo.demo_exists(repo.conn)
    seed_demo.seed(repo, NOW)
    assert seed_demo.demo_exists(repo.conn)
    seed_demo.reset_demo(repo.conn)
    assert [(d.name, d.breed) for d in repo.list_dogs()] == [("초코", "진돗개")]
    assert len(repo.list_records(mine.id)) == 1


def test_text_with_nul_is_saved(repo):
    from api.models import ConsultIn as CI

    repo.create_dog(DogIn(name="보\u0000리"))
    s = Services(repo=repo, embedder=FakeEmbedder(), agent=FakeAgent(),
                 find_location=None, rag_min_score=0.5)
    out = consult(CI(dog_id=1, message="포도를 먹었어요\u0000"), s, NOW)
    assert out.level == "응급" and len(repo.list_records(1)) == 1


def test_load_hospitals_twice_does_not_duplicate(repo, tmp_path):
    import subprocess
    import sys

    csv_path = tmp_path / "h.csv"
    csv_path.write_text(
        "사업장명,도로명주소,지번주소,전화번호,영업상태명,좌표정보(X),좌표정보(Y)\n"
        "가나동물병원,서울 강남구 1,,02-1,영업/정상,127.0276,37.4979\n"
        ",서울 강남구 2,,02-2,영업/정상,127.0277,37.4980\n"
        "다라동물병원,서울 강남구 3,,02-3,폐업,127.0278,37.4981\n",
        encoding="utf-8",
    )
    env = {**os.environ, "DATABASE_URL": URL}
    root = os.path.dirname(os.path.dirname(__file__))
    for _ in range(2):
        out = subprocess.run([sys.executable, "-m", "api.scripts.load_hospitals", str(csv_path),
                              "--encoding", "utf-8", "--crs", "EPSG:4326"],
                             env=env, cwd=root, capture_output=True, text=True)
        assert out.returncode == 0, out.stderr
        assert "넣음 1곳, 건너뜀 2곳" in out.stdout
    assert [h.name for h in repo.nearby_hospitals(37.4979, 127.0276, 3, 10)] == ["가나동물병원"]


def test_concurrent_requests_right_after_reconnect(repo):
    """DB가 다시 켜진 순간 요청이 겹쳐도, 모두 성공하고 기록이 실제로 저장됩니다."""
    import threading

    import psycopg

    dog = repo.create_dog(DogIn(name="콩이"))
    repo.add_doc("t", "q", "a", "s", None, unit_vec(0))
    errors = []

    def hit(i, n):
        try:
            if i == 0:
                repo.save_record(make_record(dog.id, NOW, message=f"r{n}"))
            elif i == 1:
                repo.get_dog(dog.id)
            else:
                repo.search_docs(unit_vec(0), 1)
        except Exception as e:
            errors.append(type(e).__name__)

    with psycopg.connect(URL, autocommit=True) as admin:
        for n in range(10):
            admin.execute("SELECT pg_terminate_backend(%s)", (repo.conn.info.backend_pid,))
            ts = [threading.Thread(target=hit, args=(i, n)) for i in range(3)]
            [t.start() for t in ts]
            [t.join() for t in ts]
            assert repo.conn.info.transaction_status == psycopg.pq.TransactionStatus.IDLE
        saved = admin.execute("SELECT count(*) FROM consultations").fetchone()[0]
    assert errors == [] and saved == 10
    assert repo.search_docs(unit_vec(0), 1)


def test_conversation_flow_with_real_db(repo):
    """대화방 만들기 → 이어서 상담 → 목록·내용 불러오기 (실제 DB)."""
    repo.create_dog(DogIn(name="콩이"))
    s = Services(repo=repo, embedder=FakeEmbedder(), agent=FakeAgent())
    first = consult(ConsultIn(dog_id=1, message="노란 토를 했어요"), s, NOW)
    second = consult(ConsultIn(dog_id=1, message="그럼 밥은 언제 줘요?", conversation_id=first.conversation_id),
                     s, NOW + timedelta(minutes=5))
    assert second.conversation_id == first.conversation_id
    assert "보호자: 노란 토를 했어요" in s.agent.calls[-1]
    convs = repo.list_conversations(1)
    assert len(convs) == 1 and convs[0].title == "노란 토를 했어요"
    assert convs[0].updated_at == NOW + timedelta(minutes=5)
    turns = repo.list_turns(first.conversation_id)
    assert [t.message for t in turns] == ["노란 토를 했어요", "그럼 밥은 언제 줘요?"]
    assert turns[0].disclaimer and turns[0].conversation_id == first.conversation_id
    assert all(r.conversation_id == first.conversation_id for r in repo.list_records(1))


def test_old_records_move_to_conversations_once(repo):
    """대화방이 생기기 전의 기록은 init_schema가 기록 1건 = 대화방 1개로 옮깁니다. 두 번 해도 늘지 않습니다."""
    dog = repo.create_dog(DogIn(name="콩이"))
    for i in range(2):
        repo.save_record(make_record(dog.id, NOW - timedelta(days=i), message=f"예전 기록 {i}"))
    repo.init_schema()
    repo.init_schema()
    convs = repo.list_conversations(dog.id)
    assert sorted(c.title for c in convs) == ["예전 기록 0", "예전 기록 1"]
    assert all(r.conversation_id for r in repo.list_records(dog.id))
    assert [t.message for t in repo.list_turns(convs[0].id)] == ["예전 기록 0"]


def test_deleting_dog_removes_its_conversations(repo):
    dog = repo.create_dog(DogIn(name="콩이"))
    s = Services(repo=repo, embedder=FakeEmbedder(), agent=FakeAgent())
    out = consult(ConsultIn(dog_id=dog.id, message="노란 토를 했어요"), s, NOW)
    repo.conn.execute("DELETE FROM dogs WHERE id = %s", (dog.id,))
    assert repo.get_conversation(out.conversation_id) is None
    assert repo.list_turns(out.conversation_id) == []


def test_backfill_runs_once_when_two_start_together(repo):
    """서버와 스크립트가 동시에 init_schema를 불러도 옛 기록의 대화방은 한 벌만 생깁니다. (8차 점검)"""
    import threading

    dog = repo.create_dog(DogIn(name="콩이"))
    for i in range(30):
        repo.save_record(make_record(dog.id, NOW - timedelta(minutes=i), message=f"옛 기록 {i}"))
    others = [PostgresRepository(URL) for _ in range(3)]
    threads = [threading.Thread(target=o.init_schema) for o in others]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    for o in others:
        o.conn.close()
    assert len(repo.list_conversations(dog.id)) == 30
    n = repo.conn.execute("SELECT count(*) AS n FROM chat_turns").fetchone()["n"]
    assert n == 30


def test_failed_save_leaves_nothing(repo, monkeypatch):
    """대화 저장이 실패하면 대화방과 기록도 남지 않습니다. 다시 시도해도 반복 규칙에 세지 않습니다. (12차 점검)"""
    import psycopg
    repo.create_dog(DogIn(name="콩이"))
    s = Services(repo=repo, embedder=FakeEmbedder(), agent=FakeAgent())
    real_add_turn = repo.add_turn

    def broken(*a, **kw):
        raise psycopg.OperationalError("저장 실패 흉내")

    monkeypatch.setattr(repo, "add_turn", broken)
    for i in range(3):
        with pytest.raises(psycopg.OperationalError):
            consult(ConsultIn(dog_id=1, message="아침에 토했어요"), s, NOW + timedelta(minutes=i))
    assert repo.list_records(1) == [] and repo.list_conversations(1) == []
    monkeypatch.setattr(repo, "add_turn", real_add_turn)
    out = consult(ConsultIn(dog_id=1, message="아침에 토했어요"), s, NOW + timedelta(minutes=5))
    assert out.level == "관찰" and len(repo.list_records(1)) == 1 and len(repo.list_turns(out.conversation_id)) == 1


def test_atomic_does_not_take_other_threads_writes(repo):
    """한 요청의 저장이 실패해 되돌려도, 그동안 다른 요청이 저장한 것은 남습니다."""
    import threading
    repo.create_dog(DogIn(name="콩이"))
    inside, done = threading.Event(), threading.Event()

    def failing_save():
        try:
            with repo.atomic():
                repo.create_conversation(1, "실패할 방", NOW)
                inside.set()
                done.wait(5)
                raise RuntimeError("되돌리기")
        except RuntimeError:
            pass

    t = threading.Thread(target=failing_save)
    t.start()
    inside.wait(5)
    repo.create_conversation(1, "다른 요청의 방", NOW)  # 같은 시간에 다른 스레드에서 저장
    done.set()
    t.join()
    assert [c.title for c in repo.list_conversations(1)] == ["다른 요청의 방"]


def test_failed_setup_closes_connection(monkeypatch):
    """연결 뒤 준비 단계에서 오류가 나면 연결을 닫습니다. (13차 점검)"""
    import psycopg
    import pgvector.psycopg
    made = []
    real_connect = psycopg.connect

    def connect(*a, **kw):
        made.append(real_connect(*a, **kw))
        return made[-1]

    def broken(conn):
        raise RuntimeError("준비 실패 흉내")

    monkeypatch.setattr(psycopg, "connect", connect)
    monkeypatch.setattr(pgvector.psycopg, "register_vector", broken)
    with pytest.raises(RuntimeError):
        PostgresRepository(URL)
    assert len(made) == 1 and made[0].closed
