<#
  打包 -> 装机 -> 启动 -> 抓 TSNETSPIKE 日志。用于快速迭代验证。

  用法：
     pwsh -File run-spike.ps1                      # x86_64（模拟器）
     pwsh -File run-spike.ps1 -Abi arm64-v8a       # 真机
     pwsh -File run-spike.ps1 -WaitSeconds 40 -Extra '-e authkey tskey-auth-xxx'
#>
param(
    [string]$Abi = 'x86_64',
    [string]$Serial = 'emulator-5554',
    [int]$WaitSeconds = 40,
    [string]$Extra = '',
    [switch]$SkipBuild
)

$ErrorActionPreference = 'Continue'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$tailnetDir = Split-Path -Parent $here
$adb = 'D:\Android\Sdk\platform-tools\adb.exe'
$apk = Join-Path $tailnetDir 'dist\tsspike.apk'

if (-not $SkipBuild) {
    & pwsh -NoLogo -NoProfile -NonInteractive -File (Join-Path $here 'build-harness.ps1') -Abi $Abi 2>&1 |
        Select-Object -Last 4
    if ($LASTEXITCODE -ne 0) { throw "build failed" }
}

& $adb -s $Serial install -r $apk 2>&1 | Select-Object -Last 1
& $adb -s $Serial shell am force-stop com.presence.tsspike 2>&1 | Out-Null
& $adb -s $Serial logcat -c 2>&1 | Out-Null
& $adb -s $Serial logcat -G 16M 2>&1 | Out-Null
& $adb -s $Serial shell am start -n com.presence.tsspike/.MainActivity $Extra 2>&1 | Select-Object -Last 1

Write-Host "[run] 等待 $WaitSeconds 秒..."
Start-Sleep -Seconds $WaitSeconds
Write-Host "===== TSNETSPIKE ====="
& $adb -s $Serial logcat -d -s TSNETSPIKE 2>&1
Write-Host "===== Go panic / crash ====="
& $adb -s $Serial logcat -d -s Go:E AndroidRuntime:E libc:F DEBUG:E 2>&1 | Select-Object -Last 40
