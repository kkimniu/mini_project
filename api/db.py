"""데이터베이스 접근 코드입니다.

- PostgresRepository: 실제 서비스용 (PostgreSQL + pgvector)
- MemoryRepository: 테스트와 DB 없이 화면만 확인할 때 쓰는 메모리 저장소
"""

import json
import math
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Protocol

from .models import ConsultOut, Conversation, Dog, DogIn, Hospital, Record, Source

TITLE_CHARS = 30  # 대화방 제목은 첫 질문의 앞부분입니다.


def conversation_title(message: str) -> str:
    one_line = " ".join(message.split())
    return one_line if len(one_line) <= TITLE_CHARS else one_line[:TITLE_CHARS] + "…"

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


class VetDoc(dict):
    """검색된 상담 자료 한 건: id, title, question, answer, source_name, source_url, score"""


class Repository(Protocol):
    def create_dog(self, dog: DogIn, is_demo: bool = False) -> Dog: ...
    def list_dogs(self) -> list[Dog]: ...
    def get_dog(self, dog_id: int) -> Dog | None: ...
    def save_record(self, record: Record) -> Record: ...
    def records_since(self, dog_id: int, since: datetime) -> list[Record]: ...
    def list_records(self, dog_id: int, limit: int = 50) -> list[Record]: ...
    def create_conversation(self, dog_id: int, title: str, now: datetime) -> Conversation: ...
    def get_conversation(self, conversation_id: int) -> Conversation | None: ...
    def list_conversations(self, dog_id: int) -> list[Conversation]: ...
    def add_turn(self, conversation_id: int, result: ConsultOut) -> None: ...
    def list_turns(self, conversation_id: int) -> list[ConsultOut]: ...
    def atomic(self): ...  # 안의 저장을 모두 하거나 하나도 하지 않습니다.
    def search_docs(self, embedding: list[float], k: int) -> list[VetDoc]: ...
    def add_doc(self, title: str, question: str | None, answer: str,
                source_name: str, source_url: str | None, embedding: list[float]) -> int: ...
    def nearby_hospitals(self, lat: float, lon: float, radius_km: float, limit: int) -> list[Hospital]: ...
    def add_hospital(self, name: str, address: str | None, phone: str | None,
                     lat: float, lon: float) -> int: ...


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


