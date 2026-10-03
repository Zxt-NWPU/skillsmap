$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
if (-not $env:SKILLSMAP_DATABASE_URL) { throw 'Set SKILLSMAP_DATABASE_URL before starting the API.' }
$env:PYTHONPATH = Join-Path $projectRoot 'apps/api/src'
Push-Location $projectRoot
try {
    python -m alembic -c apps/api/alembic.ini upgrade head
    if ($LASTEXITCODE -ne 0) { throw 'Database migration failed.' }
    python -m uvicorn skillsmap.main:app --host 127.0.0.1 --port 8000
} finally { Pop-Location }
