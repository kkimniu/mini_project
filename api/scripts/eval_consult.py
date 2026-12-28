"""시험 질문 모음(eval/cases.csv)으로 실제 상담을 돌려 응급도가 기대 범위 안인지 확인합니다.

사용법 (프로젝트 폴더에서, 서버와 같은 .env 사용):
    python -m api.scripts.eval_consult
    python -m api.scripts.eval_consult --ids 6,9,15    # 일부만

- 실제 Claude API를 부르므로 비용이 듭니다. (Haiku 기준 18개에 수십 원 정도)
- 질문마다 임시 강아지를 새로 만들어 반복 규칙이 섞이지 않게 하고, 끝나면 지웁니다.
- 기대 범위(min_level~max_level)는 개발자가 정한 값입니다. 수의사 검수를 받지 않았습니다.
- 결과는 eval/results/에 CSV로 저장합니다. (깃허브에 올리지 않음)
"""

import argparse
import csv
import time
from datetime import datetime
from pathlib import Path

from ..models import ConsultIn, DogIn
from ..pipeline import consult
from ..rules import LEVELS

CASES = Path("eval/cases.csv")
RESULTS = Path("eval/results")

DOGS = {
    "small": DogIn(name="시험견-소형", breed="말티즈", age_years=3, weight_kg=3.2),
    "senior": DogIn(name="시험견-노령", breed="시추", age_years=13, weight_kg=6.5, conditions="심장병"),
}


def load_cases(path: Path, ids: set[str]) -> list[dict]:
    """시험 질문을 읽습니다. 엑셀에서 저장한 UTF-8(BOM) 파일도 읽습니다."""
    with path.open(encoding="utf-8-sig", newline="") as f:
        return [c for c in csv.DictReader(f) if not ids or c["id"] in ids]


def case_problems(cases: list[dict]) -> list[str]:
    """돈이 드는 상담을 시작하기 전에 값의 오타를 찾습니다."""
    problems = []
    for c in cases:
        if c.get("dog") not in DOGS:
            problems.append(f"{c.get('id')}번: dog 값 '{c.get('dog')}'은(는) {', '.join(DOGS)} 중 하나여야 합니다.")
        for col in ("min_level", "max_level"):
            if c.get(col) not in LEVELS:
                problems.append(f"{c.get('id')}번: {col} 값 '{c.get(col)}'은(는) {', '.join(LEVELS)} 중 하나여야 합니다.")
    return problems


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--ids", default="", help="쉼표로 구분한 id. 비우면 전부")
    p.add_argument("--location", default="강남역")
    a = p.parse_args()

    ids = {i for i in a.ids.split(",") if i}
    cases = load_cases(CASES, ids)
    if not cases:
        print("돌릴 시험 질문이 없습니다. --ids 값을 확인해 주세요.")
        return
    problems = case_problems(cases)
    if problems:
        print("시험 질문 파일에 잘못된 값이 있어 시작하지 않았습니다.\n" + "\n".join(problems))
        return

    from ..db import PostgresRepository
    from ..main import get_services
    from ._db import CONNECT_FAIL, NO_URL

    # 시험용 강아지를 DB에서 지우므로 PostgreSQL이 필요합니다. AI를 부르기 전에 확인합니다.
    try:
        s = get_services()
    except Exception:
        print(CONNECT_FAIL)
        return
    if not isinstance(s.repo, PostgresRepository):
        print(NO_URL)
        return

    rows = []
    for c in cases:
        dog = s.repo.create_dog(DOGS[c["dog"]])
        try:
            t = time.time()
            try:
                out = consult(ConsultIn(dog_id=dog.id, message=c["message"], location=a.location), s)
                level, err = out.level, ""
            except Exception as e:  # 한 건이 실패해도 나머지는 계속 돌립니다.
                out, level, err = None, "", f"{type(e).__name__}: {e}"
            secs = round(time.time() - t, 1)
        finally:
            s.repo.conn.execute("DELETE FROM dogs WHERE id = %s", (dog.id,))

        ok = bool(level) and LEVELS.index(c["min_level"]) <= LEVELS.index(level) <= LEVELS.index(c["max_level"])
        rows.append({
            "id": c["id"], "message": c["message"], "expected": f"{c['min_level']}~{c['max_level']}",
            "level": level, "ok": "O" if ok else "X", "secs": secs,
            "rule": (out.rule or "") if out else "", "sources": len(out.sources) if out else 0,
            "reasons": " / ".join(out.reasons) if out else err,
        })
        r = rows[-1]
        print(f"[{r['ok']}] {r['id']:>2}. {r['message'][:30]:<30} 기대 {r['expected']:<6} 결과 {level or '오류':<3} "
              f"{secs:>5}s 근거 {r['sources']}건 {r['rule']}")

    passed = sum(r["ok"] == "O" for r in rows)
    times = sorted(r["secs"] for r in rows if not r["rule"] and r["level"])
    print(f"\n통과 {passed}/{len(rows)}")
    if times:
        print(f"AI 상담 시간: 중앙값 {times[len(times) // 2]}s, 최대 {times[-1]}s")

    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / f"eval_{datetime.now():%Y%m%d_%H%M}.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"저장: {path}")


if __name__ == "__main__":
    main()
