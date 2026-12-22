"""Run a synthetic CPU comparison on one explicitly selected adb device."""
import argparse
import csv
import secrets
import subprocess
from pathlib import Path

FILES = ['native', 'guest', 'box64', 'ld-linux-aarch64.so.1', 'libc.so.6', 'libm.so.6', 'libresolv.so.2']
ENV = ('HOME=$PWD TMPDIR=$PWD XDG_CACHE_HOME=$PWD BOX64_NORCFILES=1 BOX64_DYNACACHE=0 '
       'BOX64_DYNAREC_DIRTY=2 BOX64_DYNAREC_SAFEFLAGS=1 BOX64_DYNAREC_FASTNAN=1 '
       'BOX64_DYNAREC_FASTROUND=1 BOX64_DYNAREC_X87DOUBLE=0 BOX64_DYNAREC_BIGBLOCK=3 '
       'BOX64_DYNAREC_STRONGMEM=0 BOX64_DYNAREC_FORWARD=512 BOX64_DYNAREC_CALLRET=1 '
       'BOX64_DYNAREC_WAIT=1 BOX64_DYNAREC_NATIVEFLAGS=1 BOX64_DYNAREC_WEAKBARRIER=2')
RUN = './ld-linux-aarch64.so.1 --library-path . ./box64 ./guest'
PROFILES = {'native': './native', 'box': ENV+' '+RUN,
            'small': ENV+' BOX64_DYNAREC_BIGBLOCK=0 '+RUN,
            'return': ENV+' BOX64_DYNAREC_CALLRET=0 '+RUN,
            'flags': ENV+' BOX64_DYNAREC_NATIVEFLAGS=0 '+RUN}


def collect(serial, out, rounds, width=False):
    files = FILES[1:] if width else FILES
    profiles = PROFILES
    if width:
        out = out / 'width'
        profiles = {'box': PROFILES['box'], 'return': PROFILES['return'],
                    'sep': ENV+' BOX64_DYNAREC_SEP=2 '+RUN,
                    'dirtyret': ENV+' BOX64_DYNAREC_CALLRET=2 '+RUN}
    if any(not (out/f).is_file() for f in files):
        raise FileNotFoundError('Build the selected benchmark first')
    device = ['adb', '-s', serial]
    remote = '/data/local/tmp/boxbench-' + secrets.token_hex(8)

    def shell(command):
        return subprocess.run([*device, 'shell', command], capture_output=True,
                              timeout=30, encoding='utf8', errors='replace')

    if shell(f'mkdir {remote}').returncode:
        raise RuntimeError('Cannot create temporary directory')
    try:
        subprocess.run([*device, 'push', *(out/f for f in files), remote+'/'], check=True, timeout=60)
        prefix = f'cd {remote} && '
        executables = 'guest box64 ld-linux-aarch64.so.1' + ('' if width else ' native')
        if shell(prefix+'chmod 700 '+executables).returncode:
            raise RuntimeError('Unable to prepare binaries')
        rows = []
        for cycle in range(rounds):
            order = list(profiles)
            if cycle % 2:
                order.reverse()
            for name in order:
                result = shell(prefix+profiles[name])
                text = result.stdout + '\n' + result.stderr
                samples = [s.split(',')[1:] for s in text.splitlines() if s.startswith('sample,')]
                print(cycle, name, result.returncode, len(samples), samples[0:3], flush=True)
                if result.returncode or len(samples) != (112 if width else 69 if name == 'native' else 51):
                    raise RuntimeError(text[:1000]+'...'+text[-400:])
                rows.extend([[cycle,name,*sample] for sample in samples])
        return rows
    finally:
        result = shell(prefix+'rm -f '+' '.join(files)+f' && cd / && rmdir {remote}')
        if result.returncode:
            raise RuntimeError(f'Check temporary directory {remote}: {result.stderr}')
        print('Removed', remote)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('serial')
    parser.add_argument('dest', type=Path)
    parser.add_argument('--out', type=Path, default=Path(__file__).resolve().parents[3] / 'tmp/boxbench')
    parser.add_argument('--cycles', type=int, default=6)
    parser.add_argument('--width', action='store_true')
    args = parser.parse_args()
    if args.cycles < 1:
        parser.error('At least one cycle is required')
    if args.dest.exists() or not args.dest.parent.is_dir():
        parser.error('Choose a new output file in an existing directory')
    rows = collect(args.serial, args.out, args.cycles, args.width)
    with args.dest.open('x', encoding='ascii', newline='') as f:
        writer = csv.writer(f, lineterminator='\n')
        writer.writerow(['cycle','profile','mode','round','repeats','checksum','cpu_ns','wall_ns'])
        writer.writerows(rows)
