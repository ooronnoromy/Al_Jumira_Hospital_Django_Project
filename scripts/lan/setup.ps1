<#
Set up this Windows PC as the hospital LAN server. Run from an administrator PowerShell window:

  powershell -ExecutionPolicy Bypass -File scripts\lan\setup.ps1 -ServerIP 192.168.1.10

Safe to run again (for example after updating the project): settings and data are kept.
-RestoreFrom loads a pg_dump file, and only into the database this script has just created.
See docs/LAN_SERVER.md.
#>
param(
    [string]$ServerIP,
    [string]$HostName = 'hms.lan',
    [string]$RestoreFrom
)
$ErrorActionPreference = 'Stop'
$taskName = 'AlJumiraHMS LAN Server'
$project = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$data = Join-Path $env:ProgramData 'AlJumiraHMS'
$envFile = Join-Path $data 'lan.env'
$python = Join-Path $project '.venv\Scripts\python.exe'
$caddyVersion = '2.11.9'
$caddySha512 = '98753d5d42650383d00619ac70917a217141f9e92314185bf6c1b8b439cfcfdf8393da0ebb4675c8cb3b23d29a19aabe99dc5aca64fa1bfc3a1ba22509b06871'

function Invoke-Checked([string]$What, [scriptblock]$Command) {
    Write-Host "- $What"
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "$What failed (code $LASTEXITCODE)." }
}
function New-Secret([int]$Bytes) {
    $buffer = New-Object byte[] $Bytes
    $random = [Security.Cryptography.RandomNumberGenerator]::Create()
    $random.GetBytes($buffer); $random.Dispose()
    -join ($buffer | ForEach-Object { $_.ToString('x2') })
}
function Test-PortBusy([int]$Port) { [bool](Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue) }

# --- Checks: nothing is changed until these pass ---
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
if (-not ([Security.Principal.WindowsPrincipal]$identity).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Open PowerShell with "Run as administrator" and run this script again.'
}
if ($HostName -notmatch '^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$') { throw 'HostName must look like hms.lan (small letters).' }
if (-not (Test-Path -LiteralPath $python)) { throw "The project virtual environment was not found: $python" }
if ($RestoreFrom) { $RestoreFrom = (Resolve-Path -LiteralPath $RestoreFrom).Path }
$pgBin = Get-ChildItem "$env:ProgramFiles\PostgreSQL\*\bin\psql.exe" -ErrorAction SilentlyContinue |
    Sort-Object { [int]($_.Directory.Parent.Name -replace '\D') } -Descending | Select-Object -First 1 -ExpandProperty DirectoryName
if (-not $pgBin) { throw 'PostgreSQL for Windows was not found. Install it first.' }

$addresses = @(Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway } | ForEach-Object { $_.IPv4Address })
if (-not $ServerIP) {
    if ($addresses.Count -ne 1) { throw 'Give this PC''s wired LAN address with -ServerIP.' }
    $ServerIP = $addresses[0].IPAddress
}
$own = Get-NetIPAddress -AddressFamily IPv4 -IPAddress $ServerIP -ErrorAction SilentlyContinue
if (-not $own) { throw "$ServerIP is not an address of this PC." }
if ($own.PrefixOrigin -eq 'Dhcp') {
    Write-Warning "$ServerIP comes from the router and may change. Reserve it in the router, or the other PCs will lose the server."
}

if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
    Stop-ScheduledTask -TaskName $taskName
    Start-Sleep -Seconds 3
}
foreach ($port in 80, 443, 8010) {
    if (Test-PortBusy $port) { throw "Port $port is already used by another program on this PC. Close that program first." }
}

# --- Private data folder ---
New-Item -ItemType Directory -Force $data, "$data\bin", "$data\logs", "$data\advertisements" | Out-Null
# Only this account, administrators and Windows itself may read it (it holds passwords and keys).
Invoke-Checked 'Protecting the data folder' {
    icacls $data /inheritance:r /grant:r "*$($identity.User.Value):(OI)(CI)F" '*S-1-5-32-544:(OI)(CI)F' '*S-1-5-18:(OI)(CI)F' /Q | Out-Null
}

