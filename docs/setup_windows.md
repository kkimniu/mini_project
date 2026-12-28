# Windows 설치 가이드

Docker 없이 Windows PC에 직접 설치하는 방법입니다.
아래는 실제 PC에서 해 보고 성공한 순서입니다. (2026-12-22)

- 확인한 PC: Windows 10 Pro, i7-6700, RAM 16GB, GTX 1060 3GB (드라이버 560.94)
- 명령은 별말이 없으면 **Git Bash**에서 실행합니다. PowerShell 명령은 따로 표시합니다.
- 관리자 권한과 Visual Studio Build Tools는 필요 없습니다.

## 1. 준비물

| 프로그램 | 용도 | 확인한 버전 |
|---|---|---|
| Git | 소스 내려받기 | Git for Windows |
| uv | Python 3.12와 가상환경 | uv가 Python 3.12.16을 내려받음 |
| Anaconda (또는 Miniconda) | PostgreSQL 16과 pgvector 설치 | conda-forge 패키지 사용 |
| NVIDIA 드라이버 | GPU 임베딩 | 560.94 |

## 2. 소스 받고 가상환경 만들기

```bash
git clone https://github.com/kkimniu/mini_project.git
cd mini_project
git checkout develop
uv venv --python 3.12 .venv
```

- Python은 3.12를 씁니다. PC에 3.14가 있어도 uv가 3.12를 따로 받습니다.
- 가상환경 켜기: Git Bash는 `source .venv/Scripts/activate`, PowerShell은 `.venv\Scripts\Activate.ps1`입니다.

## 3. 패키지 설치 (GPU용 PyTorch 먼저)

`requirements.txt`의 `torch`만 설치하면 CUDA 없는 버전이 깔릴 수 있습니다.
그래서 GPU용 PyTorch를 먼저 설치합니다.

```bash
uv pip install --python .venv/Scripts/python.exe torch --index-url https://download.pytorch.org/whl/cu126
uv pip install --python .venv/Scripts/python.exe -r requirements.txt
```

GPU 확인:

```bash
.venv/Scripts/python.exe -c "import torch; print(torch.__version__, torch.cuda.is_available())"
```

결과:

- `2.14.1+cu126 True`가 나왔습니다. 뒤 명령이 CUDA 버전 torch를 덮어쓰지 않았습니다.
- CUDA 12.6 빌드는 GTX 1060(sm_61)을 지원합니다.
- BGE-M3는 GPU 메모리를 최대 약 2.6GB 썼습니다. 3GB 안에 들어가지만 여유가 작습니다. 다른 GPU 프로그램은 꺼 두는 것이 좋습니다.
- 처음 상담할 때 BGE-M3(약 2GB)를 내려받아서 오래 걸립니다. 두 번째부터는 빨라집니다.
- 내려받을 때 "symlinks" 경고가 나와도 동작에는 문제없습니다.

## 4. PostgreSQL 16 + pgvector 설치 (conda)

conda-forge에 Windows용으로 미리 빌드된 PostgreSQL과 pgvector가 있습니다.
그래서 pgvector를 직접 빌드할 필요가 없습니다. **PowerShell**에서 실행합니다.

```powershell
& "$env:USERPROFILE\anaconda3\Scripts\conda.exe" create -p "$env:USERPROFILE\pg16" -c conda-forge --override-channels "postgresql=16" pgvector -y
```

확인한 버전: PostgreSQL 16.15, pgvector 0.8.6

## 5. 데이터베이스 만들고 켜기

**PowerShell**에서 실행합니다. `<비밀번호>`는 직접 정합니다.

```powershell
$bin = "$env:USERPROFILE\pg16\Library\bin"
Set-Content -Path pw.txt -Value "<비밀번호>" -NoNewline
& "$bin\initdb.exe" -D "$env:USERPROFILE\pgdata16" -U postgres -A scram-sha-256 --pwfile=pw.txt -E UTF8 --no-locale
Remove-Item pw.txt
& "$bin\pg_ctl.exe" -D "$env:USERPROFILE\pgdata16" -l "$env:USERPROFILE\pgdata16\server.log" -o "-c listen_addresses=localhost" start
& "$bin\psql.exe" -h localhost -U postgres -c "CREATE DATABASE hospital_galkka;"
& "$bin\psql.exe" -h localhost -U postgres -d hospital_galkka -c "CREATE EXTENSION IF NOT EXISTS vector;"
```

