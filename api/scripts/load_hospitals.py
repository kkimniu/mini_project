"""공공데이터 동물병원 목록(CSV)을 DB에 넣습니다.

사용법:
    python -m api.scripts.load_hospitals api/data/animal_hospitals.csv

- 행정안전부 '동물병원' 데이터를 CSV로 내려받아 씁니다.
- 영업 중인 병원만 넣습니다.
- 넣기 전에 기존 병원 목록을 비웁니다. 두 번 실행해도 병원이 겹치지 않습니다.
  중간에 실패하면 기존 목록은 그대로 남습니다.
- 좌표가 EPSG:5174(중부원점 TM)로 되어 있으면 pyproj로 위도·경도로 바꿉니다.
  내려받은 파일의 좌표계가 다르면 --crs로 바꿔 주세요.
- 열 이름이 다르면 --name-col 같은 옵션으로 바꿉니다.
"""

import argparse
import csv
from pathlib import Path

from ..config import get_settings
from ..db import PostgresRepository


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("csv_path", type=Path)
    p.add_argument("--encoding", default="cp949")
    p.add_argument("--crs", default="EPSG:5174", help="원본 좌표계. 위도·경도면 EPSG:4326")
    p.add_argument("--name-col", default="사업장명")
    p.add_argument("--address-col", default="도로명주소")
    p.add_argument("--jibun-col", default="지번주소")
    p.add_argument("--phone-col", default="전화번호")
    p.add_argument("--status-col", default="영업상태명")
    p.add_argument("--open-value", default="영업/정상")
    p.add_argument("--x-col", default="좌표정보(X)")
    p.add_argument("--y-col", default="좌표정보(Y)")
    a = p.parse_args()

    from pyproj import Transformer

    to_wgs84 = None if a.crs.upper() == "EPSG:4326" else Transformer.from_crs(a.crs, "EPSG:4326", always_xy=True)
    st = get_settings()
    repo = PostgresRepository(st.database_url)
    repo.init_schema()

    added = skipped = 0
    with a.csv_path.open(encoding=a.encoding, newline="") as f, repo.conn.transaction():
        repo.conn.execute("DELETE FROM hospitals")
        for row in csv.DictReader(f):
            if row.get(a.status_col, a.open_value) != a.open_value:
                skipped += 1
                continue
            try:
                x, y = float(row[a.x_col]), float(row[a.y_col])
            except (KeyError, ValueError):
                skipped += 1
                continue
            lon, lat = to_wgs84.transform(x, y) if to_wgs84 else (x, y)
            if not (33 <= lat <= 39 and 124 <= lon <= 132):  # 한국 밖 좌표는 버립니다.
                skipped += 1
                continue
            name = (row.get(a.name_col) or "").strip()
            if not name:  # 이름이 없는 병원은 화면에 보여 줄 수 없습니다.
                skipped += 1
                continue
            address = row.get(a.address_col) or row.get(a.jibun_col)
            repo.add_hospital(name, address, row.get(a.phone_col) or None, lat, lon)
            added += 1
    print(f"넣음 {added}곳, 건너뜀 {skipped}곳")


if __name__ == "__main__":
    main()
