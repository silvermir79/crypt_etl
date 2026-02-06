param(
    [int]$GatewayPort = 8510,
    [int]$InnerApiPort = 8010,
    [int]$InnerUiPort  = 8511,
    [string]$BindHost = "127.0.0.1",
    [switch]$RunWorkerOnce
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $ProjectRoot

$OutDir = Join-Path $ProjectRoot "out"
$LogDir = Join-Path $OutDir "logs"
$RunDir = Join-Path $OutDir "run"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
New-Item -ItemType Directory -Force -Path $RunDir | Out-Null

$RuntimeJson = Join-Path $RunDir "runtime.json"

function Get-PortPid([int]$Port) {
    try {
        $c = Get-NetTCPConnection -LocalPort $Port -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($null -eq $c) { return $null }
        return $c.OwningProcess
    } catch {
        return $null
    }
}

function Get-ProcCmd([int]$Pid) {
    try {
        $p = Get-CimInstance Win32_Process -Filter "ProcessId=$Pid" -ErrorAction SilentlyContinue
        if ($null -eq $p) { return "" }
        return ($p.CommandLine | Out-String).Trim()
    } catch {
        return ""
    }
}

function Is-OurProcess([int]$Pid) {
    if ($null -eq $Pid -or $Pid -le 0) { return $false }
    $cmd = Get-ProcCmd $Pid
    if ([string]::IsNullOrWhiteSpace($cmd)) { return $false }

    # We only auto-kill processes that were started from this project folder.
    $root = ($ProjectRoot.Path.TrimEnd('\\'))
    return ($cmd -like "*${root}*")
}

function Stop-PortIfOur([int]$Port, [string]$Role) {
    $portPid = Get-PortPid $Port
    if ($null -eq $portPid) { return $true }

    if (Is-OurProcess $portPid) {
        try {
            $p = Get-Process -Id $portPid -ErrorAction SilentlyContinue
            $pname = if ($null -ne $p) { $p.ProcessName } else { "unknown" }
            Write-Host ("[auto-stop] {0} port {1} -> PID {2} ({3})" -f $Role, $Port, $portPid, $pname)
            Stop-Process -Id $portPid -Force -ErrorAction Stop
            Start-Sleep -Milliseconds 200
            return ($null -eq (Get-PortPid $Port))
        } catch {
            try {
                & cmd.exe /c "taskkill /PID $portPid /F" | Out-Null
                Start-Sleep -Milliseconds 200
                return ($null -eq (Get-PortPid $Port))
            } catch {
                Write-Host ("[auto-stop] FAILED: {0} port {1} PID {2}. (need Admin or port change)" -f $Role, $Port, $portPid)
                return $false
            }
        }
    }

    # Port is used by another application -> do not kill it.
    Write-Host ("[port] {0} port {1} is in use by another app (PID {2}) -> will auto-pick a new port." -f $Role, $Port, $portPid)
    return $false
}

function Test-PortFree([int]$Port) {
    return ($null -eq (Get-PortPid $Port))
}

function Find-FreePort([int]$StartPort, [int]$MaxTry = 50) {
    for ($p = $StartPort; $p -lt ($StartPort + $MaxTry); $p++) {
        if (Test-PortFree $p) { return $p }
    }
    return $null
}

function Ensure-Port([int]$Requested, [string]$Role, [int]$FallbackStart) {
    if (Test-PortFree $Requested) { return $Requested }

    # 1) try to stop if it's our previous run
    $freed = Stop-PortIfOur $Requested $Role
    if ($freed -and (Test-PortFree $Requested)) { return $Requested }

    # 2) pick a new free port automatically
    $p2 = Find-FreePort $FallbackStart 80
    if ($null -eq $p2) {
        throw ("No free port available for {0}. Tried from {1}." -f $Role, $FallbackStart)
    }
    Write-Host ("[auto-port] {0}: {1} -> {2}" -f $Role, $Requested, $p2)
    return $p2
}

Write-Host ("Project root: {0}" -f $ProjectRoot)
Write-Host ("DB: {0}" -f (Join-Path $OutDir "crypto_live.db"))
Write-Host ("Logs: {0}" -f $LogDir)
Write-Host ""

# Auto-resolve ports (stop previous run if possible; otherwise auto pick new ports)
$GatewayPort = Ensure-Port $GatewayPort "Gateway" 8510
$InnerApiPort = Ensure-Port $InnerApiPort "InnerApi" 8010
$InnerUiPort  = Ensure-Port $InnerUiPort  "InnerUi" 8511

# venv
$VenvPy = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (!(Test-Path $VenvPy)) {
    Write-Host "[setup] .venv not found -> creating venv + installing requirements"
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "create_venv_install.ps1")
}

# Start inner API (root-path set for single-URL)
& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "run_api.ps1") -ApiPort $InnerApiPort -BindHost $BindHost -RootPath "/api"

# Start inner UI (UI calls API through gateway)
$env:CRYPTO_API_URL = ("http://{0}:{1}/api" -f $BindHost, $GatewayPort)
& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "run_ui.ps1") -UiPort $InnerUiPort -BindHost $BindHost

# Start gateway
& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "run_gateway.ps1") -GatewayPort $GatewayPort -InnerUiPort $InnerUiPort -InnerApiPort $InnerApiPort -BindHost $BindHost

# Save runtime info for stop script / diagnostics
try {
    $rt = [ordered]@{
        started_at = (Get-Date).ToString("s")
        bind_host = $BindHost
        gateway_port = $GatewayPort
        inner_api_port = $InnerApiPort
        inner_ui_port  = $InnerUiPort
        gateway_pid = (Get-PortPid $GatewayPort)
        api_pid     = (Get-PortPid $InnerApiPort)
        ui_pid      = (Get-PortPid $InnerUiPort)
    }
    ($rt | ConvertTo-Json -Depth 4) | Set-Content -Path $RuntimeJson -Encoding UTF8
} catch {
    # ignore
}

if ($RunWorkerOnce) {
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "run_worker.ps1") -Once
} else {
    Write-Host "[worker] not started (run: scripts\run_worker.ps1 -Once)"
}

Write-Host ""
Write-Host ("PLATFORM : http://{0}:{1}" -f $BindHost, $GatewayPort)
Write-Host ("API docs  : http://{0}:{1}/api/docs" -f $BindHost, $GatewayPort)
