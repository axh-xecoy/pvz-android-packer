# 检查构建环境是否满足 Winlator 11.2 的要求
# 用法: pwsh -File scripts\check-env.ps1

$ErrorActionPreference = 'SilentlyContinue'
$sdk = $env:ANDROID_HOME
if (-not $sdk) { $sdk = 'C:\DevKit\Android' }

function Row($name, $ok, $detail) {
    $mark = if ($ok) { '[ OK ]' } else { '[MISS]' }
    "{0} {1,-22} {2}" -f $mark, $name, $detail
}

Write-Host "SDK root: $sdk"
if (-not (Test-Path $sdk)) { Write-Host "[MISS] SDK 目录不存在"; exit 1 }

Row 'platform android-35' (Test-Path "$sdk\platforms\android-35") `
    ((Get-ChildItem "$sdk\platforms" -Directory | Select-Object -ExpandProperty Name) -join ', ')

Row 'build-tools 35' (Test-Path "$sdk\build-tools\35.0.0") `
    ((Get-ChildItem "$sdk\build-tools" -Directory | Select-Object -ExpandProperty Name) -join ', ')

Row 'ndk 24.0.8215888' (Test-Path "$sdk\ndk\24.0.8215888") `
    ((Get-ChildItem "$sdk\ndk" -Directory | Select-Object -ExpandProperty Name) -join ', ')

Row 'cmake 3.22.1' (Test-Path "$sdk\cmake\3.22.1") `
    ((Get-ChildItem "$sdk\cmake" -Directory | Select-Object -ExpandProperty Name) -join ', ')

# JDK：AGP 8.4.2 + Gradle 8.14.x 支持 17–21，不支持 25
$jdks = @()
foreach ($base in @('C:\Program Files\BellSoft', 'C:\Program Files\Eclipse Adoptium')) {
    $jdks += Get-ChildItem $base -Directory | Where-Object Name -match 'JDK|jdk' | Select-Object -ExpandProperty FullName
}
$has21 = $jdks | Where-Object { $_ -match '21' }
Row 'JDK 21 可用' ([bool]$has21) ($(if ($has21) { $has21 -join ', ' } else { '仅检测到: ' + ($jdks -join ', ') }))

Write-Host ''
Write-Host '补齐命令：'
Write-Host '  sdkmanager "platforms;android-35" "cmake;3.22.1" "ndk;24.0.8215888"'
Write-Host ''
Write-Host '构建时脚本会自动把 JAVA_HOME 切到 JDK 21（若当前是 25）。'
