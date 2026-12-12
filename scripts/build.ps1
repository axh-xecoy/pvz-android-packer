# 构建 pvzhe-for-android
# 用法: pwsh -File scripts\build.ps1 [-Config Debug|Release] [-Install]

param(
    [ValidateSet('Debug', 'Release')]
    [string]$Config = 'Debug',
    [switch]$Install
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$gradleRoot = Join-Path $root 'app'

if (-not (Test-Path (Join-Path $gradleRoot 'gradlew.bat'))) {
    throw "找不到 $gradleRoot\gradlew.bat —— app 子模块可能没拉下来（git submodule update --init --recursive）"
}

# AGP 8.4.2 + Gradle 8.14.x 不支持 JDK 25；本机装有 21，优先用它
function Get-JavaMajor($exe) {
    $line = (& $exe -version 2>&1 | Select-Object -First 1)
    if ("$line" -match '"(\d+)') { return [int]$Matches[1] } else { return 0 }
}

$jdk21 = 'C:\Program Files\BellSoft\LibericaJDK-21'
$currentJava = (Get-Command java -ErrorAction SilentlyContinue).Source
if ($jdk21 -and (Test-Path $jdk21) -and $currentJava) {
    if ((Get-JavaMajor $currentJava) -gt 21) {
        $env:JAVA_HOME = $jdk21
        Write-Host "JAVA_HOME -> $jdk21 (当前 JDK 过新，已切换)"
    }
}
if ($env:JAVA_HOME) { Write-Host "JAVA_HOME = $env:JAVA_HOME" }

$task = if ($Config -eq 'Release') { ':app:assembleRelease' } else { ':app:assembleDebug' }

Push-Location $gradleRoot
try {
    & .\gradlew.bat $task
    if ($LASTEXITCODE -ne 0) { throw "gradlew 失败，退出码 $LASTEXITCODE" }
}
finally { Pop-Location }

$outDir = Join-Path $gradleRoot "app\build\outputs\apk\$($Config.ToLower())"
$apk = Get-ChildItem $outDir -Filter *.apk -ErrorAction SilentlyContinue |
       Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $apk) { throw "没找到产物：$outDir" }

Write-Host "产物: $($apk.FullName)  ($([math]::Round($apk.Length/1MB,1)) MB)"

if ($Install) { & adb install -r $apk.FullName }
