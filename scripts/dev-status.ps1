<#
.SYNOPSIS
    Displays health status of all local DeadlineX services, workers, and ports.
#>
[CmdletBinding()]
param()

$ErrorActionPreference = "Continue"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot

function Test-HttpEndpoint {
    param([string]$Label, [string]$Url)
    $curlCmd = Get-Command "curl.exe" -ErrorAction SilentlyContinue
    if ($curlCmd) {
        $statusCode = & $curlCmd.Source -sS -o NUL -w "%{http_code}" --max-time 4 $Url 2>&1
        if ($LASTEXITCODE -eq 0 -and ($statusCode -match '^[23]\d\d$')) {
            Write-Host ("[OK]   {0,-28} {1} (HTTP {2})" -f $Label, $Url, $statusCode) -ForegroundColor Green
            return $true
        }
        $detail = if ($statusCode) { "HTTP/curl output: $statusCode" } else { "request failed (exit $LASTEXITCODE)" }
        Write-Host ("[DOWN] {0,-28} {1} ({2})" -f $Label, $Url, $detail) -ForegroundColor Red
        return $false
    }
    try {
        $resp = Invoke-WebRequest -Uri $Url -TimeoutSec 4 -UseBasicParsing -Headers @{ Connection = "close" }
        Write-Host ("[OK]   {0,-28} {1} (HTTP {2})" -f $Label, $Url, $resp.StatusCode) -ForegroundColor Green
        return $true
    } catch {
        Write-Host ("[DOWN] {0,-28} {1} ({2})" -f $Label, $Url, $_.Exception.Message) -ForegroundColor Red
        return $false
    }
}

try {
    Write-Host "`n=== DeadlineX Local Environment Status ===" -ForegroundColor Cyan

    $EnvFile = Join-Path $RepoRoot ".env"
    if (Test-Path $EnvFile) {
        $dbLine = Get-Content $EnvFile | Where-Object { $_ -match '^DATABASE_URL=' } | Select-Object -First 1
        if ($dbLine -and ($dbLine -notmatch 'localhost|127\.0\.0\.1|@postgres:')) {
            Write-Host "[WARN] .env DATABASE_URL points off-machine (Docker services still use local postgres:5432)." -ForegroundColor Yellow
        } else {
            Write-Host "[OK]   .env configuration          local DATABASE_URL detected" -ForegroundColor Green
        }
    } else {
        Write-Host "[WARN] .env missing (.\scripts\dev-start.ps1 will copy .env.example automatically)." -ForegroundColor Yellow
    }

    Write-Host "`n--- Docker Compose Containers ---" -ForegroundColor Cyan
    docker compose ps

    Write-Host "`n--- HTTP Service Probes ---" -ForegroundColor Cyan
    $null = Test-HttpEndpoint -Label "Frontend (Vite)" -Url "http://127.0.0.1:5173/"
    $null = Test-HttpEndpoint -Label "Backend Health (/healthz)" -Url "http://127.0.0.1:8000/healthz"
    $null = Test-HttpEndpoint -Label "Backend Ready (/readyz)" -Url "http://127.0.0.1:8000/readyz"
    $null = Test-HttpEndpoint -Label "Backend OpenAPI (/docs)" -Url "http://127.0.0.1:8000/docs"
    $null = Test-HttpEndpoint -Label "Firebase Auth Emulator" -Url "http://127.0.0.1:9099/"
    $null = Test-HttpEndpoint -Label "Firebase Emulator UI" -Url "http://127.0.0.1:4000/"
    $null = Test-HttpEndpoint -Label "Mailpit Inbox UI" -Url "http://127.0.0.1:8025/api/v1/info"

    Write-Host "`n--- Celery Worker Ping ---" -ForegroundColor Cyan
    docker compose exec -T worker celery -A app.workers.celery_app:celery_app inspect ping --timeout=5
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[DOWN] Celery worker ping failed (is deadlinex-worker running?)." -ForegroundColor Red
    }
} finally {
    Pop-Location
}
