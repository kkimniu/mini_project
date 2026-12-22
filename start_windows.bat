@echo off
chcp 65001 > nul
rem 병원갈까 한 번에 켜기: DB -> AI 서버 -> 화면
rem 이 파일을 두 번 클릭하면 됩니다. 끌 때는 새로 열린 창 두 개를 닫습니다.
cd /d "%~dp0"
set PYTHONUTF8=1

set "PG_BIN=%USERPROFILE%\pg16\Library\bin"
set "PG_DATA=%USERPROFILE%\pgdata16"

if exist "%PG_BIN%\pg_ctl.exe" (
    "%PG_BIN%\pg_ctl.exe" -D "%PG_DATA%" status > nul 2>&1
    if errorlevel 1 (
        echo DB를 켭니다...
        "%PG_BIN%\pg_ctl.exe" -D "%PG_DATA%" -l "%PG_DATA%\server.log" -o "-c listen_addresses=localhost" -w start > nul
        if errorlevel 1 (
            echo DB를 켜지 못했습니다. %PG_DATA%\server.log 를 확인해 주세요.
            pause
            exit /b 1
        )
    )
    echo DB 켜짐
) else (
    echo PostgreSQL이 없어 DB 없이 켭니다. .env의 DATABASE_URL이 비어 있어야 합니다.
)

if not exist ".venv\Scripts\python.exe" (
    echo 가상환경이 없습니다. docs\setup_windows.md 2~3단계를 먼저 해 주세요.
    pause
    exit /b 1
)

start "병원갈까 AI 서버" cmd /k ".venv\Scripts\python.exe -m uvicorn api.main:app"
ping -n 4 127.0.0.1 > nul
start "병원갈까 화면" cmd /k ".venv\Scripts\python.exe -m streamlit run app/streamlit_app.py"

echo.
echo 잠시 뒤 브라우저에 화면이 열립니다: http://localhost:8501
ping -n 6 127.0.0.1 > nul
