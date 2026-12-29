# Connect this PC to the hospital LAN server: trust its certificate, learn its name, add a desktop icon.
# Reads hospital-root.crt and server.txt, which setup.ps1 puts beside this file.
param([string]$Address)
$ErrorActionPreference = 'Stop'
$admin = [Security.Principal.WindowsBuiltInRole]::Administrator
if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole($admin)) {
    throw 'Right-click Connect.cmd and choose "Run as administrator".'
}
$serverIP, $name = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'server.txt')
if (-not $Address) { $Address = $serverIP }

Import-Certificate -FilePath (Join-Path $PSScriptRoot 'hospital-root.crt') -CertStoreLocation Cert:\LocalMachine\Root | Out-Null

# Replace only our own line in the hosts file.
$hosts = Join-Path $env:SystemRoot 'System32\drivers\etc\hosts'
$kept = @([IO.File]::ReadAllLines($hosts) | Where-Object { $_ -notmatch '# AlJumiraHMS$' })
[IO.File]::WriteAllLines($hosts, [string[]]($kept + "$Address $name # AlJumiraHMS"), [Text.Encoding]::Default)
Clear-DnsClientCache

$ready = $false
foreach ($try in 1..20) {
    try { $ready = (Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 "https://$name/healthz/").StatusCode -eq 200 } catch { $problem = $_ }
    if ($ready) { break }
    Start-Sleep -Seconds 1
}
if (-not $ready) { throw "https://$name/ did not answer from ${Address}: $problem" }

$browser = @("${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe", "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe",
    "$env:ProgramFiles\Google\Chrome\Application\chrome.exe") | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (-not $browser) { throw "Connected, but Edge or Chrome was not found. Open https://$name/ in a browser." }
# The icon is kept where every Windows user can read it, not on the USB drive.
$iconFolder = Join-Path $env:ProgramData 'AlJumiraHospital'
New-Item -ItemType Directory -Force $iconFolder | Out-Null
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'hospital.ico') -Destination $iconFolder -Force
$link = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath('CommonDesktopDirectory')) 'Al-Jumira Hospital.lnk'))
$link.TargetPath = $browser
$link.Arguments = "--app=https://$name/login?workspace=hospital"
$link.IconLocation = "$iconFolder\hospital.ico,0"
$link.Save()
Write-Host "Connected to https://$name/. Use the 'Al-Jumira Hospital' desktop icon." -ForegroundColor Green
