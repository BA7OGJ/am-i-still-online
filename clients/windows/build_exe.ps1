# 打包 Windows 客户端为单文件 exe：clients/windows/dist/presence-client.exe
# 用法（在 clients 目录，使用共享虚拟环境）：
#   pwsh -File windows/build_exe.ps1
# 前置：.venv 已安装 core / windows 两个本地包与 pyinstaller、pystray、pillow。

$ErrorActionPreference = "Stop"

$clientsRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $clientsRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    throw "未找到虚拟环境：$python"
}

Push-Location $PSScriptRoot
try {
    & $python -m PyInstaller --noconfirm --clean presence-client.spec
    Write-Host "已生成：$PSScriptRoot\dist\presence-client.exe"
}
finally {
    Pop-Location
}
