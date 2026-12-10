param([int]$Port = 8000, [switch]$SeedPractice)
$ErrorActionPreference = 'Stop'
$backendPath = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$projectPath = (Resolve-Path (Join-Path $backendPath '..')).Path
$pythonPath = Join-Path $projectPath '.conda\gre-kb\python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) {
    throw 'Project Python environment missing. Install backend dependencies first.'
}
& (Join-Path $PSScriptRoot 'start_pg.ps1')
Write-Host "Login: http://127.0.0.1:$Port/login"
Write-Host "Home:  http://127.0.0.1:$Port/home"
Write-Host "API:  http://127.0.0.1:$Port/docs"
Push-Location $backendPath
try {
    if ($SeedPractice) {
        & $pythonPath scripts/seed_practice.py
        if ($LASTEXITCODE -ne 0) { throw 'Practice demo import failed.' }
    }
    & $pythonPath -m uvicorn app.main:app --host 127.0.0.1 --port $Port
    if ($LASTEXITCODE -ne 0) { throw 'API failed to start. Check whether the port is already in use.' }
} finally {
    Pop-Location
}
