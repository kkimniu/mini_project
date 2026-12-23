"""AI Hub '반려견 성장 및 질병 관련 말뭉치'를 RAG용으로 DB에 넣습니다.

사용법 (프로젝트 폴더에서):
    python -m api.scripts.ingest_aihub api/data/aihub_qa --keywords "" --limit 30000

- AI Hub에서 승인받아 내려받은 JSON 파일이 있는 폴더를 넘깁니다.
- 처음에는 데모 시나리오(구토, 이물·중독)에 관련된 자료만 넣습니다 (--keywords).
- 파일 구조가 다르면 --question-keys / --answer-keys로 키 이름을 바꿉니다.
"""

import argparse
import json
import time
from pathlib import Path

from ..config import get_settings
from ..db import PostgresRepository
from ..rag import BGEM3Embedder

SOURCE_NAME = "AI Hub 반려견 성장 및 질병 관련 말뭉치"
SOURCE_URL = "https://www.aihub.or.kr/aihubdata/data/view.do?dataSetSn=71879"
DEFAULT_KEYWORDS = "구토,토를,토했,토해,설사,이물,삼켰,중독,먹었"


def iter_items(path: Path):
    """JSON 파일 하나에서 대화 항목들을 꺼냅니다. 리스트나 {'data': [...]} 모두 받습니다."""
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(data, dict):
        data = data.get("data") or data.get("items") or [data]
    if not isinstance(data, list):  # 숫자·null 같은 파일
        return
    yield from (d for d in data if isinstance(d, dict))


def pick(item: dict, keys: list[str]) -> str | None:
    """키를 차례로 찾습니다. 'qa.input'처럼 점으로 안쪽 키를 가리킬 수 있습니다."""
    for k in keys:
        v = item
        for part in k.split("."):
            v = v.get(part) if isinstance(v, dict) else None
        if isinstance(v, str):
            v = v.replace("\x00", "").strip()  # NUL 문자는 DB에 넣을 수 없습니다.
            if v:
                return v
    return None


def positive_int(text: str) -> int:
    n = int(text)
    if n < 1:
        raise argparse.ArgumentTypeError("1 이상이어야 합니다.")
    return n


def collect_pairs(folder: Path, q_keys: list[str], a_keys: list[str], keywords: list[str],
                  limit: int, existing: set[str]) -> dict:
    """넣을 (질문, 답) 목록을 모읍니다. 읽지 못하는 파일은 건너뛰고 개수를 셉니다."""
    pairs, seen = [], set()
    counts = {"existing": 0, "duplicate": 0, "bad_files": 0}
    for f in sorted(folder.rglob("*.json")):
        if len(pairs) >= limit:
            break
        try:
            items = list(iter_items(f))
        except (ValueError, UnicodeDecodeError, OSError):  # 빈 파일, 깨진 JSON, 다른 인코딩
            counts["bad_files"] += 1
            continue
        for item in items:
            q, ans = pick(item, q_keys), pick(item, a_keys)
            if not q or not ans:
                continue
            if keywords and not any(k in q for k in keywords):
                continue
            if q in existing:
                counts["existing"] += 1
                continue
            if q in seen:
                counts["duplicate"] += 1
                continue
            seen.add(q)
            pairs.append((q, ans))
            if len(pairs) >= limit:
                break
    return {"pairs": pairs, **counts}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("--limit", type=positive_int, default=3000)
    p.add_argument("--keywords", default=DEFAULT_KEYWORDS, help="쉼표로 구분. 빈 문자열이면 전부")
    # 실제 AI Hub 파일 구조: {"meta": {...}, "qa": {"instruction", "input", "output"}}
    # instruction은 AI에게 준 지시문이라 질문으로 쓰지 않습니다.
    p.add_argument("--question-keys", default="qa.input,input,question")
    p.add_argument("--answer-keys", default="qa.output,output,answer")
    p.add_argument("--batch", type=positive_int, default=32)
    a = p.parse_args()

    keywords = [k for k in a.keywords.split(",") if k]
    q_keys, a_keys = a.question_keys.split(","), a.answer_keys.split(",")

    st = get_settings()
    repo = PostgresRepository(st.database_url)
    repo.init_schema()
    # 이미 넣은 질문은 건너뜁니다. 중간에 멈춰도 다시 실행하면 이어서 넣고, 중복도 생기지 않습니다.
    existing = {r["question"] for r in repo.conn.execute(
        "SELECT question FROM vet_docs WHERE source_name = %s", (SOURCE_NAME,))}

    got = collect_pairs(a.folder, q_keys, a_keys, keywords, a.limit, existing)
    pairs = got["pairs"]
    print(f"넣을 자료: {len(pairs)}건 (이미 있어서 건너뜀 {got['existing']}건, "
          f"같은 질문이 겹쳐 건너뜀 {got['duplicate']}건)")
    if got["bad_files"]:
        print(f"읽지 못한 파일 {got['bad_files']}개는 건너뛰었습니다.")
    if not pairs:
        print("새로 넣을 자료가 없습니다. 폴더 경로와 --question-keys / --answer-keys를 확인해 주세요.")
        return

    embedder = BGEM3Embedder(st.embedding_model)
    for i in range(0, len(pairs), a.batch):
        chunk = pairs[i:i + a.batch]
        t0 = time.time()
        # 질문과 답을 함께 임베딩해야 증상 문장으로 검색이 잘 됩니다.
        vectors = embedder.embed([f"질문: {q}\n답변: {ans}" for q, ans in chunk])
        t1 = time.time()
        for (q, ans), v in zip(chunk, vectors):
            repo.add_doc(q[:60], q, ans, SOURCE_NAME, SOURCE_URL, v)
        print(f"{min(i + a.batch, len(pairs))}/{len(pairs)} (임베딩 {t1 - t0:.1f}초, 저장 {time.time() - t1:.1f}초)")
    print("완료")


if __name__ == "__main__":
    main()
