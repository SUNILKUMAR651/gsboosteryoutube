# Start BoardVerse AI API and Web Frontend for local development
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot

Write-Host "Applying Alembic database migrations..." -ForegroundColor Cyan
& "$Root\.venv\Scripts\python.exe" -m alembic -c "$Root\services\api\alembic.ini" upgrade head

Write-Host "Starting FastAPI backend on http://localhost:8000 ..." -ForegroundColor Green
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root'; & '$Root\.venv\Scripts\uvicorn.exe' services.api.app.main:app --reload --port 8000"

Write-Host "Starting Next.js web workspace on http://localhost:3000 ..." -ForegroundColor Green
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root\apps\web'; npm run dev"
