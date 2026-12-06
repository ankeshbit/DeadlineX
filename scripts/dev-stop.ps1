<#
.SYNOPSIS
    Cleanly stops DeadlineX local services without deleting persistent volumes or test data.
#>
[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot

try {
    Write-Host "`n=== Stopping DeadlineX Local Services ===" -ForegroundColor Cyan

    # Stop any listener running Vite dev server on TCP port 5173
    $portConns = Get-NetTCPConnection -LocalPort 5173 -State Listen -ErrorAction SilentlyContinue
    if ($portConns) {
        $pids = $portConns | Select-Object -ExpandProperty OwningProcess -Unique
        foreach ($procId in $pids) {
            if ($procId -gt 0) {
                Write-Host "[INFO] Stopping local frontend dev process (PID $procId on port 5173)..." -ForegroundColor Yellow
                Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
            }
        }
    }

    if (Get-Command docker -ErrorAction SilentlyContinue) {
        docker compose stop
        if ($LASTEXITCODE -ne 0) {
            Write-Host "[WARN] 'docker compose stop' exited with code $LASTEXITCODE." -ForegroundColor Yellow
            exit $LASTEXITCODE
        }
    } else {
        Write-Host "[WARN] Docker CLI not found; skipped container shutdown." -ForegroundColor Yellow
    }

    Write-Host "[OK] Local DeadlineX services stopped cleanly (persistent Postgres & Redis volumes preserved)." -ForegroundColor Green
} finally {
    Pop-Location
}
