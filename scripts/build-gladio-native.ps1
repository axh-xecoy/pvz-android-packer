# Build the glibc/AArch64 gladio client without WSL. Does not deploy or replace assets.
# To rebuild the pvz-classic asset from the repository root:
# pwsh -File scripts/build-gladio-native.ps1 -ClassicArchive tmp/gladio-1.1-pvz1.tzst
# For a new revision update the asset, the cache suffix in XServerDisplayActivity,
# and its SHA-256 pin in pack_runtime.py together.
param(
    [string]$CrossRoot = (Join-Path $PSScriptRoot '..\tmp\gladio-build'),
    [string]$Ndk = '',
    [string]$Output = '',
    [string]$ClassicArchive = '',
    [switch]$Portable,
    [switch]$PacketMode,
    [switch]$LabPbuffer,
    [switch]$LabLowMap,
    [switch]$LabSwapTiming
)
$ErrorActionPreference = 'Stop'
if (($LabPbuffer -or $LabLowMap -or $LabSwapTiming) -and (!$Portable -or !$Output -or $ClassicArchive)) {
    throw 'Experimental ARM64 Wine builds require -Portable and an explicit -Output, without -ClassicArchive.'
}
if ($ClassicArchive -and $Portable) { throw 'The classic archive needs the relocatable Winlator prefix.' }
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
if ($PacketMode) { $flags += '-DPVZ_PACKET_MODE' }
if ($LabPbuffer) { $flags += '-DGLADIO_LAB_PBUFFER' }
if ($LabLowMap) { $flags += '-DGLADIO_LAB_LOW_MAP' }
if ($LabSwapTiming) { $flags += '-DGLADIO_LAB_SWAP_TIMING' }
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
if ($ClassicArchive) {
    $strip = Join-Path $Ndk 'toolchains\llvm\prebuilt\windows-x86_64\bin\llvm-strip.exe'
    @'
import hashlib, io, subprocess, sys, tarfile, tempfile
from pathlib import Path

strip, source, target = sys.argv[1:]
with tempfile.TemporaryDirectory() as work:
    lib = Path(work) / "libGL.so.1.7.0"
    subprocess.run([strip, "--strip-unneeded", "-o", lib, source], check=True)
    data = lib.read_bytes()
archive = io.BytesIO()
with tarfile.open(fileobj=archive, mode="w", format=tarfile.USTAR_FORMAT) as tar:
    entry = tarfile.TarInfo("./usr/lib/libGL.so.1.7.0")
    entry.mode, entry.size = 0o755, len(data)
    tar.addfile(entry, io.BytesIO(data))
packed = subprocess.check_output(["zstd", "-q", "-12", "-c"], input=archive.getvalue())
with open(target, "xb") as f:
    f.write(packed)
print(hashlib.sha256(packed).hexdigest(), target)
'@ | python -B - $strip $Output $ClassicArchive
    if ($LASTEXITCODE -ne 0) { throw 'Gladio archive creation failed' }
}
