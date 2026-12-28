"""스크립트에서 DB에 붙을 때 쓰는 공용 함수입니다. 실패하면 알아보기 쉬운 안내를 보이고 끝냅니다."""

import sys

NO_URL = ("DATABASE_URL이 없습니다. .env에 DATABASE_URL을 적고 다시 실행해 주세요.\n"
          "예: DATABASE_URL=postgresql://postgres:비밀번호@localhost:5432/hospital_galkka")
CONNECT_FAIL = ("데이터베이스에 연결하지 못했습니다. PostgreSQL이 켜져 있는지, DATABASE_URL의 주소와 비밀번호가 맞는지 확인해 주세요.\n"
                "비밀번호에 @ : / 같은 특수문자가 있으면 URL 인코딩해야 합니다. (예: @ → %40)")


def open_repo():
    """PostgresRepository를 돌려줍니다. 주소가 없거나 연결에 실패하면 안내를 보이고 SystemExit(1)."""
    from ..config import get_settings
    from ..db import PostgresRepository

    url = get_settings().database_url
    if not url:
        print(NO_URL, file=sys.stderr)
        raise SystemExit(1)
    try:
        return PostgresRepository(url)
    except Exception:  # 오류 문장에 비밀번호 조각이 섞일 수 있어 그대로 보여 주지 않습니다.
        print(CONNECT_FAIL, file=sys.stderr)
        raise SystemExit(1)