- 비밀번호를 물으면 위에서 정한 값을 입력합니다.
- 테이블은 서버가 처음 켜질 때 자동으로 만들어집니다.
- **Windows 서비스가 아니라서 PC를 다시 켜면 DB가 꺼져 있습니다.** 그때는 위의 `pg_ctl ... start` 한 줄만 다시 실행합니다.
- 지우려면 `%USERPROFILE%\pg16`과 `%USERPROFILE%\pgdata16` 폴더를 지우면 됩니다.

## 6. .env 채우기

```bash
cp .env.example .env
```

| 항목 | 값 |
|---|---|
| `ANTHROPIC_API_KEY` | Claude API 키 (console.anthropic.com). 없으면 응급 규칙 상담과 기록 기능만 동작합니다. |
| `CLAUDE_MODEL` | `claude-haiku-5-5` (기본값) |
| `DATABASE_URL` | `postgresql://postgres:<비밀번호>@localhost:5432/hospital_galkka`. 비우면 메모리 저장소를 씁니다. (서버를 끄면 기록이 사라짐) |
| `KAKAO_REST_API_KEY` | 카카오 개발자 사이트의 REST API 키 |

- 카카오 앱에서 **카카오맵 사용 설정을 켜야** 합니다. 끄면 화면에 "카카오 API 권한이 없어 위치를 찾지 못했습니다"가 나오고 병원 안내만 빠집니다.
- 비밀번호에 `@`, `:`, `/` 같은 특수문자가 있으면 URL 인코딩이 필요합니다.
- `.env`는 깃허브에 올리지 않습니다.
- `.env`를 편집기에 열어 둔 채 다른 곳에서 바꾸면, 편집기의 예전 내용을 저장할 때 덮어써집니다. 탭을 닫았다가 다시 여세요.

## 7. 데모 데이터 넣기

```bash
.venv/Scripts/python.exe -m api.scripts.seed_demo
```

강아지 2마리(콩이, 초코)와 콩이의 구토 기록 2건이 들어갑니다. 병원은 넣지 않으므로 아래 `load_hospitals`로 실제 병원을 넣습니다.
다시 넣으려면 `--reset`을 붙입니다.

실제 데이터는 `api/data/README.md`의 안내대로 내려받은 뒤 넣습니다. (AI Hub는 승인이 필요합니다. 받은 zip은 `api/data/aihub_qa/`에 압축을 풀어 둡니다.)

```bash
.venv/Scripts/python.exe -m api.scripts.ingest_aihub api/data/aihub_qa --keywords "" --limit 30000
.venv/Scripts/python.exe -m api.scripts.load_hospitals api/data/animal_hospitals.csv
```

## 8. 테스트

```bash
.venv/Scripts/python.exe -m pytest -q
```

PostgreSQL 테스트까지 돌리려면 테스트용 DB(예: `hg_test`, `vector` 확장 포함)를 만들고 `TEST_DATABASE_URL`에 주소를 넣습니다. 이 PC에서는 164개가 모두 통과했습니다.

## 9. 서버 두 개 실행

**한 번에 켜기:** 프로젝트 폴더의 `start_windows.bat`을 두 번 클릭합니다.
DB가 꺼져 있으면 켜고, AI 서버와 화면을 새 창 두 개로 엽니다. 끌 때는 그 두 창을 닫습니다.

직접 켜려면 터미널을 두 개 엽니다.

**터미널 1: AI 서버**

```bash
.venv/Scripts/python.exe -m uvicorn api.main:app
```

브라우저에서 `http://localhost:8000/health`를 열어 `{"status":"ok"}`가 나오는지 확인합니다.

**터미널 2: 화면**

```bash
.venv/Scripts/python.exe -m streamlit run app/streamlit_app.py
```

브라우저에서 `http://localhost:8501`을 엽니다. AI 서버를 먼저 켜야 합니다.

## 10. 문제가 생기면

| 증상 | 확인할 것 |
|---|---|
| `torch.cuda.is_available()`이 `False` | NVIDIA 드라이버, cu126 주소로 torch를 설치했는지 (3단계) |
| 서버가 `Connection refused`로 멈춤 | DB가 켜져 있는지 (`pg_ctl ... start`), `DATABASE_URL` |
| 상담이 503 오류 | `.env`의 `ANTHROPIC_API_KEY`, 서버를 다시 켰는지 |
| 병원 안내만 빠짐 | `KAKAO_REST_API_KEY`, 카카오맵 사용 설정 (6단계) |
| 첫 상담이 몇 분 걸림 | BGE-M3를 내려받는 중입니다. 두 번째부터 빨라집니다. |
