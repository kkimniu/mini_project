# Windows 설치 가이드

Docker 없이 Windows PC에 직접 설치하는 방법입니다.

- 대상 PC: Windows, i7-6700, RAM 16GB, GTX 1060 3GB
- 명령은 별말이 없으면 **PowerShell**에서 실행합니다.
- "확인 필요"라고 적은 곳은 공식 문서를 직접 읽고 맞춰야 합니다. 버전 번호를 임의로 정하지 않았습니다.

## 1. 준비물

| 프로그램 | 용도 | 받는 곳 |
|---|---|---|
| Python | 서버와 화면 | python.org (버전은 확인 필요: `requirements.txt`의 패키지가 지원하는 버전) |
| Git | 소스 내려받기, pgvector 소스 받기 | git-scm.com |
| PostgreSQL 16 | 데이터베이스 | postgresql.org의 Windows 설치 프로그램 |
| Visual Studio Build Tools | pgvector 빌드용 C++ 도구 | Microsoft 공식 사이트 |
| NVIDIA 드라이버 | GPU 임베딩 | NVIDIA 공식 사이트 |

## 2. 소스 받고 가상환경 만들기

```powershell
git clone <저장소 주소>
cd <저장소 폴더>
python -m venv .venv
.venv\Scripts\Activate.ps1
```

스크립트 실행이 막혀 있다는 오류가 나면 PowerShell 대신 명령 프롬프트(cmd)에서 `.venv\Scripts\activate`를 씁니다.

## 3. PyTorch (CUDA 버전) 설치

`requirements.txt`의 `torch`는 CUDA 없는 버전이 깔릴 수 있습니다.
**GPU용 PyTorch를 먼저 설치한 뒤** 나머지 패키지를 설치합니다.

1. PyTorch 공식 사이트(pytorch.org)의 "Get Started" 표에서 Windows, Pip, Python, CUDA 버전을 고릅니다.
2. 표가 알려 주는 `pip install` 명령을 그대로 실행합니다.
   - 이 문서를 쓸 때 사이트에 접속하지 못해 명령과 CUDA 버전을 적지 않았습니다. (확인 필요)
3. GTX 1060은 오래된 GPU(Pascal)입니다. 최신 PyTorch의 CUDA 빌드가 이 GPU를 지원하는지 공식 문서에서 확인하세요. (확인 필요)
   지원하지 않으면 아래 확인에서 `False`가 나오거나 실행 중 오류가 납니다. 그때는 CPU로도 돌아갑니다. (느립니다)

설치가 끝나면 GPU가 잡히는지 확인합니다.

```powershell
python -c "import torch; print(torch.__version__, torch.cuda.is_available())"
```

`True`가 나오면 성공입니다. `False`면 NVIDIA 드라이버와 설치한 PyTorch의 CUDA 버전을 확인합니다.

참고:

- VRAM이 3GB라서 BGE-M3 모델이 넉넉하지 않을 수 있습니다. 코드는 GPU에서 fp16으로 올립니다. 메모리 부족 오류가 나면 알려 주세요. (실제 사용량은 확인 필요)
- 처음 실행할 때 BGE-M3 모델을 내려받으므로 시간이 걸립니다.

이어서 나머지 패키지를 설치합니다.

```powershell
pip install -r requirements.txt
```

이미 설치한 CUDA용 torch를 `requirements.txt`가 덮어쓰는지 설치 뒤에 `torch.cuda.is_available()`를 다시 확인합니다.

## 4. PostgreSQL 16 설치

1. PostgreSQL 공식 사이트에서 16 버전 Windows 설치 프로그램을 받아 실행합니다.
2. 설치 중 `postgres` 사용자 비밀번호를 정하고 적어 둡니다. 포트는 기본값 5432를 씁니다.
3. 설치 뒤 설치 폴더(기본값은 `C:\Program Files\PostgreSQL\16`)를 기억해 둡니다. 다음 단계에서 씁니다.

## 5. pgvector 설치 (Windows 빌드)

아래는 pgvector 공식 README의 Windows 방법입니다.
최신 내용은 pgvector 저장소의 README(Installation > Windows)에서 다시 확인하세요.

1. Visual Studio Build Tools를 설치하고, 작업 로드에서 **C++를 사용한 데스크톱 개발**(C++ 지원)을 고릅니다.
   - 공식 README는 "Visual Studio의 C++ 지원"이 필요하다고 안내합니다. 작업 로드 이름은 설치 화면에서 확인하세요. (확인 필요)
