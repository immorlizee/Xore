<#
.SYNOPSIS
    Xore 一键启动脚本：支持桌面客户端模式（默认）与纯浏览器模式，内置冲突清理与健康自检。
.PARAMETER Mode
    启动模式: desktop (默认，启动 Vite + Electron + 托管 FastAPI) 或 browser (纯浏览器模式)
.PARAMETER Detached
    是否在独立窗口中后台启动运行
#>
param(
    [ValidateSet("desktop", "browser")]
    [string]$Mode = "desktop",
    [switch]$Detached
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$DesktopDir = Join-Path $RepoRoot "desktop"
$BackendDir = Join-Path $RepoRoot "backend"
$PythonExe = Join-Path $BackendDir ".venv\Scripts\python.exe"

function Write-Step($msg) {
    Write-Host "[Xore Start] $msg" -ForegroundColor Cyan
}

function Write-Success($msg) {
    Write-Host "[Xore Start] $msg" -ForegroundColor Green
}

function Write-Warn($msg) {
    Write-Host "[Xore Start] $msg" -ForegroundColor Yellow
}

Write-Step "模式: $Mode | 工作目录: $RepoRoot"

# 1. 前置依赖检查
if (-not (Test-Path $PythonExe)) {
    throw "未找到 Python 虚拟环境: $PythonExe，请先在 backend 目录下配置虚拟环境。"
}
if (-not (Test-Path (Join-Path $DesktopDir "node_modules"))) {
    Write-Warn "desktop/node_modules 未就绪，正在尝试 npm install ..."
    Push-Location $DesktopDir
    try { npm install } finally { Pop-Location }
}

# 2. 预先停止残留旧进程，避免端口冲突
$stopScript = Join-Path $PSScriptRoot "stop.ps1"
if (Test-Path $stopScript) {
    & $stopScript -Quiet
}

# 3. 按模式启动
if ($Mode -eq "browser") {
    $browserScript = Join-Path $PSScriptRoot "start-browser-mode.ps1"
    Write-Step "正在以纯浏览器模式启动 (FastAPI + React SPA) ..."
    if ($Detached) {
        Start-Process powershell -ArgumentList "-NoExit", "-ExecutionPolicy", "Bypass", "-File", "`"$browserScript`""
    } else {
        & $browserScript
    }
    exit 0
}

# Desktop 模式
Write-Step "正在启动桌面客户端开发环境 (Vite 5173 + Electron + FastAPI 8765) ..."
if ($Detached) {
    Start-Process powershell -ArgumentList "-NoExit", "-ExecutionPolicy", "Bypass", "-Command", "Set-Location `"$DesktopDir`"; npm run dev"
} else {
    # 如果是在当前终端且未指定 Detached，启动独立开发进程并等待健康状态
    Start-Process powershell -ArgumentList "-NoExit", "-ExecutionPolicy", "Bypass", "-Command", "Set-Location `"$DesktopDir`"; npm run dev" -WindowStyle Normal
}

# 4. 等待服务就绪并自检
Write-Step "等待前端与后端服务就绪 (最多等待 25 秒)..."
$timeoutSeconds = 25
$startWait = Get-Date
$backendOk = $false
$frontendOk = $false

while (((Get-Date) - $startWait).TotalSeconds -lt $timeoutSeconds) {
    Start-Sleep -Seconds 1
    if (-not $frontendOk) {
        try {
            $fRes = Invoke-WebRequest -Uri "http://localhost:5173" -Method Get -UseBasicParsing -TimeoutSec 2 -ErrorAction SilentlyContinue
            if ($fRes -and $fRes.StatusCode -eq 200) {
                $frontendOk = $true
            }
        } catch {}
    }
    if (-not $backendOk) {
        try {
            $bRes = Invoke-RestMethod -Uri "http://127.0.0.1:8765/api/v1/health" -Method Get -TimeoutSec 2 -ErrorAction SilentlyContinue
            if ($bRes -and $bRes.status -eq "ok") {
                $backendOk = $true
            }
        } catch {}
    }
    if ($frontendOk -and $backendOk) {
        break
    }
}

Write-Host ""
Write-Host "==========================================================" -ForegroundColor Green
Write-Host "                Xore 项目启动状态报告                      " -ForegroundColor Green
Write-Host "==========================================================" -ForegroundColor Green
if ($frontendOk) {
    Write-Success "前端服务 (Vite)    : http://localhost:5173  [就绪 200 OK]"
} else {
    Write-Warn    "前端服务 (Vite)    : http://localhost:5173  [等待连接或启动中]"
}

if ($backendOk) {
    Write-Success "后端服务 (FastAPI) : http://127.0.0.1:8765  [就绪 OK]"
    try {
        $devRes = Invoke-RestMethod -Uri "http://127.0.0.1:8765/api/v1/health" -Method Get -TimeoutSec 2
        Write-Success "连接的真机设备     : $($devRes.connected_devices) 台"
    } catch {}
} else {
    Write-Warn    "后端服务 (FastAPI) : http://127.0.0.1:8765  [等待连接或启动中]"
}
Write-Success "桌面窗口与系统托盘 : 已拉起 Electron 桌面客户端窗口"
Write-Host "==========================================================" -ForegroundColor Green
Write-Host "提示：若需要停止服务，可运行 `scripts\stop.ps1` 或双击根目录 `stop.bat`。" -ForegroundColor Cyan
Write-Host ""
