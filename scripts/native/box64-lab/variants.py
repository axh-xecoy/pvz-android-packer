"""Offscreen 32-bit Box64 comparison on one explicitly selected adb device."""
import argparse
import csv
from pathlib import Path
import secrets
import subprocess
import time

from measure import ENV
from summarize import expected_count, REPEATS

BUILDS = ('box64', 'small-base', 'large-base', 'large-cmp', 'small-cmp')
LOOP_BUILDS = ('box64', 'small-cmp', 'small-loop')
CLUSTER_BUILDS = ('small-loop', 'small-cluster')
SPARSE_BUILDS = ('small-cluster', 'small-strip')
PAIR_BUILDS = ('small-strip', 'small-pair')
CALL_BUILDS = ('small-strip', 'small-early')
LANDING_BUILDS = ('small-pair', 'small-landing', 'pair-no-sep')
MEM_BUILDS = ('small-pair', 'small-mem', 'small-trace')
NONZERO = (0, 3, 13, 66, 280, 557, 559)
SIGNAL_BUILDS = ('box64', 'small-base', 'off-base', 'off-cmp', 'small-cmp')
LEAF_BUILDS = ('small-hoist8', 'small-leaf32', 'small-leaf32-byte')
STRING_BUILDS = ('small-hoist8', 'small-pvzbytes')
LIBS = ('ld-linux-aarch64.so.1', 'libc.so.6', 'libm.so.6', 'libresolv.so.2')
TESTS = ('flags', 'g16', 'g16384')
PREFIX = ENV + ' BOX64_DYNAREC_SEP=1 ./ld-linux-aarch64.so.1 --library-path .'


def validate(ns, rss):
    wanted = {(m, r) for m in range(8) for r in range(2, 8)} | {(5, 0), (7, 0), (7, 1)}
    if ns.keys() != wanted or not rss or rss < 0:
        raise ValueError('Missing timings or peak RSS')
    total = expected_count()
    for (mode, rep), (count, checksum, cpu, wall) in ns.items():
        expected = (total if mode < 5 else 128) * count
        repeats = REPEATS[mode] if rep >= 2 else (32 if mode == 5 else 1)
        if checksum != expected or count != repeats or min(cpu, wall) <= 0:
            raise ValueError(f'Invalid sample {mode}, {rep}')


def parse(text):
    ns, rss = {}, None
    for line in text.splitlines():
        if line.startswith('rss,'):
            if rss is not None:
                raise ValueError('Duplicate RSS')
            rss = int(line.split(',')[1])
        if not line.startswith('sample,'):
            continue
        mode, rep, count, checksum, cpu, wall = map(int, line.split(',')[1:])
        if (mode, rep) in ns:
            raise ValueError('Duplicate sample')
        ns[mode, rep] = (count, checksum, cpu, wall)
    validate(ns, rss)
    return ns, rss


def parse_queries(text):
    rows = {}
    for line in text.splitlines():
        if not line.startswith('sample,'):
            continue
        mode, rep, count, checksum, cpu, wall = map(int, line.split(',')[1:])
        if (mode, rep) in rows or count != 80 or checksum != 278917 * count or min(cpu, wall) <= 0:
            raise ValueError('Invalid dispatch sample')
        rows[mode, rep] = count, checksum, cpu, wall
    if rows.keys() != {(m, r) for m in range(3) for r in range(10)}:
        raise ValueError('Incomplete dispatch run')
    return rows


def parse_sparse(text):
    rows = {}
    for line in text.splitlines():
        if not line.startswith('sample,'):
            continue
        mode, slot, count, checksum, cpu, wall = map(int, line.split(',')[1:])
        density, rep = divmod(slot, 10)
        if (mode != 0 or not 0 <= density < len(NONZERO) or rep >= 8 or
                (density, rep) in rows or count != 8192 or checksum != count*NONZERO[density]
                or min(cpu, wall) <= 0):
            raise ValueError('Invalid sparse scan')
        rows[density, rep] = count, checksum, cpu, wall
    if len(rows) != len(NONZERO)*8:
        raise ValueError('Missing scan')
    return rows


