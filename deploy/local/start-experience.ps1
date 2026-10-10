$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$taskPython = Join-Path $projectRoot 'runtime/cache/ai-api-venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $taskPython)) { $taskPython = 'python' }
Push-Location $projectRoot
try {
    & $taskPython scripts/dev/run_experience.py
    if ($LASTEXITCODE -ne 0) { throw 'Experience API stopped with an error.' }
} finally {
    Pop-Location
}
