# Build the portable glibc/AArch64 Vortek client; never deploys it.
param(
    [string]$CrossRoot = (Join-Path $PSScriptRoot '..\tmp\gladio-build'),
    [string]$Ndk = '',
    [string]$Output = ''
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
if (-not $Ndk) {
    $sdk = if ($env:ANDROID_HOME) { $env:ANDROID_HOME } else { $env:ANDROID_SDK_ROOT }
    if (-not $sdk) { throw 'Set ANDROID_HOME or specify -Ndk for this standalone client build.' }
    $Ndk = Join-Path $sdk 'ndk/29.0.13846066'
}
$source = Join-Path $repo 'vortek'
$clang = Join-Path $Ndk 'toolchains\llvm\prebuilt\windows-x86_64\bin\clang.exe'
$sysroot = Join-Path $CrossRoot 'sysroot'
$lib = Join-Path $sysroot 'usr\aarch64-linux-gnu\lib'
# The generated protocol requires the bundled newer core declarations.
# The NDK supplies only the missing Vulkan platform headers via quote lookup.
$vulkanHeaders = Join-Path $repo 'winlator\app\src\main\cpp\vortekrenderer\include'
$vulkanPlatformHeaders = Join-Path $Ndk 'toolchains\llvm\prebuilt\windows-x86_64\sysroot\usr\include\vulkan'
if (-not $Output) { $Output = Join-Path $repo 'artifacts\packager-relocation\portable-vortek\libvulkan_vortek.so' }
foreach ($required in @($clang, "$lib\libc.so.6", "$lib\libc_nonshared.a", "$sysroot\usr\include\X11\Xlib.h")) {
    if (-not (Test-Path -LiteralPath $required -PathType Leaf)) { throw "Missing cross dependency: $required" }
}
New-Item -ItemType Directory -Path (Split-Path -Parent $Output) -Force | Out-Null
$flags = @('--target=aarch64-linux-gnu', '-fuse-ld=lld', '-O2', '-fPIC', '-shared', '-nostdlib',
    '-DWINLATOR_REQUIRE_SOCKET_ENV', '-DVK_USE_PLATFORM_XLIB_KHR', '-Wno-incompatible-pointer-types-discards-qualifiers',
    '-isystem', "$sysroot\usr\aarch64-linux-gnu\include", '-isystem', "$sysroot\usr\include",
    '-I', "$source\include", '-idirafter', $vulkanHeaders, '-iquote', $vulkanPlatformHeaders,
    '-idirafter', (Split-Path -Parent $vulkanPlatformHeaders),
    '-Wl,-soname,libvulkan_vortek.so', '-Wl,-rpath,$ORIGIN', '-o', $Output)
$sources = @('main', 'vulkan_calls', 'vk_object', 'vk_object_pool', 'arrays', 'descriptor_update_template', 'ring_buffer') |
    ForEach-Object { Join-Path $source "src\$_.c" }
& $clang @flags @sources "$lib\libc.so.6" "$lib\libc_nonshared.a"
if ($LASTEXITCODE -ne 0) { throw "vortek clang failed: $LASTEXITCODE" }
Write-Host "Portable Vortek: $Output"
