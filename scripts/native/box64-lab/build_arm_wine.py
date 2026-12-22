"""Stage a headless ARM64 Wine comparison in an empty directory. No adb calls."""
import argparse
import hashlib
from pathlib import Path
import shutil
import struct
import subprocess
import tarfile
import tempfile

from build_variants import HERE, run
from wine_ab import ASSETS, LIBS, PREFIX, PE, UNIX

RELEASE = '97eacf6da93a43e2d939dfea0a7e610847154d8a23e65bf5f3286bee5763c266'
GRAPHICS = 'ddraw wined3d glu32 opengl32 ole32 rpcrt4 combase version'


def wanted(arch):
    native = arch == 'aarch64'
    files = {'bin/wine', 'bin/wineserver', 'share/wine/wine.inf'}
    unix = set(UNIX.split()) | {'opengl32.so'}
    extras = 'wow64 wow64win '
    if native:
        unix.remove('bcrypt.so')
        unix.update(('libwow64fex.so', 'libarm64ecfex.so', 'wined3d.so'))
        extras += 'libwow64fex libarm64ecfex wowbox64'
    else:
        extras += 'wow64cpu'
    files.update(f'lib/wine/{arch}-unix/{s}' for s in unix)
    for m in ('i386', arch):
        names = PE + ' ' + GRAPHICS + (' ' + extras if m == arch else '')
        files.update(f'lib/wine/{m}-windows/{s}.dll' for s in names.split())
    return files


def unpack(stream, prefix, dest, needed, libraries):
    for item in stream:
        if not item.isfile():
            continue
        path = item.name.removeprefix('./')
        if path in libraries:
            target = libraries[path]
        elif path.startswith(prefix):
            name = path[len(prefix):]
            if name not in needed and not name.startswith('share/wine/nls/'):
                continue
            target = dest/name
            if not target.resolve().is_relative_to(dest.resolve()):
                raise ValueError(name)
        else:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('wb') as output:
            shutil.copyfileobj(stream.extractfile(item), output)


def runtime(archive, out):
    with archive.open('rb') as f:
        if hashlib.file_digest(f, 'sha256').hexdigest() != RELEASE:
            raise ValueError('Expected the Hangover 12.0-rc3 Debian 12 ARM64 release')
    a, x = wanted('aarch64'), wanted('x86_64')
    with tarfile.open(archive) as container, tempfile.TemporaryDirectory() as temp:
        for member in container:
            if not member.isfile() or not member.name.endswith('.deb'):
                continue
            deb = Path(temp)/'input.deb'
            with deb.open('wb') as f:
                shutil.copyfileobj(container.extractfile(member), f)
            run('ar', 'x', deb.name, 'data.tar.xz', cwd=temp)
            with tarfile.open(Path(temp)/'data.tar.xz', mode='r|xz') as t:
                unpack(t, 'usr/', out/'wine', a, {})
    libs = {'usr/lib/'+s: out/s for s in LIBS.split()+['libgcc_s.so.1']}
    libs['usr/lib/libstdc++.so.6.0.32'] = out/'libstdc++.so.6'
    libs['usr/lib/x86_64-linux-gnu/libgcc_s.so.1'] = out/'stock/libgcc_s.so.1'
    with subprocess.Popen(['zstd', '-dcq', ASSETS/'rootfs.tzst'], stdout=subprocess.PIPE) as proc:
        with tarfile.open(fileobj=proc.stdout, mode='r|') as t:
            unpack(t, 'opt/wine/', out/'stock/wine', x, libs)
        if proc.wait():
            raise ValueError('rootfs extraction failed')
    for path in [*(out/'wine'/s for s in a), *(out/'stock/wine'/s for s in x), *libs.values()]:
        if not path.is_file():
            raise FileNotFoundError(path)


def interpreter(path, loader):
    # Only change the staged ELF64 interpreter. Linux reads PT_INTERP by file offset.
    data = bytearray(path.read_bytes())
    if data[:6] != b'\x7fELF\x02\x01' or struct.unpack_from('<H', data, 18)[0] != 183:
        raise ValueError(path)
    start = struct.unpack_from('<Q', data, 32)[0]
    size, count = struct.unpack_from('<HH', data, 54)
    for i in range(start, start + size*count, size):
        if struct.unpack_from('<I', data, i)[0] != 3:
            continue
        off = struct.unpack_from('<Q', data, i+8)[0]
        n = struct.unpack_from('<Q', data, i+32)[0]
        if data[off:off+n] != b'/lib/ld-linux-aarch64.so.1\0':
            raise ValueError('Unexpected loader')
        new = loader + b'\0'
        struct.pack_into('<Q', data, i+8, len(data))
        struct.pack_into('<QQ', data, i+32, len(new), len(new))
        path.write_bytes(data+new)
        return
    raise ValueError('Missing PT_INTERP')


