param(
    [switch]$Once,
    [int]$RssMaxItems = 200,
    [int]$StructLimit = 200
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

$Log = Join-Path $LogDir "worker_console.log"

$args = @(
    "-m", "worker_auto.worker"
)
if ($Once) { $args += "--once" }
$args += @("--rss-max-items", $RssMaxItems, "--struct-limit", $StructLimit)

Write-Host ("[worker] starting (once={0}, rss_max_items={1}, struct_limit={2})" -f $Once, $RssMaxItems, $StructLimit)
Write-Host ("[worker] log -> {0}" -f $Log)

$p = Start-Process -FilePath $VenvPy -ArgumentList $args -WorkingDirectory $ProjectRoot -NoNewWindow -Wait -PassThru -RedirectStandardOutput $Log -RedirectStandardError $Log
$code = $p.ExitCode

if ($code -ne 0) {
    Write-Host ("[worker] failed (exit={0}). last 120 lines:" -f $code)
    if (Test-Path $Log) { Get-Content -Path $Log -Tail 120 }
    exit $code
} else {
    Write-Host "[worker] done. last 60 lines:"
    if (Test-Path $Log) { Get-Content -Path $Log -Tail 60 }
}
