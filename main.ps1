<#
.SYNOPSIS
    Single-command local launcher for MyRAG (FastAPI backend + Next.js frontend).
.EXAMPLE
    .\main.ps1
    .\main.ps1 -Lan
    .\main.ps1 -Prod -NoBrowser
#>

[CmdletBinding()]
param(
    [switch]$Lan,
    [switch]$Prod,
    [switch]$NoBrowser,
    [int]$ApiPort = 5055,
    [int]$WebPort = 3000
)

$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
$PythonExe = Join-Path $Root ".venv\Scripts\python.exe"
$FrontendDir = Join-Path $Root "frontend"

if (-not (Test-Path $PythonExe)) {
    Write-Error "Missing Python virtualenv at '$PythonExe'. Create it and install dependencies first."
    exit 1
}

if (-not (Test-Path (Join-Path $FrontendDir "node_modules"))) {
    Write-Host "[MyRAG] Installing frontend dependencies (npm install)..." -ForegroundColor Yellow
    Push-Location $FrontendDir
    try {
        & npm.cmd install
        if ($LASTEXITCODE -ne 0) {
            throw "npm install failed with exit code $LASTEXITCODE"
        }
    }
    finally {
        Pop-Location
    }
}

$ApiHost = if ($Lan) { "0.0.0.0" } else { "127.0.0.1" }
$WebHost = if ($Lan) { "0.0.0.0" } else { "localhost" }

$UvicornArgs = @("-m", "uvicorn", "myrag.api.main:app", "--host", $ApiHost, "--port", "$ApiPort")
if (-not $Prod) {
    $UvicornArgs += "--reload"
}

Write-Host "[MyRAG] Starting FastAPI backend on http://${ApiHost}:${ApiPort}..." -ForegroundColor Cyan
$ApiProc = Start-Process -FilePath $PythonExe -ArgumentList $UvicornArgs -WorkingDirectory $Root -NoNewWindow -PassThru

$Pushed = $false
try {
    $HealthUrl = "http://127.0.0.1:${ApiPort}/api/health"
    $Ready = $false
    for ($i = 0; $i -lt 30; $i++) {
        if ($ApiProc.HasExited) {
            throw "Backend exited early with code $($ApiProc.ExitCode)."
        }
        try {
            $resp = Invoke-WebRequest -Uri $HealthUrl -UseBasicParsing -TimeoutSec 2
            if ($resp.StatusCode -eq 200) {
                $Ready = $true
                break
            }
        }
        catch {
            Start-Sleep -Milliseconds 500
        }
    }

    if (-not $Ready) {
        Write-Warning "[MyRAG] Backend health probe timed out after 15s; continuing startup anyway."
    }
    else {
        Write-Host "[MyRAG] Backend healthy ($HealthUrl)" -ForegroundColor Green
    }

    $env:INTERNAL_API_URL = "http://127.0.0.1:${ApiPort}"

    if ($Prod -and -not (Test-Path (Join-Path $FrontendDir ".next"))) {
        Write-Host "[MyRAG] Building production Next.js bundle..." -ForegroundColor Yellow
        Push-Location $FrontendDir
        $Pushed = $true
        & npm.cmd run build
        if ($LASTEXITCODE -ne 0) {
            throw "Frontend production build failed with exit code $LASTEXITCODE"
        }
        Pop-Location
        $Pushed = $false
    }

    $UiUrl = "http://localhost:${WebPort}"
    Write-Host ""
    Write-Host "============================================================" -ForegroundColor DarkCyan
    Write-Host "  MyRAG running ($(if ($Prod) { 'PROD' } else { 'DEV' }))" -ForegroundColor Cyan
    Write-Host "  Backend API : http://${ApiHost}:${ApiPort}"
    Write-Host "  Frontend UI : $UiUrl $(if ($Lan) { '(LAN enabled)' } else { '' })"
    Write-Host "  Press Ctrl+C in this window to stop both servers." -ForegroundColor Yellow
    Write-Host "============================================================" -ForegroundColor DarkCyan
    Write-Host ""

    if (-not $NoBrowser) {
        Start-Job -ScriptBlock {
            param($Url)
            Start-Sleep -Seconds 2
            Start-Process $Url | Out-Null
        } -ArgumentList $UiUrl | Out-Null
    }

    Push-Location $FrontendDir
    $Pushed = $true
    if ($Prod) {
        & npm.cmd run start -- -H $WebHost -p $WebPort
    }
    else {
        & npm.cmd run dev -- -H $WebHost -p $WebPort
    }
}
finally {
    if ($Pushed) {
        Pop-Location
    }
    Get-Job | Remove-Job -Force -ErrorAction SilentlyContinue | Out-Null
    if ($null -ne $ApiProc -and -not $ApiProc.HasExited) {
        Write-Host "`n[MyRAG] Stopping backend process tree (PID $($ApiProc.Id))..." -ForegroundColor Yellow
        & taskkill /PID $ApiProc.Id /T /F 2>$null | Out-Null
    }
    Write-Host "[MyRAG] Stopped cleanly." -ForegroundColor Green
}
