param(
    [int]$GatewayPort = 8510,
    [int]$InnerUiPort = 8511,
    [int]$InnerApiPort = 8010,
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

$LogOut = Join-Path $LogDir "gateway_stdout.log"
$LogErr = Join-Path $LogDir "gateway_stderr.log"
Write-Host ("[gw ] starting (host={0}, port={1}) log -> {2} / {3}" -f $BindHost, $GatewayPort, $LogOut, $LogErr)

# Gateway routing targets
$env:CRYPTO_BIND_HOST = "$BindHost"
$env:CRYPTO_INNER_UI_PORT  = "$InnerUiPort"
$env:CRYPTO_INNER_API_PORT = "$InnerApiPort"

Start-Process -FilePath $VenvPy -ArgumentList @(
    "-m", "uvicorn",
    "gateway_auto.app_gateway:app",
    "--host", $BindHost,
    "--port", $GatewayPort
) -WorkingDirectory $ProjectRoot -WindowStyle Hidden -RedirectStandardOutput $LogOut -RedirectStandardError $LogErr | Out-Null

Start-Sleep -Milliseconds 200
