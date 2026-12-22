"""Check both layouts and compare matched Box64 builds within each cycle."""
import argparse
import csv
from pathlib import Path
from statistics import median

from summarize import DATA
from variants import BUILDS, LOOP_BUILDS, SIGNAL_BUILDS, TESTS, validate


def load(path, builds=BUILDS):
    samples, peaks = {}, {}
    with path.open(encoding='ascii', newline='') as f:
        for row in csv.DictReader(f):
            key = int(row['cycle']), row['layout'], row['build']
            idx = int(row['mode']), int(row['round'])
            rss = int(row['rss_kib'])
            group = samples.setdefault(key, {})
            if idx in group or peaks.setdefault(key, rss) != rss:
                raise ValueError(f'Duplicate sample or inconsistent RSS {key} {idx}')
            group[idx] = tuple(int(row[k]) for k in ('repeats', 'checksum', 'cpu_ns', 'wall_ns'))
    cycles = range(len(samples) // (len(builds) * len(TESTS[1:])))
    if not cycles or samples.keys() != {(i, t, b) for i in cycles for t in TESTS[1:] for b in builds}:
        raise ValueError('Missing or unexpected build, layout or cycle')
    result = {}
    for key, group in samples.items():
        validate(group, peaks[key])
        times = [median(group[m, r][2] / group[m, r][0] for r in range(2, 8)) for m in range(8)]
        result[key] = times + [peaks[key] / 1024]
    return cycles, result


def report(path, signal_pair=False, loop=False):
    builds = LOOP_BUILDS if loop else SIGNAL_BUILDS if signal_pair else BUILDS
    cycles, result = load(path, builds)
    print(path.name, len(cycles), 'cycles')
    for layout in TESTS[1:]:
        print(layout, 'scan_ns register_ns indirect128_ns peak_MiB')
        for b in builds:
            print(b, *(f'{median(result[i, layout, b][m] for i in cycles):.2f}' for m in (0, 1, 7, 8)))
        comparisons = [('small-cmp', 0), ('small-cmp', 1)]
        comparisons += [('off-base', 0), ('off-base', 7)] if signal_pair else [('large-base', 7)]
        baseline = 'small-cmp' if loop else 'small-base'
        if loop:
            comparisons = [('small-loop', 0), ('small-loop', 1)]
        for b, m in comparisons:
            changes = [100 * (1 - result[i, layout, b][m] / result[i, layout, baseline][m])
                       for i in cycles]
            print(f'{b} mode {m} CPU reduction vs {baseline} {median(changes):+.1f}%')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('csv', nargs='*', type=Path)
    options = parser.add_mutually_exclusive_group()
    options.add_argument('--signal-pair', action='store_true')
    options.add_argument('--loop', action='store_true')
    args = parser.parse_args()
    pattern = '*-box64-signals.csv' if args.signal_pair else '*-box64-variants.csv'
    if args.loop:
        pattern = '*-box64-loop.csv'
    for path in args.csv or sorted(DATA.glob(pattern)):
        report(path, args.signal_pair, args.loop)
