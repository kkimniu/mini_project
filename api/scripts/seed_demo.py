"""기획서 시나리오용 데모 데이터를 DB에 넣습니다.

사용법:
    python -m api.scripts.seed_demo            # 데모 데이터가 없으면 넣습니다
    python -m api.scripts.seed_demo --reset    # 데모 데이터를 지우고 다시 넣습니다

넣는 데이터:
- 강아지 '콩이'(말티즈, 3살, 3.2kg)와 '초코'(4.5kg)
- 콩이의 지난 이틀 구토 기록 2건
  (오늘 세 번째 구토를 입력하면 반복 규칙으로 '주의'가 됩니다)
- 서울 강남역 근처 데모 동물병원 5곳 (가짜 이름, 전화번호 없음)

--reset은 이름이 '콩이'·'초코'인 강아지(기록 포함)와
이름이 '데모동물병원'으로 시작하는 병원만 지웁니다.
"""

import argparse
import sys
from datetime import datetime, timedelta, timezone

from ..db import Repository
from ..models import DogIn, Record

DEMO_DOG_NAMES = ("콩이", "초코")
DEMO_HOSPITAL_PREFIX = "데모동물병원"

# 강남역 근처 좌표를 조금씩 다르게 잡은 가짜 병원입니다. 실제 병원이 아닙니다.
DEMO_HOSPITAL_POINTS = (
    (37.4985, 127.0280),
    (37.4962, 127.0261),
    (37.5004, 127.0301),
    (37.4950, 127.0320),
    (37.5030, 127.0250),
)


def seed(repo: Repository, now: datetime | None = None) -> dict[str, int]:
    """데모 데이터를 넣고 넣은 개수를 돌려줍니다."""
    now = now or datetime.now(timezone.utc)
    kongi = repo.create_dog(DogIn(name="콩이", breed="말티즈", age_years=3, weight_kg=3.2))
    repo.create_dog(DogIn(name="초코", weight_kg=4.5))

    vomit_logs = (
        (timedelta(days=2), "어제부터 밥 먹고 나서 한 번 토했어요."),
        (timedelta(days=1), "오늘 아침에도 노란 토를 했어요."),
    )
    for ago, message in vomit_logs:
        repo.save_record(Record(
            dog_id=kongi.id,
            created_at=now - ago,
            message=message,
            symptoms=["구토"],
            level="관찰",
            answer="한 번뿐이고 기운이 있다면 집에서 지켜봐 주세요.",
            reasons=["데모 기록입니다."],
        ))

    for i, (lat, lon) in enumerate(DEMO_HOSPITAL_POINTS, start=1):
        repo.add_hospital(f"{DEMO_HOSPITAL_PREFIX}{i}", "서울 강남역 근처(데모 주소)", None, lat, lon)

    return {"dogs": 2, "records": len(vomit_logs), "hospitals": len(DEMO_HOSPITAL_POINTS)}


def reset_demo(conn) -> None:
    """데모 데이터만 지웁니다. 상담 기록은 강아지를 지울 때 함께 지워집니다."""
    conn.execute("DELETE FROM dogs WHERE name = ANY(%s)", (list(DEMO_DOG_NAMES),))
    conn.execute("DELETE FROM hospitals WHERE name LIKE %s", (DEMO_HOSPITAL_PREFIX + "%",))


def demo_exists(conn) -> bool:
    row = conn.execute(
        """SELECT (SELECT count(*) FROM dogs WHERE name = ANY(%s))
                + (SELECT count(*) FROM hospitals WHERE name LIKE %s) AS n""",
        (list(DEMO_DOG_NAMES), DEMO_HOSPITAL_PREFIX + "%"),
    ).fetchone()
    return row["n"] > 0


def main() -> int:
    p = argparse.ArgumentParser(description="데모 데이터를 DB에 넣습니다.")
    p.add_argument("--reset", action="store_true", help="데모 데이터를 지우고 다시 넣습니다")
    a = p.parse_args()

    from ..config import get_settings

    url = get_settings().database_url
    if not url:
        print("DATABASE_URL이 없습니다. .env에 DATABASE_URL을 적고 다시 실행해 주세요.\n"
              "예: DATABASE_URL=postgresql://postgres:비밀번호@localhost:5432/hospital_galkka",
              file=sys.stderr)
        return 1

    from ..db import PostgresRepository

    try:
        repo = PostgresRepository(url)
    except Exception as e:  # 연결 실패 원인을 짧게 알려 줍니다.
        print(f"데이터베이스에 연결하지 못했습니다: {e}", file=sys.stderr)
        return 1
    repo.init_schema()

    if a.reset:
        reset_demo(repo.conn)
        print("기존 데모 데이터를 지웠습니다.")
    elif demo_exists(repo.conn):
        print("이미 데모 데이터가 있습니다. 다시 넣으려면 --reset을 붙여 주세요.", file=sys.stderr)
        return 1

    n = seed(repo)
    print(f"넣었습니다: 강아지 {n['dogs']}마리, 기록 {n['records']}건, 데모 병원 {n['hospitals']}곳")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
