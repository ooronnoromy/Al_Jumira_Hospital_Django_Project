$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$pythonPath = Join-Path $projectRoot '.venv\Scripts\python.exe'
$sqlPath = Join-Path $PSScriptRoot 'fix_local_postgres_permissions.sql'
$psqlCommand = Get-Command psql -ErrorAction SilentlyContinue
if ($psqlCommand) {
    $psqlPath = $psqlCommand.Source
} else {
    $psqlPath = 'C:\Program Files\PostgreSQL\16\bin\psql.exe'
}
if (-not (Test-Path -LiteralPath $psqlPath)) {
    throw 'PostgreSQL psql was not found. Add the PostgreSQL bin folder to PATH.'
}
if (-not (Test-Path -LiteralPath $pythonPath)) {
    throw 'The project virtual environment was not found.'
}

Write-Host 'Enter the postgres administrator password when prompted.'
Write-Host 'This repairs table ownership in care_hms_db and preserves existing data.'
& $psqlPath -X -W -h 127.0.0.1 -p 5432 -U postgres -d care_hms_db -v ON_ERROR_STOP=1 -f $sqlPath
if ($LASTEXITCODE -ne 0) {
    throw 'Database repair failed. Migrations were not run.'
}

Push-Location $projectRoot
try {
    & $pythonPath manage.py migrate
    if ($LASTEXITCODE -ne 0) {
        throw 'Permissions were repaired, but migration failed. Review the error above.'
    }
    & $pythonPath manage.py check
    if ($LASTEXITCODE -ne 0) {
        throw 'Django system checks failed. Review the error above.'
    }
    Write-Host 'Database repair and migrations completed successfully.'
} finally {
    Pop-Location
}
