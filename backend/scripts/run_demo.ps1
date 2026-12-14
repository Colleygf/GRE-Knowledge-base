param([int]$Port = 8000, [switch]$SeedPractice, [switch]$SeedVocabulary)
$ErrorActionPreference = 'Stop'
$backendPath = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$projectPath = (Resolve-Path (Join-Path $backendPath '..')).Path
$pythonPath = Join-Path $projectPath '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) {
    $pythonPath = Join-Path $projectPath '.conda\gre-kb\python.exe'
    if (-not (Test-Path -LiteralPath $pythonPath)) {
        throw 'Project Python environment missing. Install backend dependencies first.'
    }
    & (Join-Path $PSScriptRoot 'start_pg.ps1')
}
Write-Host "Login: http://127.0.0.1:$Port/login"
Write-Host "Home:  http://127.0.0.1:$Port/home"
Write-Host "API:  http://127.0.0.1:$Port/docs"
Push-Location $backendPath
$workerProcess = $null
try {
    & $pythonPath scripts/check_schema.py
    if ($LASTEXITCODE -ne 0) { throw 'Database upgrade required. Back up first, then apply the missing incremental migrations shown above; never rerun 01_schema.sql on an existing database.' }
    if ($SeedPractice) {
        & $pythonPath scripts/seed_practice.py
        if ($LASTEXITCODE -ne 0) { throw 'Practice demo import failed.' }
    }
    if ($SeedVocabulary) {
        & $pythonPath scripts/seed_vocabulary.py
        if ($LASTEXITCODE -ne 0) { throw 'Vocabulary demo import failed.' }
    }
    & $pythonPath scripts/run_document_worker.py --check
    if ($LASTEXITCODE -ne 0) { throw 'Parser unavailable: install backend dependencies and apply migration 003 to the existing database.' }
    $workerLogPath = Join-Path $backendPath '.data'
    New-Item -ItemType Directory -Path $workerLogPath -Force | Out-Null
    $workerProcess = Start-Process -FilePath $pythonPath -ArgumentList @('scripts/run_document_worker.py') -WorkingDirectory $backendPath -WindowStyle Hidden -RedirectStandardOutput (Join-Path $workerLogPath 'document-worker.out.log') -RedirectStandardError (Join-Path $workerLogPath 'document-worker.err.log') -PassThru
    & $pythonPath -m uvicorn app.main:app --host 127.0.0.1 --port $Port
    if ($LASTEXITCODE -ne 0) { throw 'API failed to start. Check whether the port is already in use.' }
} finally {
    if ($workerProcess -and -not $workerProcess.HasExited) { Stop-Process -Id $workerProcess.Id -ErrorAction SilentlyContinue }
    Pop-Location
}
