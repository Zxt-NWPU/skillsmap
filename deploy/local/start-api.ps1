$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$env:PYTHONPATH = Join-Path $projectRoot 'apps/api/src'
$taskPython = Join-Path $projectRoot 'runtime/cache/ai-api-venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $taskPython)) { $taskPython = 'python' }
Push-Location $projectRoot
try {
    & $taskPython -m alembic -c apps/api/alembic.ini upgrade head
    if ($LASTEXITCODE -ne 0) { throw 'Database migration failed.' }
    & $taskPython -m uvicorn skillsmap.main:app --host 127.0.0.1 --port 8000
} finally { Pop-Location }
