# api/data

이 폴더에 내려받은 원본 데이터를 둡니다.
원본 파일은 이용 약관 때문에 깃허브에 올리지 않습니다 (`.gitignore`).

| 파일 | 내려받는 곳 | 넣는 명령 |
|---|---|---|
| `aihub/` (zip 그대로) → `aihub_qa/` (압축 푼 JSON) | AI Hub 반려견 성장 및 질병 관련 말뭉치 데이터 (승인 필요, 내국인만) | `python -m api.scripts.ingest_aihub api/data/aihub_qa --keywords "" --limit 30000` |
| `animal_hospitals.csv` | 공공데이터포털 행정안전부_동물_동물병원 (data.go.kr 15045050) | `python -m api.scripts.load_hospitals api/data/animal_hospitals.csv` |
| (예정) 증상분류 | 공공데이터포털 KISTI 동물질병 증상분류 | 응급 키워드 다듬기에 사용 |

## AI Hub

- 필요한 것은 `02.라벨링데이터`의 `TL_질의응답데이터_*.zip`, `VL_질의응답데이터_*.zip`입니다. 원천데이터(말뭉치)는 쓰지 않습니다.
- zip을 `aihub_qa/`에 풉니다. zip 안 파일 이름이 `/`로 시작하므로 앞의 `/`를 떼고 풉니다.
- JSON 하나가 질문 하나입니다: `{"meta": {"lifeCycle", "department", "disease"}, "qa": {"instruction", "input", "output"}}`
  - 질문은 `qa.input`, 답변은 `qa.output`입니다. `qa.instruction`은 AI에게 준 지시문이라 쓰지 않습니다.
- 2026-12-22 기준 21,606건입니다. `--keywords ""`로 전부 넣었고, 질문이 똑같은 2건을 빼고 21,604건이 들어갔습니다.
- AI Hub 페이지에 "LLM 생성" 데이터로 표시되어 있습니다. 수의사가 직접 쓴 답변이라고 소개하지 않습니다.

## 동물병원 CSV

- 받은 파일 이름을 `animal_hospitals.csv`로 바꿉니다. 인코딩은 cp949, 좌표계는 EPSG:5174입니다.
- 열 이름: `사업장명`, `영업상태명`, `도로명주소`, `지번주소`, `전화번호`, `좌표정보(X)`, `좌표정보(Y)` (스크립트 기본값과 같음)
- 2026-12-22 기준 10,693곳 중 영업 중이고 좌표가 있는 5,271곳을 넣었습니다.
- 넣을 때마다 기존 병원 목록을 지우고 새로 넣습니다. 두 번 넣어도 중복되지 않습니다.
- 전화번호에 지역번호가 빠진 곳이 있습니다. (예: `36728441`)
