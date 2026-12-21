# api/data

이 폴더에 내려받은 원본 데이터를 둡니다.
원본 파일은 이용 약관 때문에 깃허브에 올리지 않습니다 (`.gitignore`).

| 파일 | 내려받는 곳 | 넣는 명령 |
|---|---|---|
| `aihub/*.json` | AI Hub 반려견 성장 및 질병 관련 말뭉치 (승인 필요) | `python -m api.scripts.ingest_aihub api/data/aihub` |
| `animal_hospitals.csv` | 공공데이터포털 행정안전부 동물병원 | `python -m api.scripts.load_hospitals api/data/animal_hospitals.csv` |
| (예정) 증상분류 | 공공데이터포털 KISTI 동물질병 증상분류 | 응급 키워드 다듬기에 사용 |
