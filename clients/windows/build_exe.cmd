@echo off
rem 打包 Windows 客户端为单文件 exe：clients\windows\dist\presence-client.exe
rem 用法（在任意目录双击或执行）：clients\windows\build_exe.cmd
rem 说明：.cmd 不受 PowerShell 执行策略限制；前置依赖见 build_exe.ps1 注释。
setlocal
set "HERE=%~dp0"
set "PY=%HERE%..\.venv\Scripts\python.exe"
if not exist "%PY%" (
    echo 未找到虚拟环境：%PY%
    exit /b 1
)
pushd "%HERE%"
"%PY%" -m PyInstaller --noconfirm --clean presence-client.spec
set "CODE=%ERRORLEVEL%"
popd
if not "%CODE%"=="0" exit /b %CODE%
echo 已生成：%HERE%dist\presence-client.exe
