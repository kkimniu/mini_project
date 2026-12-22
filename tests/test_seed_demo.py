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
    assert counts == {"dogs": 2, "records": 2, "hospitals": 5}
    dogs = {d.name: d for d in repo.list_dogs()}
    assert dogs["콩이"].breed == "말티즈" and dogs["콩이"].weight_kg == 3.2
    assert dogs["초코"].weight_kg == 4.5


def test_third_vomit_raises_to_caution():
    repo = MemoryRepository()
    seed_demo.seed(repo, NOW)
    kongi = next(d for d in repo.list_dogs() if d.name == "콩이")
    recent = [(r.created_at, r.symptoms) for r in repo.records_since(kongi.id, NOW - rules.REPEAT_WINDOW)]
    level, reason = rules.apply_repeat_rule("관찰", ["구토"], recent, NOW)
    assert level == "주의" and reason


def test_demo_hospitals_look_fake_and_are_near_gangnam():
    repo = MemoryRepository()
    seed_demo.seed(repo, NOW)
    found = repo.nearby_hospitals(37.4979, 127.0276, 3, 10)
    assert len(found) == 5
    assert all(h.name.startswith("데모동물병원") and h.phone is None for h in found)


def test_missing_database_url_gives_friendly_error():
    env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}
    env["DATABASE_URL"] = ""
    out = subprocess.run([sys.executable, "-m", "api.scripts.seed_demo"], env=env,
                         capture_output=True, text=True, cwd=os.path.dirname(os.path.dirname(__file__)))
    assert out.returncode == 1
    assert "DATABASE_URL" in out.stderr and "Traceback" not in out.stderr
