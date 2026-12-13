<#
  手搓一个最小 APK，用来在模拟器/真机上验证 tsnet AAR。
  —— 为什么不用 gradle：主代理正在同一工程上编译，跑 gradlew 会互相锁死，
     而且本 spike 的硬约束是不碰任何 build.gradle.kts / settings.gradle.kts。
     所以这里只用 build-tools 的 aapt2 / d8 / zipalign / apksigner + JDK 的 javac。

  用法（PowerShell 7）：
     pwsh -File build-harness.ps1                 # 默认 arm64 之外只打 x86_64（模拟器）
     pwsh -File build-harness.ps1 -Abi arm64-v8a
#>
param(
    [string]$Abi = 'x86_64',
    [string]$Aar = '',
    [string]$Out = '',
    [string]$Sdk = 'D:\Android\Sdk',
    [int]$MinSdk = 36,
    [int]$TargetSdk = 37
)

$ErrorActionPreference = 'Stop'

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$tailnetDir = Split-Path -Parent $here
if (-not $Aar) { $Aar = Join-Path $tailnetDir 'dist\tailnet.aar' }
if (-not $Out) { $Out = Join-Path $tailnetDir 'dist\tsspike.apk' }
$buildTools = Join-Path $Sdk 'build-tools\36.0.0'
$platformJar = Join-Path $Sdk 'platforms\android-37.0\android.jar'

foreach ($p in @($Aar, $platformJar, (Join-Path $buildTools 'aapt2.exe'))) {
    if (-not (Test-Path $p)) { throw "missing: $p" }
}

$work = Join-Path $env:TEMP ('tsspike-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Force -Path $work | Out-Null
Write-Host "[1/7] workdir $work"

# !!! 关键坑：aapt2.exe 无法处理非 ASCII 路径。
# 本工程在 D:\森林status\... 下，直接把 harness\res 或 AndroidManifest.xml 交给 aapt2
# 会得到 "failed to open directory/file"（中文系统上是 "系统找不到指定的文件 / 数据无效"）。
# 所以先把所有输入 stage 到纯 ASCII 的临时目录，再在那边执行。
Copy-Item (Join-Path $here 'res') (Join-Path $work 'res') -Recurse -Force
Copy-Item (Join-Path $here 'AndroidManifest.xml') (Join-Path $work 'AndroidManifest.xml') -Force
Copy-Item (Join-Path $here 'src') (Join-Path $work 'src') -Recurse -Force

# ---- 解 AAR：拿 classes.jar（Java API + go.* 运行时）和对应 ABI 的 .so ----
$aarDir = Join-Path $work 'aar'
Add-Type -AssemblyName System.IO.Compression.FileSystem
[System.IO.Compression.ZipFile]::ExtractToDirectory($Aar, $aarDir)
$soSrc = Join-Path $aarDir ("jni\$Abi\libgojni.so")
if (-not (Test-Path $soSrc)) { throw "AAR 里没有 $Abi 的 .so（需要 gomobile bind -target 里带对应 ABI）" }
Copy-Item (Join-Path $aarDir 'classes.jar') (Join-Path $work 'tailnet.jar')
Write-Host "[2/7] aar ok, so=$([math]::Round((Get-Item $soSrc).Length/1MB,2))MB abi=$Abi"

# ---- aapt2 link: 生成带资源表的 base apk ----
$genDir = Join-Path $work 'gen'
New-Item -ItemType Directory -Force -Path $genDir | Out-Null
# aapt2 分两步：compile 把 res/**/*.xml 编成 .flat，link 再打成资源表。
# 直接给 link 传原始 res 目录会报 "failed to open file / 数据无效"。
$resDir = Join-Path $work 'res'
$resZip = Join-Path $work 'res.zip'
& (Join-Path $buildTools 'aapt2.exe') compile --dir $resDir -o $resZip
if ($LASTEXITCODE -ne 0) { throw "aapt2 compile failed" }
$baseApk = Join-Path $work 'base.apk'
& (Join-Path $buildTools 'aapt2.exe') link `
    -o $baseApk `
    -I $platformJar `
    --manifest (Join-Path $work 'AndroidManifest.xml') `
    --java $genDir `
    --min-sdk-version $MinSdk `
    --target-sdk-version $TargetSdk `
    --auto-add-overlay `
    $resZip
if ($LASTEXITCODE -ne 0) { throw "aapt2 link failed" }
Write-Host "[3/7] aapt2 link ok"

# ---- javac ----
$classesDir = Join-Path $work 'classes'
New-Item -ItemType Directory -Force -Path $classesDir | Out-Null
$srcs = Get-ChildItem -Path (Join-Path $work 'src') -Recurse -Filter *.java | ForEach-Object { $_.FullName }
$genJava = Get-ChildItem -Path $genDir -Recurse -Filter *.java -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName }
$allSrc = @($srcs) + @($genJava)
& javac -encoding UTF-8 -source 1.8 -target 1.8 `
    -bootclasspath $platformJar `
    -classpath (Join-Path $work 'tailnet.jar') `
    -d $classesDir `
    $allSrc
