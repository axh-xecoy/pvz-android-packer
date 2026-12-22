"""Isolated Wine comparison. Build a local bundle unless --serial is explicit."""
import argparse
import csv
import hashlib
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tarfile
import tempfile

from build import ASSETS
from summarize_wine import COUNTS, ORDERS, measure, rows

DEBS = {
    'wine-devel': '55af5efad0985c0d1e9ca84c8e5f721f112cd79dba3bce9cf949c0fdf72b473f',
    'wine-devel-i386': '2193384413f9361336bb317b9a59ac52f96cfabc767396342f1318ebe99495e3',
}
LIBS = 'ld-linux-aarch64.so.1 libc.so.6 libm.so.6 libresolv.so.2 libpthread.so.0 libdl.so.2 libutil.so.1 librt.so.1'
PE = 'ntdll kernelbase kernel32 apisetschema advapi32 msvcrt sechost ucrtbase win32u user32 gdi32 imm32'
UNIX = 'wine ntdll.so win32u.so ws2_32.so bcrypt.so crypt32.so nsiproxy.so secur32.so'
PREFIX = b'/data/data/com.winlator/files/rootfs'


def subset(archive, prefix, out, arch, libs=None):
    wanted = {'bin/wine', 'bin/wineserver', 'share/wine/wine.inf'}
    wanted.update(f'lib/wine/{arch}-unix/{s}' for s in UNIX.split())
    wanted.update(f'lib/wine/i386-windows/{s}.dll' for s in PE.split())
    if arch == 'x86_64':
        wanted.update(f'lib/wine/x86_64-windows/{s}.dll'
                      for s in (PE + ' wow64 wow64win wow64cpu').split())
    for item in archive:
        if not item.isfile():
            continue
        path = item.name.removeprefix('./')
        if libs and path in libs:
            target = libs[path]
        elif path.startswith(prefix):
            name = path[len(prefix):]
            if name not in wanted and not name.startswith('share/wine/nls/'):
                continue
            target = out/name
            if not target.resolve().is_relative_to(out.resolve()):
                raise ValueError(name)
        else:
            continue
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_bytes(archive.extractfile(item).read())
    return wanted


def relocate(path, old, new):
    data = path.read_bytes()
    if old not in data or len(new) > len(old):
        raise ValueError(f'Unexpected embedded root in {path}')
    path.write_bytes(data.replace(old, new.ljust(len(old), b'/')))


def stage(build, packages, out, remote):
    out.mkdir(parents=True, exist_ok=False)
    libs = {'usr/lib/'+name: out/name for name in LIBS.split()}
    libs['usr/lib/x86_64-linux-gnu/libgcc_s.so.1'] = out/'w/libgcc_s.so.1'
    with subprocess.Popen(['zstd', '-dcq', ASSETS/'rootfs.tzst'], stdout=subprocess.PIPE) as proc:
        with tarfile.open(fileobj=proc.stdout, mode='r|') as t:
            wanted_w = subset(t, 'opt/wine/', out/'w/wine', 'x86_64', libs)
        if proc.wait() or not all(p.is_file() for p in libs.values()):
            raise ValueError('Incomplete Winlator rootfs')
    for name, digest in DEBS.items():
        deb = packages/(name+'.deb')
        if hashlib.sha256(deb.read_bytes()).hexdigest() != digest:
            raise ValueError(f'Unexpected WineHQ package {deb}')
        # Windows ar can translate line endings when streaming binary data to stdout.
        with tempfile.TemporaryDirectory(dir=out) as scratch:
            subprocess.run(['ar', 'x', deb.resolve(), 'data.tar.xz'], cwd=scratch, check=True)
            with tarfile.open(Path(scratch)/'data.tar.xz', mode='r|xz') as t:
                wanted_p = subset(t, 'opt/wine-devel/', out/'p/wine', 'i386')
    for key, wanted in [('w', wanted_w), ('p', wanted_p)]:
        base = out/key
        if not all((base/'wine'/p).is_file() for p in wanted) or not (base/'wine/share/wine/nls').is_dir():
            raise ValueError(f'Incomplete Wine tree {base}')
        for name in ('elf32', 'pair', 'wait32.exe'):
            shutil.copyfile(build/name, base/name)
    winroot = (remote+'/w').encode()
    for name in ('bin/wineserver', 'lib/wine/x86_64-unix/ntdll.so', 'lib/wine/x86_64-unix/nsiproxy.so'):
        path = out/'w/wine'/name
        if name.endswith('nsiproxy.so') and PREFIX not in path.read_bytes():
            continue
        relocate(path, PREFIX, winroot)
    relocate(out/'libc.so.6', PREFIX+b'/tmp/shm/', winroot+b'/tmp/shm/')
    old = PREFIX + b'/lib/ld-linux-aarch64.so.1'
    new = (remote+'/ld-linux-aarch64.so.1').encode()
    data = (build/'build/box64').read_bytes()
    if data.count(old) != 1 or len(new) > len(old):
        raise ValueError('Unexpected Box64 interpreter')
    (out/'box64').write_bytes(data.replace(old, new.ljust(len(old), b'\0')))
    if (out/'p/wine/bin/wine').read_bytes()[:5] != b'\x7fELF\x01' or (out/'w/wine/bin/wine').read_bytes()[:5] != b'\x7fELF\x02':
        raise ValueError('Wrong loader class')


