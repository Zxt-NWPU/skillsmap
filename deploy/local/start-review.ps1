param([switch]$InstallDependencies,[switch]$Offline,[int]$Port=8000)
$ErrorActionPreference='Stop'
$projectRoot=Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$taskPython=Join-Path $projectRoot 'runtime/cache/review-venv/Scripts/python.exe'
$names=@('PYTHONPATH','SKILLSMAP_ENV','SKILLSMAP_DATABASE_URL','SKILLSMAP_ORIGINS','SKILLSMAP_AI_ENABLED','SKILLSMAP_GRAPH_SEARCH_ENABLED','SKILLSMAP_RUN_WORKER','SKILLSMAP_ENABLE_MOCK','SKILLSMAP_ALGORITHM_ADAPTER')
$previous=@{};foreach($name in $names){$previous[$name]=[Environment]::GetEnvironmentVariable($name,'Process')}
Push-Location $projectRoot
try {
    if(-not (Test-Path -LiteralPath 'apps/web/dist/index.html')){throw 'Compiled web files are missing. Build or use the review bundle.'}
    if($InstallDependencies){
        python -m venv runtime/cache/review-venv
        if($LASTEXITCODE -ne 0){throw 'Cannot create Python environment.'}
        & $taskPython -m pip install -r apps/api/requirements.txt
        if($LASTEXITCODE -ne 0){throw 'Dependency installation failed.'}
    }
    if(-not (Test-Path -LiteralPath $taskPython)){$taskPython='python'}
    $env:PYTHONPATH=(Join-Path $projectRoot 'apps/api/src')+';'+(Join-Path $projectRoot 'algorithms/src')
    $env:SKILLSMAP_ORIGINS="http://127.0.0.1:$Port,http://localhost:$Port"
    if($Offline){
        $env:SKILLSMAP_ENV='development'
        $storage=Join-Path $projectRoot 'runtime/storage';New-Item -ItemType Directory -Path $storage -Force | Out-Null
        $target=Join-Path $storage 'review-demo.db'
        $env:SKILLSMAP_DATABASE_URL='sqlite:///'+$target.Replace('\','/')
        $env:SKILLSMAP_AI_ENABLED='false';$env:SKILLSMAP_GRAPH_SEARCH_ENABLED='false';$env:SKILLSMAP_RUN_WORKER='false'
        $env:SKILLSMAP_ENABLE_MOCK='true';$env:SKILLSMAP_ALGORITHM_ADAPTER='member_b_offline'
        # Initialize only a new, explicitly selected demo DB. Never upgrade an existing DB here.
        if(-not (Test-Path -LiteralPath $target)){
            & $taskPython -m alembic -c apps/api/alembic.ini upgrade head
            if($LASTEXITCODE -ne 0){throw 'New demo database initialization failed.'}
        }
    }
    & $taskPython deploy/local/serve-compiled.py --port $Port
    if($LASTEXITCODE -ne 0){throw 'Review server failed. Check the selected database migration and dependencies.'}
} finally {
    foreach($name in $names){[Environment]::SetEnvironmentVariable($name,$previous[$name],'Process')}
    Pop-Location
}
