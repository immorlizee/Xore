<#
.SYNOPSIS
    Xore 一键重启脚本：先停止旧服务，然后重新启动前端、后端与桌面端。
.PARAMETER Mode
    启动模式: desktop (默认) 或 browser
#>
param(
    [ValidateSet("desktop", "browser")]
    [string]$Mode = "desktop"
)

$PSScriptDir = $PSScriptRoot
$StopScript = Join-Path $PSScriptDir "stop.ps1"
$StartScript = Join-Path $PSScriptDir "start.ps1"

Write-Host "[Xore Restart] 正在执行一键重启..." -ForegroundColor Cyan

& $StopScript

Write-Host "[Xore Restart] 等待 1.5 秒确保套接字释放..." -ForegroundColor Cyan
Start-Sleep -Milliseconds 1500

& $StartScript -Mode $Mode
