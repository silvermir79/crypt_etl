param(
    [int]$ApiPort = 8000,
    [string]$BindHost = "127.0.0.1",
    [string]$RootPath = ""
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

$LogOut = Join-Path $LogDir "api_stdout.log"
$LogErr = Join-Path $LogDir "api_stderr.log"
Write-Host ("[api] starting (host={0}, port={1}) log -> {2} / {3}" -f $BindHost, $ApiPort, $LogOut, $LogErr)

# keep Settings in sync
$env:CRYPTO_API_PORT = "$ApiPort"

# NOTE: Avoid cmd.exe string quoting/escaping issues by launching python directly.
Start-Process -FilePath $VenvPy -ArgumentList @(
    "-m", "uvicorn",
    "api_auto.app_fastapi:app",
    "--host", $BindHost,
    "--port", $ApiPort,
    $(if ($RootPath -and $RootPath.Trim() -ne "") { "--root-path" } else { $null }),
    $(if ($RootPath -and $RootPath.Trim() -ne "") { $RootPath } else { $null })
) -WorkingDirectory $ProjectRoot -WindowStyle Hidden -RedirectStandardOutput $LogOut -RedirectStandardError $LogErr | Out-Null

Start-Sleep -Milliseconds 200
