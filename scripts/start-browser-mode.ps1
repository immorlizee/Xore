<#
.SYNOPSIS
    Launch Xore in Browser-only Mode (FastAPI serving built React SPA + API/WS on one port).
.PARAMETER Port
    HTTP/WebSocket port to bind (default: 8765).
.PARAMETER Rebuild
    Force rebuild of desktop/frontend before starting FastAPI.
#>
param(
    [int]$Port = 8765,
    [switch]$Rebuild,
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$FrontendDir = Join-Path $RepoRoot "desktop\frontend"
$DistIndex = Join-Path $FrontendDir "dist\index.html"
$BackendDir = Join-Path $RepoRoot "backend"
$UvicornExe = Join-Path $BackendDir ".venv\Scripts\uvicorn.exe"

if ($Rebuild -or -not (Test-Path $DistIndex)) {
    Write-Host "[Xore] Building frontend production bundle in $FrontendDir ..." -ForegroundColor Cyan
    Push-Location $FrontendDir
    try {
        npm run build
        if ($LASTEXITCODE -ne 0) {
            throw "Frontend build failed with exit code $LASTEXITCODE"
        }
    }
    finally {
        Pop-Location
    }
}

if (-not (Test-Path $UvicornExe)) {
    throw "Backend virtualenv uvicorn not found at $UvicornExe"
}

$Env:XORE_FRONTEND_DIST = Join-Path $FrontendDir "dist"
$Url = "http://127.0.0.1:$Port"
Write-Host "[Xore] Starting Browser-only Mode at $Url ..." -ForegroundColor Green

if (-not $NoBrowser) {
    Start-Process $Url
}

Push-Location $BackendDir
try {
    & $UvicornExe app.main:app --host 127.0.0.1 --port $Port
}
finally {
    Pop-Location
}
