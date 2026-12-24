"""Build and run the synthetic scene workloads on one selected Android device."""
import argparse
import csv
import lzma
from pathlib import Path
import secrets
from statistics import median
import subprocess

from build import HERE, stage
from measure import ENV


def build(tools, out):
    out.mkdir(parents=True, exist_ok=True)
    compiler = [tools/'clang.exe', '-O2', '-ffreestanding', '-fno-pic', '-fno-stack-protector',
                '-Wall', '-Wextra', '-Werror', '-fno-vectorize', '-fno-slp-vectorize',
                '-fno-unroll-loops', '-c']
    def run(*args):
        subprocess.run(args, cwd=out, check=True)

    ld = [tools/'ld.lld.exe', '-static', '-z', 'noexecstack', '-z', 'max-page-size=16384']
    run(*compiler, '--target=i386-linux-gnu', '-march=i686', HERE/'scene-kernels.c', '-o', 'i386.o')
    (out/'kernel.ld').write_text('SECTIONS { . = 0x800000; .text : { *(.entry) *(.text*) *(.rodata*) } }')
    run(*ld, '-T', 'kernel.ld', '--oformat=binary', 'i386.o', '-o', 'i386.bin')
    run('nasm', '-felf64', HERE/'scene-bridge.asm', '-o', 'bridge.o')
    run(*compiler, '--target=x86_64-linux-gnu', '-DSCENE_BENCH', HERE/'harness.c', '-o', 'main.o')
    run(*ld, '--section-start=.guest=0x800000', 'main.o', 'bridge.o', '-o', 'guest')
    run('nasm', '-felf64', HERE/'scene-byte.asm', '-o', 'byte-test.o')
    run(*ld, 'byte-test.o', '-o', 'byte-test')
    run(*compiler, '--target=aarch64-linux-gnu', '-DSCENE_BENCH', HERE/'harness.c', '-o', 'arm.o')
    run(*compiler, '--target=aarch64-linux-gnu', HERE/'scene-kernels.c', '-o', 'work.o')
    (out/'start.S').write_text('.global _start\n.text\n_start: bl run\n')
    run(*compiler, '--target=aarch64-linux-gnu', 'start.S', '-o', 'start.o')
    run(*ld, 'start.o', 'arm.o', 'work.o', '-o', 'native')
    (out/'scan').write_bytes(lzma.decompress((HERE/'prebuilt/box64-scan.xz').read_bytes()))
    stage(out, 'rootfs', {'./usr/lib/' + s for s in
                          ('ld-linux-aarch64.so.1', 'libc.so.6', 'libm.so.6', 'libresolv.so.2')})


def parse(output):
    samples = [tuple(map(int, line.split(',')[1:])) for line in output.splitlines()
               if line.startswith('sample,')]
    if len(samples) != 35 or {(m, r) for m, r, *_ in samples} != {
            (m, r) for m in range(5) for r in range(7)}:
        raise ValueError('Missing or duplicate samples: '+output[-400:])
    for m, _, count, check, cpu, wall in samples:
        if (count != (32, 2048, 128, 128, 128)[m] or min(cpu, wall) <= 0
                or check != (4275990624, 3667394560, 16384, 16384, 16384)[m]):
            raise ValueError('Invalid workload or duration')
    return samples


def summary(path):
    groups = {}
    with path.open(encoding='ascii') as f:
        for row in csv.DictReader(f):
            key = (row['profile'], int(row['cycle']))
            groups.setdefault(key, []).append('sample,' + ','.join(
                row[k] for k in ('mode', 'round', 'repeats', 'checksum', 'cpu_ns', 'wall_ns')))
    cycles = {n for _, n in groups}
    profiles = {p for p, _ in groups}
    if not cycles or len(groups) != len(cycles)*len(profiles):
        raise ValueError('Incomplete cycles')
    values = {k: parse('\n'.join(samples)) for k, samples in groups.items()}
    for mode in range(5):
        yield {p: median(median(cpu/count for m,r,count,_,cpu,_ in values[p,c]
                                if m == mode and r >= 2) for c in cycles) for p in sorted(profiles)}


def collect(serial, out, rounds, variants):
    device = ['adb', '-s', serial]
    remote = '/data/local/tmp/scene-cpu-'+secrets.token_hex(8)
    files = ['guest', 'native', 'scan', 'byte-test', 'ld-linux-aarch64.so.1', 'libc.so.6',
             'libm.so.6', 'libresolv.so.2', *variants]
    for name in files:
        if not (out/name).is_file():
            raise FileNotFoundError(out/name)
    def shell(cmd):
        return subprocess.check_output([*device, 'shell', cmd], text=True, timeout=60)

    shell('mkdir '+remote)
    rows = []
    try:
        subprocess.run([*device, 'push', *(out/f for f in files), remote+'/'], timeout=90, check=True)
        prefix = 'cd '+remote+' && '
        shell(prefix+'chmod 700 '+' '.join(files))
        expected = {}
        names = ['native', 'scan', *variants]
        for name in names[1:]:
            for flags in (0, 1):
                shell(prefix+ENV+f' BOX64_DYNAREC_NATIVEFLAGS={flags} '
                      f'./ld-linux-aarch64.so.1 --library-path . ./{name} ./byte-test')
                print(name, 'flags', flags, 'ok', flush=True)
        for cycle in range(rounds):
            n = cycle % len(names)
            for name in names[n:]+names[:n]:
                cmd = './native' if name == 'native' else (
                    ENV+' ./ld-linux-aarch64.so.1 --library-path . ./'+name+' ./guest')
                samples = parse(shell(prefix+cmd))
                for m, r, count, check, cpu, wall in samples:
                    if expected.setdefault(m, check) != check:
                        raise ValueError(f'Checksum mismatch for {name} mode {m}')
                    rows.append([cycle, name, m, r, count, check, cpu, wall])
                print(cycle, name, 'ok', flush=True)
    finally:
        shell(prefix+'rm -f '+' '.join(files)+' && cd / && rmdir '+remote)
        print('Removed', remote)
    return rows


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('out', type=Path, help='Working directory, or a results CSV with --summary')
    p.add_argument('--summary', action='store_true')
    p.add_argument('--build', type=Path, metavar='LLVM_BIN')
    p.add_argument('--serial')
    p.add_argument('--dest', type=Path)
    p.add_argument('--rounds', type=int, default=8)
    p.add_argument('--variant', action='append', choices=['baseline', 'byte'], default=[])
    args = p.parse_args()
    if args.summary:
        for m, values in enumerate(summary(args.out)):
            print(m, {p: round(ns, 2) for p,ns in values.items()})
        raise SystemExit()
    if args.build:
        build(args.build.resolve(), args.out.resolve())
    if args.serial:
        if not args.dest or args.dest.exists() or args.rounds < 1:
            p.error('Provide a new CSV path and positive round count')
        rows = collect(args.serial, args.out, args.rounds, args.variant)
        with args.dest.open('x', newline='', encoding='ascii') as file:
            writer = csv.writer(file, lineterminator='\n')
            writer.writerow('cycle,profile,mode,round,repeats,checksum,cpu_ns,wall_ns'.split(','))
            writer.writerows(rows)
