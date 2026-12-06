<#
.SYNOPSIS
    Destructively resets the local Docker PostgreSQL, Redis, and Firebase Emulator state,
    re-applies migrations, and re-seeds demo data.
#>
[CmdletBinding()]
param(
    [switch]$Force,
    [switch]$SkipSeed
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot

try {
    Write-Host "`n=== DESTRUCTIVE LOCAL RESET WARNING ===" -ForegroundColor Red
    Write-Host "This will permanently delete all local Docker PostgreSQL data (pgdata), Redis state (redisdata)," -ForegroundColor Yellow
    Write-Host "and in-memory Firebase Auth Emulator accounts, then recreate a fresh local environment." -ForegroundColor Yellow

    if (-not $Force) {
        $answer = Read-Host "Type RESET to continue (anything else cancels)"
        if ($answer -cne "RESET") {
            Write-Host "[CANCELLED] Local environment was not modified." -ForegroundColor Cyan
            exit 0
        }
    }

    # Ensure frontend dev server on 5173 is stopped before resetting database
    $portConns = Get-NetTCPConnection -LocalPort 5173 -State Listen -ErrorAction SilentlyContinue
    if ($portConns) {
        $pids = $portConns | Select-Object -ExpandProperty OwningProcess -Unique
        foreach ($procId in $pids) {
            if ($procId -gt 0) {
                Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
            }
        }
    }

    Write-Host "[INFO] Tearing down Docker Compose containers and volumes..." -ForegroundColor Cyan
    docker compose down -v
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[ERROR] Failed to reset Docker Compose volumes." -ForegroundColor Red
        exit 1
    }

    Write-Host "[INFO] Recreating clean local stack..." -ForegroundColor Cyan
    docker compose up -d --wait
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[ERROR] Failed to start fresh Docker Compose stack." -ForegroundColor Red
        exit 1
    }

    Write-Host "[INFO] Running Alembic migrations from clean PostgreSQL..." -ForegroundColor Cyan
    docker compose exec -T backend alembic upgrade head
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[ERROR] Alembic migration failed on clean database." -ForegroundColor Red
        exit 1
    }

    if (-not $SkipSeed) {
        Write-Host "[INFO] Seeding local demo dataset..." -ForegroundColor Cyan
        docker compose exec -T backend python -m app.cli demo-seed
        if ($LASTEXITCODE -ne 0) {
            Write-Host "[ERROR] Demo seed failed after reset." -ForegroundColor Red
            exit 1
        }
    }

    Write-Host "`n[OK] Fresh local DeadlineX environment is ready. Start frontend with: .\scripts\dev-start.ps1" -ForegroundColor Green
} finally {
    Pop-Location
}
