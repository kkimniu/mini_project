import pytest

from api.db import MemoryRepository
from api.hospitals import format_phone, search_hospitals


# 실제 공공데이터에 있는 형식들
@pytest.mark.parametrize("raw, shown", [
    ("027449098", "02-744-9098"),
    ("0234710075", "02-3471-0075"),
    ("0517100719", "051-710-0719"),
    ("07086600904", "070-8660-0904"),
    ("36728441", "3672-8441 (지역번호 없음)"),
    ("15779291", "1577-9291"),  # 전국 대표번호는 지역번호가 필요 없습니다
    ("16667501", "1666-7501"),
    ("02-744-9098", "02-744-9098"),
    ("", None),
    (None, None),
    ("12345", "12345"),  # 모르는 형식은 그대로 둡니다
])
def test_format_phone(raw, shown):
    assert format_phone(raw) == shown


def test_search_hospitals_formats_phone():
    repo = MemoryRepository()
    repo.add_hospital("가까운병원", "서울", "027449098", 37.5, 127.0)
    [h] = search_hospitals(repo, 37.5, 127.0)
    assert h.phone == "02-744-9098"
