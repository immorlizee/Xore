<#
.SYNOPSIS
    Xore 一键停止脚本：安全关闭桌面客户端、前端 Vite 与后端 FastAPI 进程并释放端口。
#>
param(
    [switch]$Quiet
)

$RepoRoot = Split-Path -Parent $PSScriptRoot
$DesktopElectronPath = Join-Path $RepoRoot "desktop\node_modules\electron"

function Write-Info($msg) {
    if (-not $Quiet) {
        Write-Host "[Xore Stop] $msg" -ForegroundColor Cyan
    }
}

function Write-Success($msg) {
    if (-not $Quiet) {
        Write-Host "[Xore Stop] $msg" -ForegroundColor Green
    }
}

Write-Info "正在检查并停止 Xore 项目相关服务..."

# 1. 释放端口 5173 (Vite) 与 8765 (FastAPI) 关联的进程
$targetPorts = @(5173, 8765)
foreach ($port in $targetPorts) {
    $connections = Get-NetTCPConnection -LocalPort $port -ErrorAction SilentlyContinue
    if ($connections) {
        $pids = $connections | Select-Object -ExpandProperty OwningProcess -Unique
        foreach ($procId in $pids) {
            if ($procId -gt 0) {
                try {
                    $p = Get-Process -Id $procId -ErrorAction SilentlyContinue
                    if ($p) {
                        Write-Info "正在关闭端口 $port 上的进程: $($p.ProcessName) (PID: $procId)"
                        Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
                    }
                } catch {}
            }
        }
    }
}

# 2. 终止与本项目相关的 Electron 进程
$electronProcs = Get-Process -Name "*electron*" -ErrorAction SilentlyContinue
foreach ($ep in $electronProcs) {
    try {
        $procPath = $ep.Path
        if ($procPath -and ($procPath -like "*Antigravity*desktop*" -or $procPath -like "*$DesktopElectronPath*")) {
            Write-Info "正在关闭 Xore Electron 客户端: PID $($ep.Id)"
            Stop-Process -Id $ep.Id -Force -ErrorAction SilentlyContinue
        } elseif (-not $procPath) {
            # 尝试通过 WMI 匹配命令行
            $wmi = Get-CimInstance Win32_Process -Filter "ProcessId = $($ep.Id)" -ErrorAction SilentlyContinue
            if ($wmi -and ($wmi.CommandLine -like "*xore*" -or $wmi.CommandLine -like "*Antigravity*desktop*")) {
                Write-Info "正在关闭 Xore Electron 客户端: PID $($ep.Id)"
                Stop-Process -Id $ep.Id -Force -ErrorAction SilentlyContinue
            }
        }
    } catch {}
}

# 3. 检查残留的 uvicorn 进程（由 backend/.venv 运行的）
$pythonProcs = Get-Process -Name "*python*" -ErrorAction SilentlyContinue
foreach ($pp in $pythonProcs) {
    try {
        $wmi = Get-CimInstance Win32_Process -Filter "ProcessId = $($pp.Id)" -ErrorAction SilentlyContinue
        if ($wmi -and $wmi.CommandLine -like "*app.main:app*") {
            Write-Info "正在关闭残留的 FastAPI 后端: PID $($pp.Id)"
            Stop-Process -Id $pp.Id -Force -ErrorAction SilentlyContinue
        }
    } catch {}
}

Start-Sleep -Milliseconds 800

# 4. 验证端口释放状态
$leftoverPorts = Get-NetTCPConnection -LocalPort 5173, 8765 -ErrorAction SilentlyContinue | Where-Object { $_.State -eq 'Listen' }
if ($leftoverPorts) {
    Write-Host "[Xore Stop] 警告：部分端口仍被占用，请稍后再试或检查占用程序。" -ForegroundColor Yellow
} else {
    Write-Success "Xore 项目所有前后端及桌面客户端服务已安全停止，端口 5173 / 8765 已完全释放！"
}
