"""Compare packaged scan with two AOT kernels or two real Box64 JIT builds."""
import argparse
import csv
import hashlib
import itertools
from pathlib import Path
import secrets
import subprocess

from aot_region import SCAN_ELF
from variants import LIBS, PREFIX, parse_sparse


def collect(serial, out, runtime, dest, cycles, jit=None):
    commands = {'scan': PREFIX+' ./scan ./sparse', 'inline': './inline', 'split': './split'}
    files = [runtime/lib for lib in LIBS] + [out/'scan', out/'sparse']
    if jit:
        builds = ('scan', 'small-hoist8', 'small-split8')
        checks = ('flags', 'edges', 'returns', 'dispatch', 'bounds', 'stop', 'fault')
        commands = {key: f'{PREFIX} ./{key} ./sparse' for key in builds}
        files.extend(jit/key for key in (*builds[1:], *checks))
    else:
        files.extend([out/'inline', out/'split'])
    orders = list(itertools.permutations(commands))
    if cycles <= 0 or cycles % len(orders) or dest.exists() or not dest.parent.is_dir():
        raise ValueError('Use a new CSV destination, with cycles a positive multiple of six')
    if hashlib.sha256((out/'scan').read_bytes()).hexdigest() != SCAN_ELF:
        raise ValueError('Wrong scan runtime')
    if not all(f.is_file() for f in files):
        raise ValueError('Missing benchmark files')
    device = ['adb', '-s', serial]
    remote = '/data/local/tmp/aot-region-' + secrets.token_hex(8)

    def shell(cmd, dump=False):
        result = subprocess.run([*device, 'shell', cmd], check=True, capture_output=True,
                                encoding='utf8', errors='replace', timeout=30)
        return result.stdout + result.stderr if dump else result.stdout

    shell('mkdir -m 700 ' + remote)
    cd = 'cd ' + remote + ' && '
    names = ' '.join(f.name for f in files)
    rows = []
    try:
        subprocess.run([*device, 'push', '-z', 'lz4', *files, remote+'/'], check=True, timeout=80)
        shell(cd + 'chmod 700 ' + names)
        if jit:
            for key in builds:
                for check in checks[:-1]:
                    shell(f'{cd}{PREFIX} ./{key} ./{check}')
                for offset in range(8):
                    result = shell(f'{cd}{PREFIX} ./{key} ./fault {offset}')
                    if 'fault-ok' not in result.splitlines():
                        raise ValueError(f'Missing fault recovery result for {key} at {offset}')
                print(key, 'checks passed', flush=True)
            # Separate invocation, no diagnostic logging in the measured runs.
            from check_split import check as replay, extract
            dump = shell(cd + 'BOX64_LOG=1 BOX64_DYNAREC_DUMP=1 ' + commands['small-split8'], dump=True)
            print(replay(extract(dump)), 'JIT cases passed', flush=True)
        for cycle in range(cycles):
            for position, key in enumerate(orders[cycle % len(orders)]):
                data = parse_sparse(shell(cd + commands[key]))
                rows.extend([cycle, position, key, mode, rep, *values]
                            for (mode, rep), values in data.items())
            print('cycle', cycle+1, flush=True)
        with dest.open('x', encoding='ascii', newline='') as stream:
            writer = csv.writer(stream, lineterminator='\n')
            writer.writerow('cycle position build mode round repeats checksum cpu_ns wall_ns'.split())
            writer.writerows(rows)
    finally:
        shell(cd + 'rm -f ' + names + ' && cd / && rmdir ' + remote)
        print('Removed', remote, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('serial')
    parser.add_argument('out', type=Path)
    parser.add_argument('dest', type=Path)
    parser.add_argument('--runtime', type=Path, default=Path('tmp/boxbench'))
    parser.add_argument('--cycles', type=int, default=12)
    parser.add_argument('--jit', type=Path, help='Output directory of --experiment split8')
    opts = parser.parse_args()
    collect(opts.serial, opts.out, opts.runtime, opts.dest, opts.cycles, opts.jit)