class MemoryRepository:
    @contextmanager
    def atomic(self):
        """메모리 저장소는 시험·DB 없이 켤 때만 씁니다. 되돌리기는 하지 않습니다."""
        yield

    def __init__(self) -> None:
        self.dogs: dict[int, Dog] = {}
        self.records: list[Record] = []
        self.docs: list[tuple[VetDoc, list[float]]] = []
        self.hospitals: list[dict] = []
        self.demo_dog_ids: set[int] = set()
        self.conversations: dict[int, Conversation] = {}
        self.turns: list[tuple[int, ConsultOut]] = []

    def create_dog(self, dog: DogIn, is_demo: bool = False) -> Dog:
        new = Dog(id=len(self.dogs) + 1, **dog.model_dump())
        self.dogs[new.id] = new
        if is_demo:
            self.demo_dog_ids.add(new.id)
        return new

    def list_dogs(self) -> list[Dog]:
        return list(self.dogs.values())

    def get_dog(self, dog_id: int) -> Dog | None:
        return self.dogs.get(dog_id)

    def save_record(self, record: Record) -> Record:
        saved = record.model_copy(update={"id": len(self.records) + 1})
        self.records.append(saved)
        return saved

    def records_since(self, dog_id: int, since: datetime) -> list[Record]:
        return sorted(
            (r for r in self.records if r.dog_id == dog_id and r.created_at >= since),
            key=lambda r: r.created_at,
        )

    def list_records(self, dog_id: int, limit: int = 50) -> list[Record]:
        mine = [r for r in self.records if r.dog_id == dog_id]
        return sorted(mine, key=lambda r: r.created_at, reverse=True)[:limit]

    def create_conversation(self, dog_id: int, title: str, now: datetime) -> Conversation:
        c = Conversation(id=len(self.conversations) + 1, dog_id=dog_id, title=title, created_at=now, updated_at=now)
        self.conversations[c.id] = c
        return c

    def get_conversation(self, conversation_id: int) -> Conversation | None:
        return self.conversations.get(conversation_id)

    def list_conversations(self, dog_id: int) -> list[Conversation]:
        mine = [c for c in self.conversations.values() if c.dog_id == dog_id]
        return sorted(mine, key=lambda c: (c.updated_at, c.id), reverse=True)

    def add_turn(self, conversation_id: int, result: ConsultOut) -> None:
        self.turns.append((conversation_id, result))
        c = self.conversations[conversation_id]
        self.conversations[conversation_id] = c.model_copy(update={"updated_at": max(c.updated_at, result.created_at)})

    def list_turns(self, conversation_id: int) -> list[ConsultOut]:
        return sorted((t for cid, t in self.turns if cid == conversation_id), key=lambda t: t.created_at)

    def search_docs(self, embedding: list[float], k: int) -> list[VetDoc]:
        scored = [VetDoc(doc, score=_cosine(embedding, emb)) for doc, emb in self.docs]
        return sorted(scored, key=lambda d: d["score"], reverse=True)[:k]

    def add_doc(self, title, question, answer, source_name, source_url, embedding) -> int:
        doc_id = len(self.docs) + 1
        self.docs.append((VetDoc(id=doc_id, title=title, question=question, answer=answer,
                                 source_name=source_name, source_url=source_url), embedding))
        return doc_id

    def nearby_hospitals(self, lat, lon, radius_km, limit) -> list[Hospital]:
        found = []
        for h in self.hospitals:
            d = haversine_km(lat, lon, h["lat"], h["lon"])
            if d <= radius_km:
                found.append(Hospital(distance_km=round(d, 2), **h))
        return sorted(found, key=lambda h: h.distance_km)[:limit]

    def add_hospital(self, name, address, phone, lat, lon) -> int:
        self.hospitals.append(dict(name=name, address=address, phone=phone, lat=lat, lon=lon))
        return len(self.hospitals)


