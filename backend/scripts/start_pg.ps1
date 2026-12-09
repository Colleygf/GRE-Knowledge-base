param(
    [int]$Port = 55433
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$drive = 'G:'
$mapped = Get-PSDrive -Name G -ErrorAction SilentlyContinue
if (-not $mapped -or $mapped.Root -ne "$root\") {
    subst G: $root
}
$bin = 'G:\.conda\gre-kb\Library\bin'
$data = 'G:\.conda\pgdata'
if (-not (Test-Path (Join-Path $data 'PG_VERSION'))) {
    throw "PostgreSQL data directory not found: $data"
}
& "$bin\pg_ctl.exe" -D $data status *> $null
if ($LASTEXITCODE -ne 0) {
    & "$bin\pg_ctl.exe" -D $data -o "`"-p $Port`"" -l 'G:\.conda\pg.log' start
    Start-Sleep -Seconds 2
}
& "$bin\pg_ctl.exe" -D $data status
& "$bin\psql.exe" -h 127.0.0.1 -p $Port -U gre_app -d gre -c "select current_database(), current_user, count(*) as tags from gre.error_tag;" 2>&1
