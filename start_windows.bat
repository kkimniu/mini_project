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

rem 이미 켜져 있으면 다시 켜지 않습니다. (두 번 실행하면 창과 화면이 겹치기 때문입니다)
call :health
if "%CODE%"=="200" (
    echo AI 서버가 이미 켜져 있습니다.
    goto api_ready
)
if "%CODE%"=="503" goto db_error
start "병원갈까 AI 서버" cmd /k ".venv\Scripts\python.exe -m uvicorn api.main:app"

rem AI 서버가 응답할 때까지 1초마다 확인합니다. 화면이 먼저 뜨면 '연결하지 못했습니다'가 나오기 때문입니다.
echo AI 서버가 켜질 때까지 기다립니다...
set /a TRIES=0
:wait_api
call :health
if "%CODE%"=="200" goto api_ready
if "%CODE%"=="503" goto db_error
set /a TRIES+=1
if %TRIES% geq 60 (
    echo 60초가 지나도 AI 서버가 응답하지 않습니다. "병원갈까 AI 서버" 창의 오류를 확인해 주세요.
    pause
    exit /b 1
)
ping -n 2 127.0.0.1 > nul
goto wait_api
:api_ready
echo AI 서버 켜짐

curl.exe -s -o nul -m 2 http://localhost:8501
if not errorlevel 1 (
    echo 화면이 이미 켜져 있어 브라우저만 엽니다: http://localhost:8501
    start "" http://localhost:8501
    goto done
)
start "병원갈까 화면" cmd /k ".venv\Scripts\python.exe -m streamlit run app/streamlit_app.py"

echo.
echo 잠시 뒤 브라우저에 화면이 열립니다: http://localhost:8501
:done
ping -n 6 127.0.0.1 > nul
exit /b 0

:health
rem /health 응답 코드를 CODE에 담습니다. 200 정상, 503 DB 연결 실패, 000 서버 꺼짐
set CODE=000
for /f %%c in ('curl.exe -s -o nul -m 8 -w "%%{http_code}" http://127.0.0.1:8000/health') do set CODE=%%c
exit /b 0

:db_error
echo AI 서버는 켜졌지만 데이터베이스(PostgreSQL)에 연결하지 못했습니다.
echo PostgreSQL을 켰는지, .env의 DATABASE_URL이 맞는지 확인해 주세요. (docs\setup_windows.md 참고)
pause
exit /b 1
