param(
    [int]$ApiPort = 8000,
    [int]$UiPort  = 8501,
    [string]$BindHost = "127.0.0.1",
    [switch]$RunWorkerOnce
)

$ErrorActionPreference = "Stop"

function Test-PortFree([int]$Port) {
    $c = Get-NetTCPConnection -LocalPort $Port -ErrorAction SilentlyContinue | Select-Object -First 1
    return ($null -eq $c)
}

$ProjectRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $ProjectRoot

$OutDir = Join-Path $ProjectRoot "out"
$LogDir = Join-Path $OutDir "logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

Write-Host ("Project root: {0}" -f $ProjectRoot)
Write-Host ("DB: {0}" -f (Join-Path $OutDir "crypto_live.db"))
Write-Host ("Logs: {0}" -f $LogDir)
Write-Host ""

if (-not (Test-PortFree $ApiPort)) {
    Write-Host ("[err] ApiPort {0} is already in use. Try: scripts\run_all.ps1 -ApiPort 8010 -UiPort 8510" -f $ApiPort)
    exit 1
}
if (-not (Test-PortFree $UiPort)) {
    Write-Host ("[err] UiPort {0} is already in use. Try: scripts\run_all.ps1 -ApiPort 8010 -UiPort 8510" -f $UiPort)
    exit 1
}

# propagate ports to app settings (common/config.py reads these)
$env:CRYPTO_API_PORT = "$ApiPort"
$env:CRYPTO_UI_PORT  = "$UiPort"

$VenvPy = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (!(Test-Path $VenvPy)) {
    Write-Host "[setup] .venv not found -> creating venv + installing requirements"
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "create_venv_install.ps1")
}

& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "run_api.ps1") -ApiPort $ApiPort -BindHost $BindHost
& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "run_ui.ps1") -UiPort $UiPort -BindHost $BindHost

if ($RunWorkerOnce) {
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "run_worker.ps1") -Once
} else {
    Write-Host "[worker] not started (run: scripts\run_worker.ps1 -Once)"
}

Write-Host ""
Write-Host ("UI : http://{0}:{1}" -f $BindHost, $UiPort)
Write-Host ("API: http://{0}:{1}/docs" -f $BindHost, $ApiPort)
