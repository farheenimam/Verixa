@echo off
rem Starts everything Verixa needs for a local demo, each in its own window. Close a window to stop that part.
cd /d "%~dp0"
set PY=%~dp0.venv\Scripts\python.exe
if not exist "%PY%" (echo No .venv found. Create it first: python -m venv .venv ^&^& .venv\Scripts\pip install -r requirements.txt & pause & exit /b 1)

rem The backend serves the built dashboard (used through ngrok), so build it once if it is missing.
if not exist frontend\dist\verixa_prototype.html (cd frontend && call npm run build && cd ..)

start "Verixa backend :8000"   cmd /k ""%PY%" -m uvicorn backend.main:app --reload --port 8000"
start "Verixa frontend :5173"  cmd /k "cd frontend && npm run dev"
start "Demo Shop :8030"        cmd /k ""%PY%" -m uvicorn app:app --app-dir staging/shop --port 8030"
start "Fernway :8040"          cmd /k ""%PY%" -m uvicorn app:app --app-dir staging/startup --port 8040"
start "ngrok -> :8000"         cmd /k "ngrok http 8000"

rem Give the servers a few seconds, then open the pages.
timeout /t 8 /nobreak >nul
start "" http://localhost:5173/
start "" http://localhost:8030/
start "" http://localhost:8040/
start "" http://127.0.0.1:4040/
echo.
echo Verixa dashboard  http://localhost:5173
echo Demo Shop         http://localhost:8030   (demo@shop.test / shop-demo-pass)
echo Fernway           http://localhost:8040   (demo@fernway.test / fernway-demo-1)
echo ngrok public URL  shown at http://127.0.0.1:4040
