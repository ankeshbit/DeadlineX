<#
.SYNOPSIS
    Starts the DeadlineX local development environment on Windows 11 (PowerShell).
.DESCRIPTION
    Starts PostgreSQL, Redis, Firebase Auth Emulator, Mailpit, FastAPI backend,
    Celery Worker, and Celery Beat via Docker Compose, waits for health checks,
    applies Alembic migrations, seeds idempotent fictional demo data, and launches
    the Vite frontend dev server.
#>
[CmdletBinding()]
param(
    [switch]$SkipSeed,
    [switch]$WithDemoSeed,
    [switch]$NoFrontend,
    [switch]$Build
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot

function Assert-CommandExists {
    param([string]$Name, [string]$HelpMessage)
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        Write-Host "[ERROR] Required command '$Name' was not found. $HelpMessage" -ForegroundColor Red
        exit 1
    }
}

try {
    Write-Host "`n=== DeadlineX Local Startup ===" -ForegroundColor Cyan

    Assert-CommandExists -Name "docker" -HelpMessage "Install Docker Desktop for Windows and ensure it is running."
    Assert-CommandExists -Name "node" -HelpMessage "Install Node.js 20+ (LTS) for the Vite frontend."
    Assert-CommandExists -Name "npm" -HelpMessage "Install Node.js 20+ (includes npm)."

    $prevPref = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    $null = docker info 2>&1
    $dockerOk = ($LASTEXITCODE -eq 0)
    $ErrorActionPreference = $prevPref
    if (-not $dockerOk) {
        Write-Host "[ERROR] Docker daemon is not running. Start Docker Desktop and wait for Engine Ready, then retry." -ForegroundColor Red
        exit 1
    }

    $EnvFile = Join-Path $RepoRoot ".env"
    $EnvExample = Join-Path $RepoRoot ".env.example"
    if (-not (Test-Path $EnvFile)) {
        if (-not (Test-Path $EnvExample)) {
            Write-Host "[ERROR] Missing both .env and .env.example at repository root." -ForegroundColor Red
            exit 1
        }
        Copy-Item $EnvExample $EnvFile
        Write-Host "[INFO] Created .env from .env.example for local development." -ForegroundColor Yellow
    } else {
        $dbLine = Get-Content $EnvFile | Where-Object { $_ -match '^DATABASE_URL=' } | Select-Object -First 1
        if ($dbLine -and ($dbLine -notmatch 'localhost|127\.0\.0\.1|@postgres:')) {
            Write-Host "[WARN] Your root .env DATABASE_URL points to a non-local database host." -ForegroundColor Yellow
            Write-Host "       Docker containers safely isolate to local postgres:5432, but direct host Python commands" -ForegroundColor Yellow
            Write-Host "       reading .env would target that host unless overridden. Use 'docker compose exec' or local .env URL." -ForegroundColor Yellow
        }
        $emuLine = Get-Content $EnvFile | Where-Object { $_ -match '^VITE_FIREBASE_USE_EMULATOR=' } | Select-Object -First 1
        if ($emuLine -and ($emuLine -notmatch '=true|=1')) {
            Write-Host "[WARN] VITE_FIREBASE_USE_EMULATOR is not 'true' in .env; frontend local auth expects Firebase Emulator." -ForegroundColor Yellow
        }
    }

    $FrontendModules = Join-Path $RepoRoot "frontend\node_modules"
    if (-not (Test-Path $FrontendModules)) {
        Write-Host "[INFO] Installing frontend npm dependencies..." -ForegroundColor Cyan
        npm --prefix (Join-Path $RepoRoot "frontend") install
        if ($LASTEXITCODE -ne 0) {
            Write-Host "[ERROR] Frontend dependency installation failed." -ForegroundColor Red
            exit 1
        }
    }

    Write-Host "[INFO] Starting Docker Compose services and waiting for health checks..." -ForegroundColor Cyan
    if ($Build) {
        docker compose up -d --build --wait
    } else {
        docker compose up -d --wait
    }
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[ERROR] One or more Docker services failed to become healthy. Run '.\scripts\dev-status.ps1' or 'docker compose logs' to inspect." -ForegroundColor Red
        exit 1
    }

    Write-Host "[INFO] Applying PostgreSQL migrations inside backend container..." -ForegroundColor Cyan
    docker compose exec -T backend alembic upgrade head
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[ERROR] Database migrations failed." -ForegroundColor Red
        exit 1
    }

    if (-not $SkipSeed) {
        Write-Host "[INFO] Bootstrapping catalog and legitimate public internship sources..." -ForegroundColor Cyan
        docker compose exec -T backend python -m app.cli bootstrap-sources
        if ($LASTEXITCODE -ne 0) {
            Write-Host "[ERROR] Source bootstrap failed." -ForegroundColor Red
            exit 1
        }
    }

    if ($WithDemoSeed) {
        Write-Host "[INFO] Seeding idempotent local demo data (-WithDemoSeed requested)..." -ForegroundColor Cyan
        docker compose exec -T backend python -m app.cli demo-seed
        if ($LASTEXITCODE -ne 0) {
            Write-Host "[ERROR] Local demo seeding failed." -ForegroundColor Red
            exit 1
        }
    }

    try {
        $health = Invoke-RestMethod -Uri "http://127.0.0.1:8000/healthz" -TimeoutSec 5
        $ready = Invoke-RestMethod -Uri "http://127.0.0.1:8000/readyz" -TimeoutSec 5
        if ($health.status -ne "ok" -or $ready.status -ne "ready") {
            throw "Unexpected health payload"
        }
    } catch {
        Write-Host "[ERROR] Backend API failed readiness check at http://127.0.0.1:8000/readyz: $($_.Exception.Message)" -ForegroundColor Red
        exit 1
    }

    Write-Host "`n=== DeadlineX Local Services Ready ===" -ForegroundColor Green
    Write-Host "  Frontend App        : http://localhost:5173"
    Write-Host "  Backend API         : http://localhost:8000"
    Write-Host "  API Interactive Docs: http://localhost:8000/docs"
    Write-Host "  Readiness Check     : http://localhost:8000/readyz"
    Write-Host "  Firebase Emulator UI: http://localhost:4000/auth"
    Write-Host "  Mailpit Email Inbox : http://localhost:8025"
    Write-Host "`nTips for local founder testing:" -ForegroundColor Cyan
    Write-Host "  - Verify a registered student's email via Firebase Emulator UI (http://localhost:4000/auth)"
    Write-Host "    or inspect verification links via: Invoke-RestMethod http://localhost:9099/emulator/v1/projects/deadlinex-local/oobCodes"
    Write-Host "  - Promote a synced account to Admin:"
    Write-Host "    docker compose exec -T backend python -m app.cli promote-admin <your-email>"
    Write-Host "  - Check full status anytime: .\scripts\dev-status.ps1"
    Write-Host "  - Stop all services cleanly: .\scripts\dev-stop.ps1`n"

    if ($NoFrontend) {
        Write-Host "[INFO] -NoFrontend specified; backend stack is up and verified." -ForegroundColor Yellow
        exit 0
    }

    $staleConns = Get-NetTCPConnection -LocalPort 5173 -State Listen -ErrorAction SilentlyContinue
    if ($staleConns) {
        $stalePids = $staleConns | Select-Object -ExpandProperty OwningProcess -Unique
        foreach ($procId in $stalePids) {
            if ($procId -gt 0) {
                Write-Host "[INFO] Stopping stale listener on port 5173 (PID $procId)..." -ForegroundColor Yellow
                Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
            }
        }
    }

    Write-Host "[INFO] Starting Vite frontend dev server on http://localhost:5173 (Ctrl+C to stop frontend)..." -ForegroundColor Cyan
    npm --prefix (Join-Path $RepoRoot "frontend") run dev
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
