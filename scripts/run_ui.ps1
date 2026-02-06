param(
    [int]$UiPort = 8501,
    [string]$BindHost = "127.0.0.1"
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$OutDir = Join-Path $ProjectRoot "out"
$LogDir = Join-Path $OutDir "logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

$VenvPy = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (!(Test-Path $VenvPy)) {
    throw ".venv not found. Run: scripts\create_venv_install.ps1"
}

$App = Join-Path $ProjectRoot "ui_auto\app_streamlit.py"
if (!(Test-Path $App)) {
    throw "UI entry not found: $App"
}

$LogOut = Join-Path $LogDir "ui_stdout.log"
$LogErr = Join-Path $LogDir "ui_stderr.log"
Write-Host ("[ui] starting (host={0}, port={1}) log -> {2} / {3}" -f $BindHost, $UiPort, $LogOut, $LogErr)

# keep Settings in sync
$env:CRYPTO_UI_PORT  = "$UiPort"

# NOTE: Avoid cmd.exe string quoting/escaping issues by launching python directly.
Start-Process -FilePath $VenvPy -ArgumentList @(
    "-m", "streamlit",
    "run", $App,
    "--server.address", $BindHost,
    "--server.port", $UiPort,
    "--server.headless", "true",
    "--browser.gatherUsageStats", "false"
) -WorkingDirectory $ProjectRoot -WindowStyle Hidden -RedirectStandardOutput $LogOut -RedirectStandardError $LogErr | Out-Null

Start-Sleep -Milliseconds 200
