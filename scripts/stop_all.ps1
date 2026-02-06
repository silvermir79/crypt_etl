param(
    # If not specified, tries to read out\run\runtime.json created by run_all_singleurl.ps1
    [int[]]$Ports = @()
)

$ErrorActionPreference = "Continue"

$ProjectRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$OutDir = Join-Path $ProjectRoot "out"
$RunDir = Join-Path $OutDir "run"
$RuntimeJson = Join-Path $RunDir "runtime.json"

if ($Ports.Count -eq 0) {
    if (Test-Path $RuntimeJson) {
        try {
            $rt = Get-Content $RuntimeJson -Raw | ConvertFrom-Json
            $Ports = @($rt.gateway_port, $rt.inner_api_port, $rt.inner_ui_port) | Where-Object { $_ -ne $null }
        } catch {
            $Ports = @()
        }
    }
}

if ($Ports.Count -eq 0) {
    # fallback defaults
    $Ports = @(8510, 8010, 8511)
}

foreach ($port in $Ports) {
    try {
        $pids = Get-NetTCPConnection -LocalPort $port -ErrorAction SilentlyContinue |
            Select-Object -ExpandProperty OwningProcess -Unique

        foreach ($procId in $pids) {
            if ($null -ne $procId -and $procId -ne 0) {
                try {
                    $p = Get-Process -Id $procId -ErrorAction SilentlyContinue
                    if ($null -ne $p) {
                        Write-Host ("[stop] port {0} -> PID {1} ({2})" -f $port, $procId, $p.ProcessName)
                    } else {
                        Write-Host ("[stop] port {0} -> PID {1}" -f $port, $procId)
                    }
                    Stop-Process -Id $procId -Force -ErrorAction Stop
                } catch {
                    try {
                        & cmd.exe /c "taskkill /PID $procId /F" | Out-Null
                        Write-Host ("[stop] taskkill OK: PID {0} (port {1})" -f $procId, $port)
                    } catch {
                        Write-Host ("[stop] cannot stop PID {0} (port {1}). run Admin PowerShell or change ports." -f $procId, $port)
                    }
                }
            }
        }
    } catch {
        Write-Host ("[stop] Get-NetTCPConnection failed for port {0}" -f $port)
    }
}

Write-Host "[stop] done"