def relocate(out, remote):
    root = remote.encode()
    if len(root)+2 > len(PREFIX):
        raise ValueError('Lab root too long')
    loader = root+b'/ld-linux-aarch64.so.1'
    for p in ('bin/wine', 'bin/wineserver', 'lib/wine/aarch64-unix/wine'):
        interpreter(out/'wine'/p, loader)
    for p in ('libc.so.6', 'ld-linux-aarch64.so.1', 'libstdc++.so.6'):
        path = out/p
        path.write_bytes(path.read_bytes().replace(PREFIX, root.ljust(len(PREFIX), b'/')))
    for p in ('bin/wineserver', 'lib/wine/x86_64-unix/ntdll.so', 'lib/wine/x86_64-unix/nsiproxy.so'):
        path = out/'stock/wine'/p
        path.write_bytes(path.read_bytes().replace(PREFIX, (root+b'/w').ljust(len(PREFIX), b'/')))
    path = out/'stock/box64'
    old = PREFIX+b'/lib/ld-linux-aarch64.so.1'
    data = path.read_bytes()
    if data.count(old) != 1:
        raise ValueError('Unexpected Box64 build')
    path.write_bytes(data.replace(old, loader.ljust(len(old), b'\0')))


def compile_probes(build, tools, sysroot, out):
    cc, ld = tools/'clang.exe', tools/'ld.lld.exe'
    lib = sysroot/'lib'
    arm = [cc, '--target=aarch64-linux-gnu', '-isystem', sysroot/'include', '-I', HERE,
           '-nostdlib', '-fuse-ld=lld']
    run(*arm, '-shared', '-fPIC', '-O2', HERE/'arm_channel.c', build/'libs/libc.so',
        '-o', out/'libchannel.so')
    for source, name in [('pair', 'pair'), ('cpu_features', 'cpureg')]:
        run(*arm, '-DNATIVE_WINE', '-no-pie', lib/'crt1.o', lib/'crti.o', HERE/(source+'.c'),
            build/'libs/libc.so', lib/'libc_nonshared.a', lib/'crtn.o', '-o', out/name)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        run('nasm', '-fwin32', '-DPE32', HERE/'guest.asm', '-o', tmp/'cpu.obj')
        for source, name in [('pe_cpu', 'cpu'), ('pe_ddraw', 'dd'), ('pe_handoff', 'handoff')]:
            obj = tmp/(name+'.o')
            run(cc, '-target', 'i686-w64-windows-gnu', '-O2', '-ffreestanding', '-fno-stack-protector',
                '-Wall', '-Werror', '-c', HERE/(source+'.c'), '-o', obj)
            imports = subprocess.check_output([tools/'llvm-nm.exe', '--undefined-only',
                                                '--format=posix', obj], text=True)
            defs = [line.split()[0].removeprefix('__imp__') for line in imports.splitlines()
                    if line.startswith('__imp__')]
            (tmp/'k.def').write_text('LIBRARY kernel32.dll\nEXPORTS\n'+'\n'.join(defs)+'\n', encoding='ascii')
            run(tools/'llvm-dlltool.exe', '-m', 'i386', '-d', tmp/'k.def', '-k', '-l', tmp/'k.a')
            extra = [tmp/'cpu.obj'] if name == 'cpu' else []
            # Keep the assembly first to reproduce the measured guest block addresses.
            run(ld, '-m', 'i386pe', '--entry=_start', '--subsystem=console', *extra, obj,
                tmp/'k.a', '-o', out/(name+'.exe'))
    for source, dest in [('build/box64', 'stock/box64'), ('pair', 'stock/pair'),
                         ('wait32.exe', 'wait.exe'), ('clock32.exe', 'clock.exe')]:
        shutil.copyfile(build/source, out/dest)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    for arg in ('wine_lab_build', 'llvm_bin', 'sysroot', 'hangover_tar', 'out'):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    runtime(args.hangover_tar, args.out)
    compile_probes(args.wine_lab_build, args.llvm_bin, args.sysroot, args.out)
