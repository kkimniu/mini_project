# 병원갈까 🐶

반려견 건강 상담 AI입니다.
강아지 증상을 적으면 지금 병원에 가야 하는지 판단을 돕습니다.

- 응급도를 **응급 · 주의 · 관찰** 3단계로 알려 줍니다.
- 왜 그렇게 판정했는지 **판정 이유**와 **참고 자료 출처**를 함께 보여 줍니다.
- 증상을 날짜별로 **기록**하고, 같은 증상이 반복되면 응급도를 올립니다.
- 응급·주의면 **근처 동물병원**을 지도와 함께 보여 줍니다.

> 이 서비스의 답변은 진단이 아닌 참고 정보입니다.

## 기술 스택

| 구분 | 기술 |
|---|---|
| 화면 | Streamlit |
| AI 서버 | Python FastAPI |
| AI | Claude API (tool use) |
| RAG | BGE-M3 임베딩 + pgvector |
| 데이터베이스 | PostgreSQL + pgvector |
| 외부 데이터 | AI Hub 반려견 말뭉치, 공공데이터 동물병원, 카카오 로컬 API |

## 폴더 구조

```
api/                 AI 서버 (FastAPI)
├─ main.py           API 주소 모음
├─ pipeline.py       상담 한 건의 전체 흐름
├─ rules.py          응급 규칙, 증상 추출, 반복 규칙 (AI 아님)
├─ agent.py          Claude tool use 반복
├─ rag.py            BGE-M3 임베딩과 자료 검색
├─ hospitals.py      카카오 위치 검색, 근처 병원 찾기
├─ db.py             PostgreSQL 저장소 (테스트용 메모리 저장소 포함)
├─ schema.sql        테이블 정의
├─ scripts/          데이터 넣는 스크립트
└─ data/             내려받은 원본 데이터 (깃허브에 안 올림)
app/streamlit_app.py 화면
tests/               테스트
docs/                설계 문서
```

## 상담 흐름

1. **응급 규칙**: 초콜릿·포도 섭취, 경련 같은 키워드가 있으면 AI 없이 바로 '응급'
2. **Claude 상담**: 강아지 프로필·최근 7일 기록 확인 → 비슷한 AI Hub 상담 자료 검색 → 응급도 판정
3. **반복 규칙**: 최근 3일 동안 같은 증상이 3번이면 응급도를 한 단계 올림
4. **병원 찾기**: 응급·주의면 입력한 위치 근처 동물병원 5곳
5. **기록 저장**: 판정 이유, 출처와 함께 저장

자세한 내용은 [docs/architecture.md](docs/architecture.md)에 있습니다.

## 실행 방법

### 1. 파이썬 패키지 설치

```bash
python -m venv .venv
```

Windows는 `.venv\Scripts\activate`, Mac·Linux는 `source .venv/bin/activate`로 켭니다.

```bash
pip install -r requirements.txt
```

GPU로 임베딩을 돌리려면 PyTorch를 CUDA 버전으로 설치합니다.
설치 뒤 `python -c "import torch; print(torch.cuda.is_available())"`가 `True`인지 확인합니다.

### 2. PostgreSQL + pgvector 준비

PostgreSQL을 설치하고 pgvector 확장을 설치합니다.
(Windows는 pgvector 공식 안내의 Windows 설치 방법을 따릅니다.)
Windows 전체 설치 순서는 [docs/setup_windows.md](docs/setup_windows.md)에 있습니다.

```bash
psql -U postgres -c "CREATE DATABASE hospital_galkka;"
```

테이블은 서버가 처음 켜질 때 자동으로 만들어집니다.

### 3. 설정 파일

`.env.example`을 `.env`로 복사하고 값을 채웁니다.

- `ANTHROPIC_API_KEY`: Claude API 키
- `DATABASE_URL`: PostgreSQL 주소
- `KAKAO_REST_API_KEY`: 카카오 개발자 REST API 키

`.env`는 깃허브에 올리지 않습니다.

### 4. 데이터 넣기

`api/data/README.md`를 보고 원본 데이터를 내려받은 뒤 넣습니다.

```bash
python -m api.scripts.ingest_aihub api/data/aihub_qa --keywords "" --limit 30000
```

```bash
python -m api.scripts.load_hospitals api/data/animal_hospitals.csv
```

### 5. 실행

AI 서버를 켭니다.

```bash
uvicorn api.main:app --reload
```

다른 터미널에서 화면을 켭니다.

```bash
streamlit run app/streamlit_app.py
```

`DATABASE_URL`이 없으면 메모리 저장소로 켜집니다.
화면 확인용이며, 서버를 끄면 기록이 사라집니다.

## 테스트

```bash
pytest
```

실제 Claude API를 부르지 않고 가짜 응답으로 규칙, 상담 흐름, API를 확인합니다.

## 안전 장치

- 진단하지 않고, 약 이름과 용량을 말하지 않습니다.
- 응급 키워드는 AI보다 먼저 규칙으로 처리합니다.
- 비슷한 자료가 없으면 "찾지 못함"으로 처리하고 병원 문의를 안내합니다.
- 출처는 AI가 쓰지 않고, 실제로 검색된 자료에서 코드가 붙입니다.
- 공공데이터에 영업시간이 없어 "방문 전 전화 확인"을 안내합니다.
- 응급 키워드는 수의사 검수를 받지 않은 초안입니다.