class PostgresRepository:
    def __init__(self, database_url: str) -> None:
        self.database_url = database_url
        self._reconnect_lock = threading.Lock()
        self._local = threading.local()  # atomic() 안에서 이 스레드만 쓰는 연결
        self.conn = self._new_connection()

    def _new_connection(self):
        """새 연결을 만들고 pgvector 준비까지 끝낸 뒤 돌려줍니다."""
        import psycopg
        from pgvector.psycopg import register_vector
        from psycopg.rows import dict_row

        # 주소가 틀려 응답이 없을 때 오래 기다리지 않게 5초로 끊습니다.
        conn = psycopg.connect(self.database_url, autocommit=True, row_factory=dict_row, connect_timeout=5)
        try:
            conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
            register_vector(conn)
        except Exception:
            conn.close()  # 준비 중 오류가 나면 연결을 남기지 않습니다.
            raise
        return conn

    def _execute(self, query: str, params=None):
        """DB를 다시 켜서 연결이 끊겼으면 새로 연결하고 한 번 더 시도합니다.

        요청은 여러 스레드에서 동시에 옵니다. 새 연결은 준비를 다 끝낸 뒤에 바꿔 끼우고,
        여러 스레드가 동시에 끊긴 것을 알아도 한 번만 다시 연결합니다.
        """
        import psycopg

        if (own := getattr(self._local, "conn", None)) is not None:
            return own.execute(query, params)  # 트랜잭션 안에서는 다시 연결하지 않고 오류를 그대로 냅니다.
        conn = self.conn
        try:
            return conn.execute(query, params)
        except psycopg.OperationalError:
            if not (conn.closed or conn.broken):
                raise
            with self._reconnect_lock:
                if self.conn is conn:  # 다른 스레드가 이미 바꿨으면 그 연결을 씁니다.
                    self.conn = self._new_connection()  # DB가 아직 꺼져 있으면 여기서 오류가 납니다.
                    conn.close()
            return self.conn.execute(query, params)

    @contextmanager
    def atomic(self):
        """안의 저장을 모두 하거나, 중간에 오류가 나면 하나도 하지 않습니다.

        여러 요청이 같은 연결을 나눠 쓰므로, 그 연결에서 트랜잭션을 열면 다른 요청의 저장까지 묶입니다.
        그래서 이 스레드만 쓰는 연결을 잠깐 새로 열어 씁니다.
        """
        conn = self._new_connection()
        self._local.conn = conn
        try:
            with conn.transaction():
                yield
        finally:
            self._local.conn = None
            conn.close()

    def init_schema(self) -> None:
        """표를 만들고 옛 기록을 대화방으로 옮깁니다.

        서버와 스크립트가 동시에 켜져도 한 곳씩 차례로 하게 잠급니다. (동시에 하면 교착이나 대화방 중복이 생김)
        """
        self._execute("SELECT 1")  # 끊긴 연결이면 여기서 다시 연결합니다.
        with self.conn.transaction():
            self.conn.execute("SELECT pg_advisory_xact_lock(hashtext('hospital_galkka_init_schema'))")
            self.conn.execute(SCHEMA_PATH.read_text(encoding="utf-8"))
            self._move_old_records_to_conversations()

    def _move_old_records_to_conversations(self) -> None:
        """대화방이 생기기 전의 증상 기록을 기록 1건 = 대화방 1개로 옮깁니다. (이미 옮긴 기록은 건너뜀)"""
        rows = self.conn.execute("SELECT * FROM consultations WHERE conversation_id IS NULL ORDER BY id").fetchall()
        for row in rows:
            record = self._record(row)
            conv = self.create_conversation(record.dog_id, conversation_title(record.message), record.created_at)
            self.conn.execute("UPDATE consultations SET conversation_id = %s WHERE id = %s", (conv.id, record.id))
            self.add_turn(conv.id, ConsultOut(**record.model_dump() | {"conversation_id": conv.id}))

    # 강아지 프로필
    def create_dog(self, dog: DogIn, is_demo: bool = False) -> Dog:
        d = dog.model_dump()
        row = self._execute(
            """INSERT INTO dogs (name, breed, age_years, weight_kg, sex, neutered, conditions, is_demo)
               VALUES (%(name)s, %(breed)s, %(age_years)s, %(weight_kg)s, %(sex)s,
                       %(neutered)s, %(conditions)s, %(is_demo)s) RETURNING id""",
            {**d, "is_demo": is_demo},
        ).fetchone()
        return Dog(id=row["id"], **d)

    def _dog(self, row: dict) -> Dog:
        return Dog(**{k: row[k] for k in Dog.model_fields})

    def list_dogs(self) -> list[Dog]:
        return [self._dog(r) for r in self._execute("SELECT * FROM dogs ORDER BY id")]

    def get_dog(self, dog_id: int) -> Dog | None:
        row = self._execute("SELECT * FROM dogs WHERE id = %s", (dog_id,)).fetchone()
        return self._dog(row) if row else None

    # 상담 이력
    def save_record(self, record: Record) -> Record:
        r = record.model_dump(mode="json")
        row = self._execute(
            """INSERT INTO consultations
                 (dog_id, created_at, message, symptoms, level, answer, reasons, sources, hospitals, rule,
                  conversation_id)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (record.dog_id, record.created_at, record.message, record.symptoms, record.level,
             record.answer, json.dumps(r["reasons"], ensure_ascii=False),
             json.dumps(r["sources"], ensure_ascii=False),
             json.dumps(r["hospitals"], ensure_ascii=False), record.rule, record.conversation_id),
        ).fetchone()
        return record.model_copy(update={"id": row["id"]})

    def _record(self, row: dict) -> Record:
        return Record(
            id=row["id"], dog_id=row["dog_id"], created_at=row["created_at"],
            message=row["message"], symptoms=list(row["symptoms"]), level=row["level"],
            answer=row["answer"], reasons=row["reasons"],
            sources=[Source(**s) for s in row["sources"]],
            hospitals=[Hospital(**h) for h in row["hospitals"]], rule=row["rule"],
            conversation_id=row.get("conversation_id"),
        )

    def records_since(self, dog_id: int, since: datetime) -> list[Record]:
        rows = self._execute(
            "SELECT * FROM consultations WHERE dog_id = %s AND created_at >= %s ORDER BY created_at",
            (dog_id, since),
        )
        return [self._record(r) for r in rows]

    def list_records(self, dog_id: int, limit: int = 50) -> list[Record]:
        rows = self._execute(
            "SELECT * FROM consultations WHERE dog_id = %s ORDER BY created_at DESC LIMIT %s",
            (dog_id, limit),
        )
        return [self._record(r) for r in rows]

    # 대화방
    def create_conversation(self, dog_id: int, title: str, now: datetime) -> Conversation:
        row = self._execute(
            "INSERT INTO conversations (dog_id, title, created_at, updated_at) VALUES (%s, %s, %s, %s) RETURNING *",
            (dog_id, title, now, now)).fetchone()
        return Conversation(**row)

    def get_conversation(self, conversation_id: int) -> Conversation | None:
        row = self._execute("SELECT * FROM conversations WHERE id = %s", (conversation_id,)).fetchone()
        return Conversation(**row) if row else None

    def list_conversations(self, dog_id: int) -> list[Conversation]:
        rows = self._execute("SELECT * FROM conversations WHERE dog_id = %s ORDER BY updated_at DESC, id DESC",
                             (dog_id,))
        return [Conversation(**r) for r in rows]

    def add_turn(self, conversation_id: int, result: ConsultOut) -> None:
        self._execute(
            "INSERT INTO chat_turns (conversation_id, created_at, result) VALUES (%s, %s, %s)",
            (conversation_id, result.created_at, json.dumps(result.model_dump(mode="json"), ensure_ascii=False)))
        self._execute("UPDATE conversations SET updated_at = GREATEST(updated_at, %s) WHERE id = %s",
                      (result.created_at, conversation_id))

    def list_turns(self, conversation_id: int) -> list[ConsultOut]:
        rows = self._execute("SELECT result FROM chat_turns WHERE conversation_id = %s ORDER BY created_at, id",
                             (conversation_id,))
        return [ConsultOut(**r["result"]) for r in rows]

    # RAG 자료
    def search_docs(self, embedding: list[float], k: int) -> list[VetDoc]:
        import numpy as np

        rows = self._execute(
            """SELECT id, title, question, answer, source_name, source_url,
                      1 - (embedding <=> %s) AS score
               FROM vet_docs ORDER BY embedding <=> %s LIMIT %s""",
            (np.array(embedding), np.array(embedding), k),
        )
        return [VetDoc(r) for r in rows]

    def add_doc(self, title, question, answer, source_name, source_url, embedding) -> int:
        import numpy as np

        row = self._execute(
            """INSERT INTO vet_docs (title, question, answer, source_name, source_url, embedding)
               VALUES (%s, %s, %s, %s, %s, %s) RETURNING id""",
            (title, question, answer, source_name, source_url, np.array(embedding)),
        ).fetchone()
        return row["id"]

    # 동물병원
    def nearby_hospitals(self, lat, lon, radius_km, limit) -> list[Hospital]:
        # 위도 1도 ≈ 111km. 사각형으로 먼저 좁힌 뒤 정확한 거리로 정렬합니다.
        dlat = radius_km / 111.0
        dlon = radius_km / (111.0 * max(math.cos(math.radians(lat)), 0.01))
        rows = self._execute(
            """SELECT name, address, phone, lat, lon FROM hospitals
               WHERE lat BETWEEN %s AND %s AND lon BETWEEN %s AND %s""",
            (lat - dlat, lat + dlat, lon - dlon, lon + dlon),
        )
        found = []
        for r in rows:
            d = haversine_km(lat, lon, r["lat"], r["lon"])
            if d <= radius_km:
                found.append(Hospital(distance_km=round(d, 2), **r))
        return sorted(found, key=lambda h: h.distance_km)[:limit]

    def add_hospital(self, name, address, phone, lat, lon) -> int:
        row = self._execute(
            "INSERT INTO hospitals (name, address, phone, lat, lon) VALUES (%s, %s, %s, %s, %s) RETURNING id",
            (name, address, phone, lat, lon),
        ).fetchone()
        return row["id"]
