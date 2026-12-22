"""Reproduce paired CPU timings from synthetic region CSVs."""
import argparse
import csv
from itertools import permutations
from statistics import median

from summarize_dispatch import ROOT
from variants import NONZERO

BUILDS = ('scan', 'inline', 'split')
JIT = ('scan', 'small-hoist8', 'small-split8')


def timings(path, builds=BUILDS, reference=0):
    orders = tuple(permutations(builds))
    data = {}
    with path.open(encoding='ascii', newline='') as stream:
        for row in csv.DictReader(stream):
            cycle, order, mode, rep, count, checksum, cpu, wall = (
                int(row[k]) for k in 'cycle position mode round repeats checksum cpu_ns wall_ns'.split())
            key = cycle, row['build'], mode, rep
            if (key in data or not 0 <= cycle < 12 or not 0 <= order < len(builds)
                    or orders[cycle % len(orders)][order] != row['build']
                    or not 0 <= mode < len(NONZERO) or not 0 <= rep < 8 or count != 8192
                    or checksum != NONZERO[mode]*count or min(cpu, wall) <= 0):
                raise ValueError(f'Invalid sample {key}')
            data[key] = cpu/count
    if len(data) != 12*len(builds)*len(NONZERO)*8:
        raise ValueError('Incomplete 12-cycle comparison')
    for mode, hits in enumerate(NONZERO):
        series = [[median(data[c, build, mode, r] for r in range(2, 8)) for c in range(12)]
                  for build in builds]
        ratios = [before/after for before, after in zip(series[reference], series[2])]
        yield hits, *map(median, series), median(ratios), sum(x > 1 for x in ratios)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jit', action='store_true')
    parser.add_argument('--rebuilt', action='store_true', help='Compare JIT with the local hoist8 rebuild')
    args = parser.parse_args()
    jit = args.jit or args.rebuilt
    builds = JIT if jit else BUILDS
    reference = int(args.rebuilt)
    print('device layout hits', *(b+'_ns' for b in builds), 'speedup_vs_'+builds[reference], 'split_wins')
    for device in ('any-an00', 'plc110'):
        for layout in ('region', 'rotate'):
            family = 'jit' if jit else 'aot'
            for hits, scan, inline, split, ratio, wins in timings(ROOT/f'{device}-{family}-{layout}.csv', builds, reference):
                print(device, layout, hits, f'{scan:.1f} {inline:.1f} {split:.1f} {ratio:.2f}', wins)
