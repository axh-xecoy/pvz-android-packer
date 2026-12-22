"""Explicitly selected device only. One temporary, headless, single-client lab."""
import argparse
import csv
from pathlib import Path
import secrets
import shutil
import subprocess
import tempfile

from arm_results import HEADER, ORDERS, TESTS, measure, parse
from build_arm_wine import relocate
from measure import ENV

TUNING = ' '.join(v for v in ENV.split() if v.startswith('BOX64_DYNAREC_')) + ' BOX64_DYNAREC_SEP=1'
MODULES = {'b': 'wowbox64.dll', 'f': 'libwow64fex.dll'}


def command(config, test, debug='-all'):
    exe = test.split('-')[0]
    if config == 'w':
        enter = 'cd stock'
        copy = f'cp ../{exe}.exe home/p/drive_c/wait32.exe'
        params = ('BOX64_NORCFILES=1 BOX64_DYNACACHE=0 BOX64_NOPERSONA32BITS=1 BOX64_LOG=0 '
                  'BOX64_LD_LIBRARY_PATH=$PWD BOX64_PATH=$PWD:$PWD/wine/bin WINEESYNC=1 '
                  'LD_LIBRARY_PATH=$PWD/..')
        if test == 'cpu-tuned':
            params += ' ' + TUNING
        start = '../ld-linux-aarch64.so.1 --library-path .. ./pair'
    else:
        enter = 'cd .'
        copy = f'cp {exe}.exe home/p/drive_c/wait32.exe'
        params = f'LD_LIBRARY_PATH=$PWD LD_PRELOAD=$PWD/libchannel.so HODLL={MODULES[config]}'
        start = './ld-linux-aarch64.so.1 --library-path . ./pair'
    return f'''{enter}
ulimit -c 0
{copy}
export HOME=$PWD/home TMPDIR=$PWD/tmp LAB_WINE_TEMP=$PWD/tmp XDG_CACHE_HOME=$PWD/home
export WINEARCH=wow64 WINEPREFIX=$PWD/home/p WINESERVER=$PWD/wine/bin/wineserver
export WINELOADER=$PWD/wine/bin/wine WINEDLLOVERRIDES=wineboot.exe=d WINEDEBUG={debug}
timeout -k 1 15 env {params} {start} >probe.log 2>&1 || {{ tail -12 probe.log >&2; exit 1; }}
cat probe.log'''


def collect(serial, build, out, handoff=False):
    root = '/data/local/tmp/arm' + secrets.token_hex(5)

    def adb(*args, timeout=30):
        data = subprocess.check_output(['adb', '-s', serial, *args], timeout=timeout)
        return data.decode(errors='replace').replace('\r', '')

    def shell(script):
        return adb('shell', f'set -e; cd {root}; {script}')

    if 'arm64-v8a' not in adb('shell', 'getprop ro.product.cpu.abilist'):
        raise ValueError('Requires an ARM64 device')
    out.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory() as temp:
        bundle = Path(temp)/'bundle'
        shutil.copytree(build, bundle)
        relocate(bundle, root)
        adb('shell', 'mkdir -m 700 '+root)
        try:
            adb('push', '-z', 'lz4', str(bundle)+'/.', root+'/', timeout=90)
            shell('chmod 700 pair cpureg ld-linux* stock/pair stock/box64; mkdir -p tmp/shm w/tmp/shm')
            for folder, arch in [('.', 'aarch64'), ('stock', 'x86_64')]:
                shell(f'''cd {folder}
chmod 700 wine/bin/* wine/lib/wine/*-unix/*
mkdir -p tmp home/p/drive_c/windows/system32 home/p/drive_c/windows/syswow64 home/p/dosdevices
ln -s ../drive_c home/p/dosdevices/c:
ln -s "$PWD" home/p/dosdevices/z:
cp wine/lib/wine/{arch}-windows/* home/p/drive_c/windows/system32/
cp wine/lib/wine/i386-windows/* home/p/drive_c/windows/syswow64/''')
            # No desktop or wineboot. FEX reads the host feature words from this test prefix.
            list(parse(shell(command('b', 'cpu')), 'cpu', 0, 'b'))
            shell('''grep -q '^#arch=win64' home/p/system.reg
./ld-linux-aarch64.so.1 --library-path . ./cpureg >cpu.reg
grep -q 'CP 4030' cpu.reg
cat cpu.reg >>home/p/system.reg''')
            for k in 'wbf':
                probe = shell(command(k, 'cpu', 'err+all,+loaddll'))
                list(parse(probe, 'cpu', 0, k))
                module = MODULES.get(k, 'wow64cpu.dll')
                if module not in probe:
                    raise ValueError(f'{module} was not loaded')
            if handoff:
                print(shell('if test -c /dev/ntsync; then echo ntsync-present; else echo ntsync-not-visible; fi'))
            for test in (['handoff'] if handoff else TESTS):
                result = []
                for cycle, order in enumerate(ORDERS):
                    for config in order:
                        result.extend(parse(shell(command(config, test)), test, cycle, config))
                path = out/f'{test}.csv'
                with path.open('x', newline='', encoding='ascii') as stream:
                    writer = csv.writer(stream, lineterminator='\n')
                    writer.writerow(HEADER)
                    writer.writerows(result)
                measure(path, test)
                print(test, len(result), 'checked samples', flush=True)
            if handoff:
                return
            for k in 'wbf':
                log = shell(command(k, 'wait', '+server'))
                list(parse(log, 'wait', 0, k))
                windows = [s.split('pe32 ticks=', 1)[0] for s in log.split('mode=1')[1:]]
                counts = [(w.count('select( flags='), w.count('select() = TIMEOUT')) for w in windows]
                print(k, counts)
                if counts != [(0, 0) if k == 'w' else (512, 512)] * 6:
                    raise ValueError('Unexpected server trace')
        finally:
            if adb('shell', 'realpath '+root).strip() != root:
                raise RuntimeError('Unexpected lab path')
            adb('shell', f'rm -rf {root} && test ! -e {root}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('serial')
    parser.add_argument('build', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--handoff', action='store_true', help='Only run the two-thread comparison')
    args = parser.parse_args()
    collect(args.serial, args.build, args.out, args.handoff)
