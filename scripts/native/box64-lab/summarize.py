"""Validate the isolated benchmark and summarize per-process medians."""
import csv
from pathlib import Path
from statistics import median

DATA = Path(__file__).resolve().parents[3] / 'docs/benchmarks'
PROFILES = ('native', 'box', 'small', 'return', 'flags')
REPEATS = (8192, 8192, 8192, 8192, 65536, 65536, 16384, 8192, 8192, 8192, 8192)


def expected_count():
    seed = 137
    total = 0
    for i in range(563):
        seed = (1664525 * seed + 1013904223) % (1 << 32)
        if i not in (265, 275, 294, 295):
            total += seed >> 31
    return total


def load(path):
    data = {}
    total = expected_count()
    with path.open(encoding='ascii', newline='') as f:
        for row in csv.DictReader(f):
            profile = row.pop('profile')
            r = {k: int(v) for k, v in row.items()}
            key = r['cycle'], profile, r['mode'], r['round']
            m = r['mode']
            if key in data or profile not in PROFILES or min(r.values()) < 0:
                raise ValueError(f'Unexpected row {key}')
            n = r['repeats']
            if not n or not r['cpu_ns'] or not r['wall_ns']:
                raise ValueError(f'Empty sample {key}')
            if r['checksum'] != n * (128 if 5 <= m <= 7 else total):
                raise ValueError(f'Checksum mismatch {key}')
            count = REPEATS[m] if r['round'] >= 2 else (32 if m == 5 else 1)
            if n != count:
                raise ValueError(f'Repeat mismatch {key}')
            data[key] = r['cpu_ns'] / n
    cycles = {k[0] for k in data}
    if not cycles or cycles != set(range(len(cycles))):
        raise ValueError('Incomplete cycles')
    keys = set()
    for c in cycles:
        for p in PROFILES:
            keys.update((c, p, m, r) for m, r in [(5, 0), (7, 0), (7, 1)])
            keys.update((c, p, m, r) for m in range(11 if p == 'native' else 8) for r in range(2, 8))
    if keys != data.keys():
        raise ValueError('Missing or extra samples')
    return data, cycles


def report(path):
    data, cycles = load(path)
    print(path.name, len(data), 'samples, CPU ns per scan or 128 calls')
    print('profile guarded reg plain both vector inline direct indirect replay sub_imm cmp_imm')
    print('last two columns in us: first and second visit to 128 distinct functions')
    for profile in PROFILES:
        def warm(mode, c):
            return median(data[c, profile, mode, r] for r in range(3, 8))
        steady = [median(warm(m, c) for c in cycles) for m in range(11 if profile == 'native' else 8)]
        cold = [median(data[c, profile, 7, r] for c in cycles) / 1000 for r in range(2)]
        print(profile, *(f'{t:.2f}' for t in steady), '|', *(f'{t:.2f}' for t in cold))
        if profile == 'native':
            savings = [100*(1-warm(10,c)/warm(8,c)) for c in cycles]
            print('paired reduction (%):', *(f'{t:.2f}' for t in savings), 'median', round(median(savings), 2))


if __name__ == '__main__':
    for model in ('any-an00', 'plc110'):
        report(DATA / (model + '-box64.csv'))