if ($LASTEXITCODE -ne 0) { throw "javac failed" }
Write-Host "[4/7] javac ok ($($allSrc.Count) files)"

# ---- d8 -> classes.dex ----
$dexDir = Join-Path $work 'dex'
New-Item -ItemType Directory -Force -Path $dexDir | Out-Null
$classFiles = Get-ChildItem -Path $classesDir -Recurse -Filter *.class | ForEach-Object { $_.FullName }
# 注意：AAR 的 classes.jar 也必须喂给 d8，否则运行时 NoClassDefFoundError
# （javac 只把它当 classpath，不会把它打进 dex）。
& (Join-Path $buildTools 'd8.bat') --release --min-api $MinSdk --lib $platformJar --output $dexDir (Join-Path $work 'tailnet.jar') @classFiles
if ($LASTEXITCODE -ne 0) { throw "d8 failed" }
Write-Host "[5/7] d8 ok"

# ---- 组装 APK：base.apk + classes.dex + lib/<abi>/libgojni.so ----
$unsigned = Join-Path $work 'unsigned.apk'
Add-Type -AssemblyName System.IO.Compression
$zip = [System.IO.Compression.ZipFile]::Open($baseApk, [System.IO.Compression.ZipArchiveMode]::Update)
[System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, (Join-Path $dexDir 'classes.dex'), 'classes.dex') | Out-Null
$libEntry = "lib/$Abi/libgojni.so"
[System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, $soSrc, $libEntry, [System.IO.Compression.CompressionLevel]::NoCompression) | Out-Null
$zip.Dispose()
Copy-Item $baseApk $unsigned -Force
Write-Host "[6/7] packaged (lib/$Abi/libgojni.so)"

# ---- zipalign + 签名（debug keystore，第一次自动生成） ----
$aligned = Join-Path $work 'aligned.apk'
& (Join-Path $buildTools 'zipalign.exe') -f -p 4 $unsigned $aligned
if ($LASTEXITCODE -ne 0) { throw "zipalign failed" }

$ks = Join-Path $env:USERPROFILE '.android\debug-spike.keystore'
if (-not (Test-Path $ks)) {
    New-Item -ItemType Directory -Force -Path (Split-Path $ks) | Out-Null
    & keytool -genkeypair -v -keystore $ks -storepass android -keypass android `
        -alias spike -keyalg RSA -keysize 2048 -validity 10000 `
        -dname 'CN=tsnet spike, O=presence, C=CN' | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "keytool failed" }
    Write-Host "      debug keystore created at $ks"
}
New-Item -ItemType Directory -Force -Path (Split-Path $Out) | Out-Null
& (Join-Path $buildTools 'apksigner.bat') sign `
    --ks $ks --ks-pass pass:android --key-pass pass:android --ks-key-alias spike `
    --min-sdk-version $MinSdk `
    --out $Out $aligned
if ($LASTEXITCODE -ne 0) { throw "apksigner failed" }
Write-Host "[7/7] signed -> $Out ($([math]::Round((Get-Item $Out).Length/1MB,2))MB)"
