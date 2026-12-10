<#
.SYNOPSIS
    Dynamically detect local NVIDIA GPU / CUDA version and install the matching ONNX Runtime
    package (CUDA 13 / CUDA 12 / CUDA 11 / CPU fallback) into backend/.venv.
#>

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$PipExe = Join-Path $RepoRoot "backend\.venv\Scripts\pip.exe"

if (-not (Test-Path $PipExe)) {
    Write-Error "未找到 $PipExe，请先创建 backend\.venv 虚拟环境。"
    exit 1
}

$targetPkg = "onnxruntime"
$reason = "未检测到 NVIDIA GPU / nvidia-smi，使用跨平台 CPU 版 onnxruntime"

$nvidiaSmi = Get-Command "nvidia-smi" -ErrorAction SilentlyContinue
if ($nvidiaSmi) {
    try {
        $smiOut = (& $nvidiaSmi.Source 2>$null | Out-String)
        if ($smiOut -match "CUDA Version:\s*(\d+)\.(\d+)") {
            $major = [int]$Matches[1]
            $minor = [int]$Matches[2]
            if ($major -ge 13) {
                $targetPkg = "onnxruntime-gpu>=1.30.0"
                $reason = "检测到 CUDA $major.$minor，安装 CUDA 13 适配版 $targetPkg"
            } elseif ($major -eq 12) {
                $targetPkg = "onnxruntime-gpu==1.22.0"
                $reason = "检测到 CUDA $major.$minor，安装 CUDA 12 适配版 $targetPkg"
            } elseif ($major -eq 11) {
                $targetPkg = "onnxruntime-gpu==1.18.1"
                $reason = "检测到 CUDA $major.$minor，安装 CUDA 11 适配版 $targetPkg"
            } else {
                $targetPkg = "onnxruntime"
                $reason = "检测到较旧 CUDA $major.$minor，回退使用 CPU 版 onnxruntime"
            }
        }
    } catch {
        $targetPkg = "onnxruntime"
        $reason = "nvidia-smi 执行异常，安全回退至 CPU 版 onnxruntime"
    }
}

Write-Host "[Xore ONNX Adapt] $reason" -ForegroundColor Cyan

# Avoid conflicting CPU and GPU onnxruntime packages in the same venv
if ($targetPkg.StartsWith("onnxruntime-gpu")) {
    & $PipExe uninstall -y onnxruntime | Out-Null
} else {
    & $PipExe uninstall -y onnxruntime-gpu | Out-Null
}

& $PipExe install --no-input $targetPkg
Write-Host "[Xore ONNX Adapt] 完成: $targetPkg" -ForegroundColor Green