# --- Programs ---
Invoke-Checked 'Installing Python packages' { & $python -m pip install --quiet --disable-pip-version-check -r "$project\requirements.txt" }
$caddy = Join-Path $data 'bin\caddy.exe'
if (-not (Test-Path -LiteralPath $caddy) -or (& $caddy version) -notlike "v$caddyVersion *") {
    Write-Host "- Downloading Caddy $caddyVersion (HTTPS)"
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $ProgressPreference = 'SilentlyContinue'
    $zip = Join-Path $data 'bin\caddy.zip'
    Invoke-WebRequest -UseBasicParsing -OutFile $zip -Uri "https://github.com/caddyserver/caddy/releases/download/v$caddyVersion/caddy_${caddyVersion}_windows_amd64.zip"
    if ((Get-FileHash -Algorithm SHA512 -LiteralPath $zip).Hash -ne $caddySha512) {
        Remove-Item -LiteralPath $zip
        throw 'The Caddy download does not match its checksum. Nothing was installed from it.'
    }
    Expand-Archive -LiteralPath $zip -DestinationPath "$data\bin\caddy" -Force
    Move-Item -LiteralPath "$data\bin\caddy\caddy.exe" -Destination $caddy -Force
    Remove-Item -LiteralPath $zip
}

# --- Settings (kept when they already exist) ---
if (-not (Test-Path -LiteralPath $envFile)) {
    $devicePort = 8765
    while (Test-PortBusy $devicePort) { $devicePort++ }
    $slash = $data -replace '\\', '/'
    $lines = @(
        '# Al-Jumira HMS LAN server. Keep private: it holds the database password.'
        'DJANGO_ENV=production', 'DJANGO_DEBUG=0', "DJANGO_SECRET_KEY=$(New-Secret 48)"
        "DJANGO_ALLOWED_HOSTS=$HostName", "DJANGO_CSRF_TRUSTED_ORIGINS=https://$HostName"
        "LAN_SIGN_IN_HOSTS=$HostName", "PUBLIC_BASE_URL=https://$HostName"
        'POSTGRES_HOST=127.0.0.1', 'POSTGRES_PORT=5432', 'POSTGRES_DB=al_jumira_lan'
        'POSTGRES_USER=al_jumira_lan', "POSTGRES_PASSWORD=$(New-Secret 24)"
        "HMS_STATIC_ROOT=$slash/static", "ADVERTISEMENT_ROOT=$slash/advertisements"
        "HMS_HOST=$HostName", 'HMS_WEB_PORT=8010', "HMS_DEVICE_PORT=$devicePort"
        "DEVICE_SERVER_URL=ws://${ServerIP}:$devicePort"
    )
    [IO.File]::WriteAllLines($envFile, [string[]]$lines, (New-Object Text.UTF8Encoding $false))
}
$settings = @{}
Get-Content -LiteralPath $envFile | Where-Object { $_ -match '^\s*([A-Z_0-9]+)=(.*)$' } | ForEach-Object { $settings[$Matches[1]] = $Matches[2].Trim() }
if ($settings.HMS_HOST -ne $HostName) { throw "This server is already set up as $($settings.HMS_HOST). Edit $envFile to change its name." }
if ($settings.DEVICE_SERVER_URL -ne "ws://${ServerIP}:$($settings.HMS_DEVICE_PORT)") {
    Write-Warning "Attendance devices still use $($settings.DEVICE_SERVER_URL). Update DEVICE_SERVER_URL in $envFile if the address changed."
}
$db, $role = $settings.POSTGRES_DB, $settings.POSTGRES_USER

# --- Database: a new one of its own; existing databases are never changed ---
$connect = @('-w', '-h', '127.0.0.1', '-p', $settings.POSTGRES_PORT)
$created = $false
try {
    $env:PGPASSWORD = $settings.POSTGRES_PASSWORD
    $ErrorActionPreference = 'Continue'
    & "$pgBin\psql.exe" -X @connect -U $role -d $db -Atc 'SELECT 1' 2>$null | Out-Null
    $ready = $LASTEXITCODE -eq 0
    $ErrorActionPreference = 'Stop'
    if (-not $ready) {
        $secure = Read-Host 'Password of the PostgreSQL administrator (postgres)' -AsSecureString
        $env:PGPASSWORD = (New-Object Net.NetworkCredential '', $secure).Password
        $exists = & "$pgBin\psql.exe" -X @connect -U postgres -d postgres -Atc "SELECT 1 FROM pg_database WHERE datname='$db'"
        if ($LASTEXITCODE -ne 0) { throw 'Could not sign in to PostgreSQL. Check the password.' }
        if ($exists) { throw "Database $db exists but its saved password does not work. Nothing was changed." }
        # Sent through standard input so the password never appears in a command line.
        $sql = "DO `$`$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='$role') THEN CREATE ROLE $role LOGIN; END IF; END `$`$;`n" +
               "ALTER ROLE $role PASSWORD '$($settings.POSTGRES_PASSWORD)';`nCREATE DATABASE $db OWNER $role ENCODING 'UTF8' TEMPLATE template0;"
        Invoke-Checked 'Creating the database' { $sql | & "$pgBin\psql.exe" -X -q @connect -U postgres -d postgres -v ON_ERROR_STOP=1 }
        $created = $true
        $env:PGPASSWORD = $settings.POSTGRES_PASSWORD
    }
    if ($RestoreFrom) {
        if (-not $created) { throw "Database $db already exists, so $RestoreFrom was not loaded over it." }
        Invoke-Checked 'Loading the backup' {
            & "$pgBin\pg_restore.exe" @connect -U $role -d $db --no-owner --no-privileges --exit-on-error --single-transaction $RestoreFrom
        }
    }
} catch {
    if ($created) { Write-Warning "The new database $db was left as it is. Fix the problem, drop $db, then run setup again." }
    throw
} finally {
    Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
}

