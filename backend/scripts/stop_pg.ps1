$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$mapped = Get-PSDrive -Name G -ErrorAction SilentlyContinue
if (-not $mapped -or $mapped.Root -ne "$root\") {
    subst G: $root
}
$bin = 'G:\.conda\gre-kb\Library\bin'
$data = 'G:\.conda\pgdata'
& "$bin\pg_ctl.exe" -D $data status *> $null
if ($LASTEXITCODE -eq 0) {
    & "$bin\pg_ctl.exe" -D $data stop -m fast
} else {
    Write-Host 'PostgreSQL is not running.'
}
