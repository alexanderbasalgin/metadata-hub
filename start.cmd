@echo off
cd /d "%~dp0"
rem Build the shared image, then start the whole project.
docker compose build bootstrap || goto :failed
docker compose up -d || goto :failed
powershell -NoProfile -Command "1..90 | ForEach-Object { try { if ((Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 http://localhost:8501/_stcore/health).StatusCode -eq 200) { exit 0 } } catch {}; Start-Sleep -Seconds 2 }; exit 1"
if errorlevel 1 goto :failed
start "" "http://localhost:8501"
exit /b 0
:failed
docker compose ps -a
echo Start failed. See: docker compose logs --tail 40
pause
exit /b 1