# --- Application ---
$env:HMS_ENV_FILE = $envFile
$env:DJANGO_SETTINGS_MODULE = 'pulse_hms.settings'
Push-Location $project
try {
    Invoke-Checked 'Updating database tables' { & $python manage.py migrate --noinput }
    Invoke-Checked 'Checking the database' { & $python manage.py verify_database }
    Invoke-Checked 'Preparing page files' { & $python manage.py collectstatic --noinput --verbosity 0 }
    Invoke-Checked 'Checking page files' { & $python manage.py verify_static_assets }
    & $python -c "import django; django.setup(); from hospital.models import Admin; raise SystemExit(0 if Admin.objects.exists() else 3)"
    if ($LASTEXITCODE -eq 3) {
        $admin = Read-Host 'Choose the first administrator username'
        Invoke-Checked 'Creating the administrator' { & $python manage.py admin_account $admin }
    } elseif ($LASTEXITCODE -ne 0) { throw 'Could not read the administrator accounts.' }
} finally {
    Pop-Location
    Remove-Item Env:HMS_ENV_FILE, Env:DJANGO_SETTINGS_MODULE
}

# --- Firewall: only computers on the same local network ---
Remove-NetFirewallRule -Group 'AlJumiraHMS' -ErrorAction SilentlyContinue
New-NetFirewallRule -DisplayName 'Al-Jumira HMS (LAN only)' -Group 'AlJumiraHMS' -Direction Inbound -Action Allow -Protocol TCP `
    -LocalPort 80, 443, $settings.HMS_DEVICE_PORT -RemoteAddress LocalSubnet -Profile Any | Out-Null

# --- Start with Windows, before anyone signs in, without administrator rights ---
$action = New-ScheduledTaskAction -Execute $python -Argument "`"$PSScriptRoot\run_server.py`" --data `"$data`"" -WorkingDirectory $project
$principal = New-ScheduledTaskPrincipal -UserId $identity.Name -LogonType S4U -RunLevel Limited
$options = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 99 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $taskName -Action $action -Principal $principal -Settings $options `
    -Trigger (New-ScheduledTaskTrigger -AtStartup) -Force | Out-Null
Start-ScheduledTask -TaskName $taskName

# --- Folder to carry to the other PCs ---
Write-Host '- Waiting for the server'
$root = Join-Path $data 'caddy\pki\authorities\local\root.crt'
$deadline = (Get-Date).AddSeconds(60)
while (-not (Test-Path -LiteralPath $root)) {
    if ((Get-Date) -gt $deadline) { throw "The server did not start. Look in $data\logs." }
    Start-Sleep -Seconds 1
}
$client = Join-Path $data 'client'
New-Item -ItemType Directory -Force $client | Out-Null
Copy-Item -LiteralPath $root -Destination "$client\hospital-root.crt" -Force
Copy-Item -LiteralPath "$PSScriptRoot\connect-client.ps1", "$PSScriptRoot\Connect.cmd", "$PSScriptRoot\hospital.ico" -Destination $client -Force
[IO.File]::WriteAllLines("$client\server.txt", [string[]]@($ServerIP, $HostName))
& "$client\connect-client.ps1" -Address 127.0.0.1

Write-Host ''
Write-Host "Ready: https://$HostName/" -ForegroundColor Green
Write-Host "Other PCs: copy the folder $client to each one and run Connect.cmd as administrator."
