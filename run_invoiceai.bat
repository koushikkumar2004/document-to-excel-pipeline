@echo off
REM InvoiceAI: builds the frontend (first run only) and starts the web app.
REM Open http://127.0.0.1:8765 afterwards. Start LM Studio's local server first.
cd /d "%~dp0"
if not exist "frontend\node_modules" (
  echo Installing frontend dependencies...
  pushd frontend && call npm install && popd
)
if not exist "frontend\dist\index.html" (
  echo Building frontend...
  pushd frontend && call npm run build && popd
)
start "" http://127.0.0.1:8765
python webapp\api_server.py
