import os
import subprocess
import sys
from datetime import datetime, timezone

from api import rules
from api.db import MemoryRepository
from api.scripts import seed_demo

NOW = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)


def test_seed_builds_scenario():
    repo = MemoryRepository()
    counts = seed_demo.seed(repo, NOW)
    assert counts == {"dogs": 2, "records": 2}
    dogs = {d.name: d for d in repo.list_dogs()}
    assert dogs["콩이"].breed == "말티즈" and dogs["콩이"].weight_kg == 3.2
    assert dogs["초코"].breed == "푸들" and dogs["초코"].weight_kg == 4.5


def test_third_vomit_raises_to_caution():
    repo = MemoryRepository()
    seed_demo.seed(repo, NOW)
    kongi = next(d for d in repo.list_dogs() if d.name == "콩이")
    recent = [(r.created_at, r.symptoms) for r in repo.records_since(kongi.id, NOW - rules.REPEAT_WINDOW)]
    level, reason = rules.apply_repeat_rule("관찰", ["구토"], recent, NOW)
    assert level == "주의" and reason


def test_seed_adds_no_hospitals():
    repo = MemoryRepository()
    seed_demo.seed(repo, NOW)
    assert repo.nearby_hospitals(37.4979, 127.0276, 3, 10) == []


def test_missing_database_url_gives_friendly_error():
    env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}
    env["DATABASE_URL"] = ""
    out = subprocess.run([sys.executable, "-m", "api.scripts.seed_demo"], env=env,
                         capture_output=True, text=True, cwd=os.path.dirname(os.path.dirname(__file__)))
    assert out.returncode == 1
    assert "DATABASE_URL" in out.stderr and "Traceback" not in out.stderr


def test_seed_marks_only_demo_dogs():
    from api.models import DogIn

    repo = MemoryRepository()
    mine = repo.create_dog(DogIn(name="초코", breed="진돗개"))
    seed_demo.seed(repo, NOW)
    assert mine.id not in repo.demo_dog_ids and len(repo.demo_dog_ids) == 2


def test_connection_error_hides_password():
    env = {**os.environ, "DATABASE_URL": "postgresql://postgres:Secr3t@pw@127.0.0.1:59999/x"}
    out = subprocess.run([sys.executable, "-m", "api.scripts.seed_demo"], env=env,
                         capture_output=True, text=True, cwd=os.path.dirname(os.path.dirname(__file__)))
    assert out.returncode == 1 and "pw@" not in out.stderr and "Secr3t" not in out.stderr


def test_seed_records_open_as_conversations():
    """데모 기록마다 대화방이 있어 증상 기록에서 '이 대화 열기'가 됩니다."""
    repo = MemoryRepository()
    seed_demo.seed(repo, NOW)
    kongi = next(d for d in repo.list_dogs() if d.name == "콩이")
    records = repo.list_records(kongi.id)
    assert len(repo.list_conversations(kongi.id)) == 2
    for r in records:
        assert [t.message for t in repo.list_turns(r.conversation_id)] == [r.message]
