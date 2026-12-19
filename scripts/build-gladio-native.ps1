# Build the glibc/AArch64 gladio client without WSL. Does not deploy or replace assets.
param(
    [string]$CrossRoot = (Join-Path $PSScriptRoot '..\tmp\gladio-build'),
    [string]$Ndk = '',
    [string]$Output = '',
    [switch]$Portable
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
if (-not $Ndk) {
    $sdk = if ($env:ANDROID_HOME) { $env:ANDROID_HOME } else { $env:ANDROID_SDK_ROOT }
    if (-not $sdk) { throw 'Set ANDROID_HOME or specify -Ndk for this standalone client build.' }
    $Ndk = Join-Path $sdk 'ndk/29.0.13846066'
}
$source = Join-Path $repo 'gladio'
$clang = Join-Path $Ndk 'toolchains\llvm\prebuilt\windows-x86_64\bin\clang.exe'
$sysroot = Join-Path $CrossRoot 'sysroot'
$lib = Join-Path $sysroot 'usr\aarch64-linux-gnu\lib'
if (-not $Output) { $Output = Join-Path $repo 'artifacts\gladio-native\libGL.so.1.7.0' }
foreach ($required in @($clang, "$lib\libc.so.6", "$lib\libc_nonshared.a", "$sysroot\usr\aarch64-linux-gnu\include\stdio.h")) {
    if (-not (Test-Path $required)) { throw "Missing cross dependency: $required" }
}
New-Item -ItemType Directory -Path (Split-Path -Parent $Output) -Force | Out-Null
$flags = @('--target=aarch64-linux-gnu', '-fuse-ld=lld', '-O2', '-g', '-fno-omit-frame-pointer',
    '-fPIC', '-shared', '-nostdlib', '-DGL_GLEXT_PROTOTYPES', '-Wall', '-Wno-unused-function',
    '-Wno-incompatible-pointer-types-discards-qualifiers',
    '-isystem', "$sysroot\usr\aarch64-linux-gnu\include", '-isystem', "$sysroot\usr\include",
    '-I', "$source\include", '-Wl,-soname,libGL.so',
    '-o', $Output)
if ($Portable) {
    $flags += @('-DWINLATOR_REQUIRE_SOCKET_ENV', '-Wl,-rpath,$ORIGIN')
}
else {
    $flags += '-Wl,-rpath,/data/data/com.winlator/files/rootfs/lib'
}
$sources = @('main', 'gl_calls', 'glx_calls', 'arrays', 'ring_buffer', 'gl_buffer', 'gl_vao') |
    ForEach-Object { Join-Path $source "src\$_.c" }
& $clang @flags @sources "$lib\libc.so.6" "$lib\libc_nonshared.a"
if ($LASTEXITCODE -ne 0) { throw "gladio clang failed: $LASTEXITCODE" }
Write-Host "Native gladio: $Output"