def parse_calls(text):
    rows = {}
    for line in text.splitlines():
        if not line.startswith('sample,'):
            continue
        mode, rep, count, checksum, cpu, wall = map(int, line.split(',')[1:])
        if (not 0 <= mode < 5 or not 0 <= rep < 10 or (mode, rep) in rows
                or count != 16384 or checksum != 64 * count or min(cpu, wall) <= 0):
            raise ValueError('Invalid call sample')
        rows[mode, rep] = count, checksum, cpu, wall
    if len(rows) != 50:
        raise ValueError('Incomplete call run')
    return rows


def parse_strings(text):
    rows = {}
    for line in text.splitlines():
        if not line.startswith('sample,'):
            continue
        mode, rep, count, checksum, cpu, wall = map(int, line.split(',')[1:])
        length = (0, 7, 32, 127)[mode % 4]
        repeats = (131072, 32768, 65536)[mode // 4] if 0 <= mode < 12 else 0
        expected = length + 1 if mode < 4 else 2 if mode < 8 else 1
        if (not repeats or not 0 <= rep < 6 or (mode, rep) in rows or count != repeats
                or checksum != count * expected or min(cpu, wall) <= 0):
            raise ValueError('Invalid string comparison sample')
        rows[mode, rep] = (count, checksum, cpu, wall)
    if len(rows) != 72:
        raise ValueError('Incomplete string comparison')
    return rows


def collect(serial, out, runtime, dest, rounds, signal_pair=False, loop=False, cluster=False, zero_run=False,
            pair=False, early=False, mem=False, landing=False, scalar_landing=False, stream=None,
            leaf32=False, pvzbytes=False):
    if sum((loop, signal_pair, cluster, zero_run, pair, early, mem, landing, scalar_landing,
            bool(stream), leaf32, pvzbytes)) > 1:
        raise ValueError('Select one experiment')
    if pvzbytes:
        builds = STRING_BUILDS
        checks = ('flags', 'byte-test')
        workloads = ('strings',)
    elif leaf32:
        builds = LEAF_BUILDS
        checks = ('flags', 'byte-test', 'leaf-test')
        workloads = TESTS[1:]
    elif stream:
        if stream not in ('hoist8', 'exact8'):
            raise ValueError('Unknown scan profile')
        builds = ('small-landing', 'small-' + stream)
        checks = ('flags', 'edges', 'returns', 'dispatch', 'bounds', 'stop')
        workloads = ('sparse',)
    elif landing or scalar_landing:
        builds = LANDING_BUILDS if landing else ('small-strip', 'small-landing')
        checks = ('flags', 'edges', 'returns', 'dispatch', 'bounds')
        workloads = ('calls',)
    elif zero_run or pair or early:
        builds = CALL_BUILDS if early else PAIR_BUILDS if pair else SPARSE_BUILDS
        checks = ('flags', 'edges', 'dispatch', 'bounds')
        workloads = ('calls',) if early else ('sparse',)
    elif mem:
        builds = MEM_BUILDS
        checks = ('flags', 'memory-flags', 'edges', 'dispatch', 'memory-dispatch', 'bounds')
        workloads = ('query', 'sparse')
    elif cluster:
        builds = CLUSTER_BUILDS
        checks = ('flags', 'edges', 'dispatch')
        workloads = ('query',)
    else:
        builds = LOOP_BUILDS if loop else SIGNAL_BUILDS if signal_pair else BUILDS
        checks = ('flags', 'edges') if loop else ('flags',)
        workloads = TESTS[1:]
    files = [runtime / x for x in LIBS]
    files.extend((runtime if x == 'box64' else out) / x for x in builds + checks + workloads if x != 'pair-no-sep')
    if rounds <= 0 or dest.exists() or not dest.parent.is_dir() or not all(p.is_file() for p in files):
        raise ValueError('Check rounds, destination and required binaries')
    device = ['adb', '-s', serial]
    remote = '/data/local/tmp/box-variants-' + secrets.token_hex(8)
    start = time.monotonic()

    def shell(cmd, timeout=20):
        r = subprocess.run([*device, 'shell', cmd], capture_output=True,
                           encoding='utf8', errors='replace', timeout=timeout)
        if r.returncode:
            raise RuntimeError(f'{r.returncode} {cmd[-62:]} {r.stdout[-340:]} {r.stderr[-340:]}')
        return r.stdout

    shell('mkdir -m 700 ' + remote)
    cd = 'cd ' + remote + ' && '
    def guest(name, test):
        if name == 'pair-no-sep':
            return shell(f"{cd}{PREFIX.replace('SEP=1', 'SEP=0')} ./small-pair ./{test}")
        return shell(f'{cd}{PREFIX} ./{name} ./{test}')

    try:
        subprocess.run([*device, 'push', '-z', 'lz4', *files, remote+'/'], check=True, timeout=80)
        shell(cd + 'chmod 700 ' + ' '.join(p.name for p in files))
        for name in builds:
            for check in checks:
                guest(name, check)
                print(name, check, 'passed', flush=True)
        rows = []
        for cycle in range(rounds):
            # Rotate who runs first and alternate the two target layouts.
            order = builds[cycle % len(builds):] + builds[:cycle % len(builds)]
            if leaf32 and cycle // len(builds) % 2:
                order = order[::-1]
            for test in (workloads if cycle % 2 == 0 else workloads[::-1]):
                for name in order:
                    if time.monotonic() - start > 215:
                        raise TimeoutError('Device time budget exceeded')
                    output = guest(name, test)
                    if test == 'strings':
                        data, rss = parse_strings(output), ''
                    elif test == 'calls':
                        data, rss = parse_calls(output), ''
                    elif test == 'sparse':
                        data, rss = parse_sparse(output), ''
                    elif test == 'query':
                        data, rss = parse_queries(output), ''
                    else:
                        data, rss = parse(output)
                    rows.extend([cycle, test, name, mode, rep, *values, rss]
                                for (mode, rep), values in data.items())
            print('cycle', cycle+1, 'elapsed', round(time.monotonic()-start, 1), flush=True)
        with dest.open('x', encoding='ascii', newline='') as f:
            writer = csv.writer(f, lineterminator='\n')
            writer.writerow('cycle layout build mode round repeats checksum cpu_ns wall_ns rss_kib'.split())
            writer.writerows(rows)
    finally:
        shell(cd + 'rm -f ' + ' '.join(p.name for p in files) + ' && cd / && rmdir ' + remote)
        print('Removed', remote, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('serial')
    parser.add_argument('dest', type=Path)
    parser.add_argument('--out', type=Path, default=Path('tmp/bx'))
    parser.add_argument('--runtime', type=Path, default=Path('tmp/boxbench'))
    parser.add_argument('--rounds', type=int, default=5)
    parser.add_argument('--leaf32', action='store_true', help='Compare both i386 dispatch layouts and the byte combination.')
    parser.add_argument('--pvzbytes', action='store_true', help='Check i386 string scan and compare idioms.')
    parser.add_argument('--loop', action='store_true', help='Test the indexed guest and signed backedges.')
    parser.add_argument('--cluster', action='store_true', help='Compare forward equality dispatch.')
    parser.add_argument('--zero-run', action='store_true', help='Compare seven indexed scan densities.')
    parser.add_argument('--pair', action='store_true', help='Compare scalar scans with paired reads in ordinary memory.')
    parser.add_argument('--early', action='store_true', help='Measure direct-call slot scheduling.')
    parser.add_argument('--landing', action='store_true', help='Compare near return targets with and without secondary entries.')
    parser.add_argument('--scalar-landing', action='store_true', help='Compare scan before and after near return optimization.')
    parser.add_argument('--stream', choices=('exact8', 'hoist8'), help='Compare scalar scans and check every early exit.')
    parser.add_argument('--mem', action='store_true', help='Compare memory vs immediate lowering on top of pair.')
    parser.add_argument('--signal-pair', action='store_true',
                        help='Replace large builds with off-base and off-cmp built without BAD_SIGNAL.')
    args = parser.parse_args()
    collect(args.serial, args.out, args.runtime, args.dest, args.rounds, args.signal_pair, args.loop,
            args.cluster, args.zero_run, args.pair, args.early, args.mem, args.landing, args.scalar_landing, args.stream,
            args.leaf32, args.pvzbytes)