2. 시작 메뉴에서 **x64 Native Tools Command Prompt for VS**를 **관리자 권한으로** 실행합니다.
3. 아래 명령을 실행합니다. (cmd 문법입니다)

```cmd
set "PGROOT=C:\Program Files\PostgreSQL\16"
cd %TEMP%
git clone --branch v1.0.0 https://github.com/pgvector/pgvector.git
cd pgvector
nmake /F Makefile.win
nmake /F Makefile.win install
```

- `PGROOT`는 4단계의 설치 폴더로 바꿉니다. 위 값은 PostgreSQL 16 기본 위치를 가정한 것입니다.
- `v1.0.0`은 이 문서를 쓴 시점의 공식 README 예시입니다. README의 최신 태그를 확인해서 쓰세요. (확인 필요)
- 공식 README가 알려 주는 문제 해결:
  - `Cannot open include file: 'postgres.h'`가 나면 `PGROOT`가 맞는지 확인합니다.
  - `error C2196: case value '4' already used`가 나면 x64 Native Tools 프롬프트인지 확인하고, `nmake /F Makefile.win clean` 뒤에 다시 합니다.
  - `Access is denied`가 나면 관리자 권한으로 다시 실행합니다.

## 6. 데이터베이스 만들기

PostgreSQL의 `bin` 폴더(예: `C:\Program Files\PostgreSQL\16\bin`)가 PATH에 없으면 전체 경로로 실행합니다.

```powershell
psql -U postgres -c "CREATE DATABASE hospital_galkka;"
```

비밀번호를 물으면 4단계에서 정한 값을 입력합니다.
`vector` 확장과 테이블은 서버가 처음 켜질 때 자동으로 만들어집니다. 확장을 먼저 확인하고 싶으면 아래를 실행합니다.

```powershell
psql -U postgres -d hospital_galkka -c "CREATE EXTENSION IF NOT EXISTS vector;"
```

오류가 없으면 pgvector가 제대로 설치된 것입니다.

## 7. .env 채우기

```powershell
copy .env.example .env
```

메모장 등으로 `.env`를 열어 값을 채웁니다.

| 항목 | 값 |
|---|---|
| `ANTHROPIC_API_KEY` | Claude API 키 (console.anthropic.com). 없으면 응급 규칙 상담과 기록 기능만 동작합니다. |
| `DATABASE_URL` | `postgresql://postgres:<비밀번호>@localhost:5432/hospital_galkka` |
| `KAKAO_REST_API_KEY` | 카카오 개발자 사이트의 REST API 키. 없으면 병원 안내만 빠집니다. |

비밀번호에 `@`, `:`, `/` 같은 특수문자가 있으면 URL 인코딩이 필요합니다.
`.env`는 깃허브에 올리지 않습니다.

## 8. 데이터 넣기

원본 파일을 `api/data/README.md`의 안내대로 내려받아 둡니다. (AI Hub는 승인이 필요합니다.)

```powershell
python -m api.scripts.ingest_aihub api/data/aihub --limit 3000
python -m api.scripts.load_hospitals api/data/animal_hospitals.csv
```

첫 명령은 BGE-M3로 임베딩을 만들어서 오래 걸립니다. GPU가 잡혀 있으면 더 빠릅니다.

## 9. 서버 두 개 실행

터미널을 두 개 엽니다. 둘 다 가상환경을 켠 상태에서 실행합니다.

**터미널 1: AI 서버**

```powershell
.venv\Scripts\Activate.ps1
uvicorn api.main:app --reload
```

브라우저에서 `http://localhost:8000/health`를 열어 `{"status":"ok"}`가 나오는지 확인합니다.

**터미널 2: 화면**

```powershell
.venv\Scripts\Activate.ps1
streamlit run app/streamlit_app.py
```

브라우저에 화면이 열립니다. AI 서버를 먼저 켜야 합니다.

## 10. 문제가 생기면

| 증상 | 확인할 것 |
|---|---|
| `torch.cuda.is_available()`이 `False` | NVIDIA 드라이버, PyTorch의 CUDA 빌드가 GPU를 지원하는지 (3단계) |
| `CREATE EXTENSION vector` 오류 | pgvector 빌드·설치가 끝났는지, `PGROOT`가 맞는지 (5단계) |
| 서버가 DB에 연결하지 못함 | PostgreSQL 서비스가 켜져 있는지, `DATABASE_URL`의 비밀번호 |
| 상담이 503 오류 | `.env`의 `ANTHROPIC_API_KEY`, 서버를 다시 켰는지 |
| 병원 안내만 빠짐 | `.env`의 `KAKAO_REST_API_KEY` |