def collect(serial, build, bundle, root):
    if not re.fullmatch(r'/data/local/tmp/b32[0-9a-f]{10}', root):
        raise ValueError('Unexpected lab path')

    def adb(*args, timeout=30):
        return subprocess.check_output(['adb', '-s', serial, *args], timeout=timeout).decode(errors='replace')

    def shell(cmd):
        return adb('shell', f'set -e; cd {root}; {cmd}').replace('\r', '')

    def run(config, trace=False):
        key = 'p' if config == 'p' else 'w'
        sync = config == 'e'
        arch = 'win32' if key == 'p' else 'wow64'
        output = shell(f'''cd {key}
ulimit -c 0
export LAB_WINE_TEMP=$PWD/tmp HOME=$PWD/home TMPDIR=$PWD/tmp XDG_CACHE_HOME=$PWD/home
export LD_LIBRARY_PATH=$PWD/.. BOX64_LD_LIBRARY_PATH=$PWD BOX64_PATH=$PWD:$PWD/wine/bin
export BOX64_NORCFILES=1 BOX64_DYNACACHE=0 BOX64_NOPERSONA32BITS=1 BOX64_LOG=0
export WINEPREFIX=$PWD/home/p WINESERVER=$PWD/wine/bin/wineserver WINELOADER=$PWD/wine/bin/wine
export WINEDLLOVERRIDES=wineboot.exe=d WINEARCH={arch} WINEDEBUG={'+server' if trace else '-all'} WINEESYNC={int(sync)}
timeout -k 1 12 ../ld-linux-aarch64.so.1 --library-path .. ./pair >probe.log 2>&1
grep -q '^#arch={'win32' if key == 'p' else 'win64'}' home/p/system.reg
cat probe.log''')
        if ('esync: up and running.' in output) != sync or 'private channel accepted' not in output:
            raise ValueError(f'Unexpected Wine startup for {config}')
        return output

    if adb('shell', 'getprop ro.product.cpu.abilist').find('arm64-v8a') < 0:
        raise ValueError('Requires ARM64')
    adb('shell', 'mkdir -m 700 '+root)
    try:
        adb('push', '-z', 'lz4', str(bundle)+'/.', root+'/', timeout=90)
        shell('chmod 700 ld-linux* box64; mkdir -p w/tmp/shm')
        for key, arch in [('p', 'i386'), ('w', 'x86_64')]:
            shell(f'''cd {key}
ln -s ../box64 box64
chmod 700 wine/bin/* wine/lib/wine/*-unix/* pair elf32
mkdir -p tmp home/p/drive_c/windows/system32 home/p/dosdevices
ln -s ../drive_c home/p/dosdevices/c:
ln -s "$PWD" home/p/dosdevices/z:
cp wine/lib/wine/{arch}-windows/* home/p/drive_c/windows/system32/
cp wait32.exe home/p/drive_c/''')
        shell('cd w; mkdir home/p/drive_c/windows/syswow64; cp wine/lib/wine/i386-windows/* home/p/drive_c/windows/syswow64/')
        smoke = shell('cd p; LD_LIBRARY_PATH=$PWD/.. HOME=$PWD/home BOX64_NORCFILES=1 '
                      'BOX64_NOPERSONA32BITS=1 BOX64_DYNACACHE=0 timeout 8 ./box64 ./elf32')
        if 'pthread-tls-ok' not in smoke:
            raise ValueError('i386 ABI smoke test failed')
        for k in 'pwe':
            list(rows(run(k), 'wait', 0, k))
        for kind in COUNTS:
            if kind == 'clock':
                for k in 'pw':
                    adb('push', str(build/'clock32.exe'), root+'/'+k+'/home/p/drive_c/wait32.exe')
            data = []
            for cycle, order in enumerate(ORDERS):
                for k in order:
                    data.extend(rows(run(k), kind, cycle, k))
            path = bundle.parent/(bundle.name+'-'+kind+'.csv')
            with path.open('x', newline='', encoding='ascii') as f:
                writer = csv.writer(f, lineterminator='\n')
                writer.writerow('cycle config round mode count ticks frequency'.split())
                writer.writerows(data)
            measure(path, kind)
            if kind == 'wait':
                for k in 'pwe':
                    log = run(k, trace=True)
                    list(rows(log, kind, 0, k))
                    windows = [s.split('pe32 ticks=', 1)[0] for s in log.split('mode=1')[1:]]
                    counts = [(w.count('select( flags='), w.count('select() = TIMEOUT')) for w in windows]
                    print(k, counts)
                    if counts != [(0, 0) if k == 'e' else (512, 512)] * 6:
                        raise ValueError('Unexpected server trace')
    finally:
        if adb('shell', 'realpath '+root).strip() != root:
            raise RuntimeError('Unexpected test directory')
        adb('shell', f'rm -rf {root} && test ! -e {root}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    for arg in ('build', 'packages', 'out'):
        parser.add_argument(arg, type=Path)
    parser.add_argument('--serial', help='Run on this adb device and remove the temporary tree')
    args = parser.parse_args()
    remote = '/data/local/tmp/b32'+secrets.token_hex(5)
    stage(args.build, args.packages, args.out, remote)
    if args.serial:
        collect(args.serial, args.build, args.out, remote)
