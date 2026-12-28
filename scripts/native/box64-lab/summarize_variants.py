"""Check both layouts and compare matched Box64 builds within each cycle."""
import argparse
import csv
from pathlib import Path
from statistics import median

from summarize import DATA
from variants import BUILDS, LEAF_BUILDS, LOOP_BUILDS, SIGNAL_BUILDS, STRING_BUILDS, TESTS, parse_strings, validate


def string_times(path):
    groups = {}
    with path.open(encoding='ascii', newline='') as f:
        for row in csv.DictReader(f):
            if row['layout'] != 'strings':
                raise ValueError('Unexpected workload')
            key = int(row['cycle']), row['build']
            values = ','.join(row[k] for k in ('mode', 'round', 'repeats', 'checksum', 'cpu_ns', 'wall_ns'))
            groups.setdefault(key, []).append('sample,' + values)
    cycles = range(len(groups) // len(STRING_BUILDS))
    if not cycles or groups.keys() != {(i, b) for i in cycles for b in STRING_BUILDS}:
        raise ValueError('Missing or unexpected string comparison')
    times = {}
    for key, lines in groups.items():
        data = parse_strings('\n'.join(lines))
        times[key] = [median(data[m, r][2] / data[m, r][0] for r in range(1, 6)) for m in range(12)]
    return cycles, times


def report_strings(path):
    cycles, times = string_times(path)
    print(path.name, 'length baseline_ns candidate_ns reduction faster_cycles')
    for m in range(12):
        a, b = [[times[i, k][m] for i in cycles] for k in STRING_BUILDS]
        print(('scan', 'equal', 'mismatch')[m // 4], (0, 7, 32, 127)[m % 4],
              f'{median(a):.2f} {median(b):.2f} {1 - median(b)/median(a):+.1%}',
              f'{sum(y < x for x, y in zip(a, b))}/{len(cycles)}')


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


def report(path, signal_pair=False, loop=False, leaf32=False):
    builds = LEAF_BUILDS if leaf32 else LOOP_BUILDS if loop else SIGNAL_BUILDS if signal_pair else BUILDS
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
        if leaf32:
            baseline = LEAF_BUILDS[0]
            comparisons = [(name, 7) for name in LEAF_BUILDS[1:]]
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
    options.add_argument('--leaf32', action='store_true')
    options.add_argument('--pvzbytes', action='store_true')
    args = parser.parse_args()
    pattern = '*-box64-signals.csv' if args.signal_pair else '*-box64-variants.csv'
    if args.loop:
        pattern = '*-box64-loop.csv'
    if args.leaf32:
        pattern = '*-box64-leaf32.csv'
    if args.pvzbytes:
        pattern = '*-box64-pvzbytes.csv'
    for path in args.csv or sorted(DATA.glob(pattern)):
        if args.pvzbytes:
            report_strings(path)
        else:
            report(path, args.signal_pair, args.loop, args.leaf32)
