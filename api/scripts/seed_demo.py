"""기획서 시나리오용 데모 데이터를 DB에 넣습니다.

사용법:
    python -m api.scripts.seed_demo            # 데모 데이터가 없으면 넣습니다
    python -m api.scripts.seed_demo --reset    # 데모 데이터를 지우고 다시 넣습니다

넣는 데이터:
- 강아지 '콩이'(말티즈, 3살, 3.2kg)와 '초코'(푸들, 4.5kg)
- 콩이의 지난 이틀 구토 기록 2건
  (오늘 세 번째 구토를 입력하면 반복 규칙으로 응급도가 한 단계 올라갑니다)

병원은 넣지 않습니다. 실제 병원은 load_hospitals로 공공데이터를 넣습니다.
--reset은 이 스크립트가 넣은 데모 강아지(기록 포함)만 지웁니다.
같은 이름이라도 사용자가 직접 등록한 강아지는 지우지 않습니다.
"""

import argparse
import sys
from datetime import datetime, timedelta, timezone

from ..db import Repository
from ..models import DogIn, Record


def seed(repo: Repository, now: datetime | None = None) -> dict[str, int]:
    """데모 데이터를 넣고 넣은 개수를 돌려줍니다."""
    now = now or datetime.now(timezone.utc)
    kongi = repo.create_dog(DogIn(name="콩이", breed="말티즈", age_years=3, weight_kg=3.2), is_demo=True)
    repo.create_dog(DogIn(name="초코", breed="푸들", weight_kg=4.5), is_demo=True)

    vomit_logs = (
        (timedelta(days=2), "밥 먹고 나서 한 번 토했어요."),
        (timedelta(days=1), "아침에 또 노란 토를 했어요."),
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

    return {"dogs": 2, "records": len(vomit_logs)}


def reset_demo(conn) -> None:
    """데모 강아지만 지웁니다. 상담 기록은 강아지를 지울 때 함께 지워집니다."""
    conn.execute("DELETE FROM dogs WHERE is_demo")


def demo_exists(conn) -> bool:
    row = conn.execute("SELECT count(*) AS n FROM dogs WHERE is_demo").fetchone()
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
    except Exception:  # 오류 문장에 비밀번호 조각이 섞일 수 있어 그대로 보여 주지 않습니다.
        print("데이터베이스에 연결하지 못했습니다. PostgreSQL이 켜져 있는지, DATABASE_URL의 주소와 비밀번호가 맞는지 확인해 주세요.\n"
              "비밀번호에 @ : / 같은 특수문자가 있으면 URL 인코딩해야 합니다. (예: @ → %40)",
              file=sys.stderr)
        return 1
    repo.init_schema()

    if a.reset:
        reset_demo(repo.conn)
        print("기존 데모 데이터를 지웠습니다.")
    elif demo_exists(repo.conn):
        print("이미 데모 데이터가 있습니다. 다시 넣으려면 --reset을 붙여 주세요.", file=sys.stderr)
        return 1

    n = seed(repo)
    print(f"넣었습니다: 강아지 {n['dogs']}마리, 기록 {n['records']}건")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
