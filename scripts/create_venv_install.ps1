param(
    [string]$Python = "python"
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $ProjectRoot

$VenvDir = Join-Path $ProjectRoot ".venv"
$VenvPy  = Join-Path $VenvDir "Scripts\python.exe"
$ReqFile = Join-Path $ProjectRoot "requirements.txt"

if (!(Test-Path $VenvPy)) {
    Write-Host ("[setup] creating venv: {0}" -f $VenvDir)
    & $Python -m venv $VenvDir
}

Write-Host ("[setup] upgrading pip")
& $VenvPy -m pip install --upgrade pip

Write-Host ("[setup] installing requirements: {0}" -f $ReqFile)
& $VenvPy -m pip install -r $ReqFile

Write-Host "[setup] done"
