$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$env:PYTHONPATH = Join-Path $projectRoot 'apps/api/src'
$env:PYTHONIOENCODING = 'utf-8'
$taskPython = Join-Path $projectRoot 'runtime/cache/ai-api-venv/Scripts/python.exe'
Push-Location $projectRoot
try {
    & $taskPython -m uvicorn skillsmap.integrations.workbuddy_proxy:app --host 127.0.0.1 --port 8787
} finally {
    Pop-Location
}
