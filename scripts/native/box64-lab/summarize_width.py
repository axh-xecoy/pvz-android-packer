"""Pair 32- and 64-bit guest samples of the same process and iteration."""
import csv
from statistics import median

from summarize import DATA, expected_count

PROFILES = ('box', 'return', 'sep', 'dirtyret')
TESTS = ('guard', 'inline', 'direct', 'one', 'rotate', 'nested', 'jumps', 'method')
COUNTS = (8192, 65536, 8192, 8192, 8192, 4096, 4096, 4096)


def digest():
    seed = 137
    result = 0
    for _ in range(128):
        seed = (1664525 * seed + 1013904223) % (1 << 32)
        x = seed if seed >> 31 else 0
        d = x
        for _ in range(16):
            d = (((d << 3) | (d >> 29)) ^ x) & 0xffffffff
        result += d
    return result


def load(path):
    expected = (expected_count(), 128, 128, 128, 128, 128, 128, digest())
    samples = {}
    with path.open(encoding='ascii', newline='') as src:
        for row in csv.DictReader(src):
            profile = row.pop('profile')
            r = {k: int(v) for k, v in row.items()}
            m = r['mode']
            key = r['cycle'], profile, m, r['round']
            if key in samples or min(r.values()) < 0 or not 0 <= m < 16:
                raise ValueError(f'Unexpected sample {key}')
            n = COUNTS[m//2]
            if r['repeats'] != n or r['checksum'] != (expected[m//2]*n & 0xffffffff):
                raise ValueError(f'Incorrect result {key}')
            if not r['cpu_ns'] or not r['wall_ns']:
                raise ValueError(f'Empty measurement {key}')
            samples[key] = r['cpu_ns'] / n / (128 if m >= 2 else 1)
    cycles = range(1 + max(key[0] for key in samples))
    if set(samples) != {(i, p, m, r) for i in cycles for p in PROFILES
                        for m in range(16) for r in range(7)}:
        raise ValueError('Missing or extra records')
    return samples, cycles


def report(path):
    s, cycles = load(path)
    print(path.name, len(s), 'CPU ns per scan or one loop iteration')
    print('profile workload x86 x64 paired x86/x64; jumps = near far, both start in x86')
    for profile in PROFILES:
        for j, name in enumerate(TESTS):
            by_mode = []
            for i in cycles:
                pairs = [(s[i, profile, 2*j, r], s[i, profile, 2*j+1, r]) for r in range(1, 7)]
                by_mode.append((median(x for x,y in pairs), median(y for x,y in pairs),
                                median(x/y for x,y in pairs), median(y-x for x,y in pairs)))
            x, y, ratio, extra = map(median, zip(*by_mode))
            print(profile, name, f'{x:.3f} {y:.3f} {ratio:.3f}',
                  f'far-near {extra:.3f}' if name == 'jumps' else '')


if __name__ == '__main__':
    for model in ('any-an00', 'plc110'):
        report(DATA / (model + '-width.csv'))
