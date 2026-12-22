"""Report bounded zero-run CPU time, profiler results and ordinary APKs."""
from collections import defaultdict
import csv
from statistics import median

from summarize_dispatch import ROOT, summary, timings, windows
from summarize_cmp import totals
from variants import CALL_BUILDS, LANDING_BUILDS, MEM_BUILDS, NONZERO, PAIR_BUILDS, SPARSE_BUILDS, parse_calls, parse_sparse

SCALAR_TRIAL = ('small-strip', 'small-landing', 'paired-landing')
GROUP_TRIAL = ('scalar', 'exact8', 'hoist8', 'hoist12')
DEVICE_TRIAL = ('scalar', 'hoist', 'mtscalar', 'mthoist')


def scans(path, builds=SPARSE_BUILDS, calls=False):
    layout = 'calls' if calls else 'sparse'
    parse = parse_calls if calls else parse_sparse
    reps = 10 if calls else 8
    modes = 5 if calls else len(NONZERO)
    groups = defaultdict(list)
    with path.open(encoding='ascii', newline='') as stream:
        for row in csv.DictReader(stream):
            if row['layout'] != layout or row['rss_kib']:
                raise ValueError('Invalid workload')
            key = int(row['cycle']), row['build']
            density, rep = int(row['mode']), int(row['round'])
            if not (0 <= rep < reps and 0 <= density < modes):
                raise ValueError('Bad repetition')
            fields = ','.join(row[k] for k in ('repeats', 'checksum', 'cpu_ns', 'wall_ns'))
            args = f'{density},{rep}' if calls else f'0,{10*density+rep}'
            groups[key].append(f'sample,{args},{fields}')
    cycles = range(len(groups)//len(builds))
    if not cycles or groups.keys() != {(i, b) for i in cycles for b in builds}:
        raise ValueError('Missing or mismatched cycles')
    for b in builds:
        samples = [parse('\n'.join(groups[i,b])) for i in cycles]
        yield b, [median(median(s[m,r][2]/s[m,r][0] for r in range(2,reps))
                         for s in samples)/(64 if calls else 1) for m in range(modes)]


def runs(path, cadence=None, builds=('cluster', 'strip', 'scan', 'pair', 'trace')):
    expected = {(build, scene, i) for build in builds
                for scene in ('fog', 'menu', 'second', 'return')
                for i in range(2 if scene == 'fog' else 1)}
    data = defaultdict(list)
    with path.open(encoding='ascii', newline='') as stream:
        for r in csv.DictReader(stream):
            build, scene, i = r['build'], r['scene'], int(r['window'])
            row = tuple(int(r[k]) for k in ('frames', 'present_ns', 'cpu_ns', 'queued_ns'))
            if (build, scene, i) not in expected or min(row[:3]) <= 0 or row[3] < 0 or row[2] > row[1]:
                raise ValueError('Unexpected sample')
            expected.remove((build, scene, i))
            data[build, scene].append(row)
            short, long, peak = (int(r[k]) for k in ('under_25ms', 'over_41ms', 'max_ns'))
            if (min(short, long) < 0 or short + long > row[0] or not 0 < peak <= row[1]
                    or peak * row[0] < row[1] or bool(long) != (peak > 41_000_000)
                    or (short == row[0]) != (peak < 25_000_000)):
                raise ValueError('Inconsistent frame intervals')
            if cadence is not None:
                cadence[build, scene].append((row[0], short, long, peak))
    if expected:
        raise ValueError('Incomplete measurement')
    return {key: totals(rows) for key,rows in data.items()}


if __name__ == '__main__':
    print('scan workload ns per iteration')
    for build, values in scans(ROOT/'any-an00-scan-groups.csv', GROUP_TRIAL):
        print(build, *(f'{x:.2f}' for x in values))
    print('device build scene fps cpu_ms queued_ms')
    for key, values in runs(ROOT/'dual-scan-scenes.csv', builds=DEVICE_TRIAL).items():
        print(*key, *(f'{x:.2f}' for x in values))
    print('scan_ns nonzero', *NONZERO)
    for build, times in scans(ROOT/'any-an00-sparse.csv'):
        print(build, *(f'{x:.2f}' for x in times))
    for build, times in scans(ROOT/'any-an00-pair.csv', PAIR_BUILDS):
        print(build, *(f'{x:.2f}' for x in times))
    print('trace scan_ns nonzero', *NONZERO)
    for build, times in scans(ROOT/'any-an00-trace-sparse.csv', MEM_BUILDS):
        print(build, *(f'{x:.2f}' for x in times))
    print('trace query_ns ordered mixed memory')
    for build, times in timings(ROOT/'any-an00-trace-query.csv', MEM_BUILDS):
        print(build, *(f'{x:.3f}' for x in times))
    print('ns_per_increment flat direct distinct indirect nested')
    for name, builds in [('landing', LANDING_BUILDS), ('scalar-landing', SCALAR_TRIAL)]:
        for build, values in scans(ROOT/f'any-an00-{name}.csv', builds, True):
            print(name, build, *(f'{x:.3f}' for x in values))
    for build, times in scans(ROOT/'any-an00-early.csv', CALL_BUILDS, calls=True):
        print(build, *(f'{x:.3f}' for x in times))
    print('profile scene fps cpu_ms queued_ms indexed_ms exe_other_ms')
    for build in ('cluster', 'strip'):
        data = dict(windows(ROOT/f'any-an00-{build}-cpu.csv'))
        for label, group in [('fog', ('fogA', 'fogB')), ('menu', ('menu',)), ('second', ('second',))]:
            print(build, label, *(f'{x:.2f}' for x in summary([data[k] for k in group])[:5]))
    print('ordinary scene fps cpu_ms queued_ms')
    cadence = defaultdict(list)
    for key, values in runs(ROOT/'any-an00-sparse-scenes.csv', cadence).items():
        print(*key, *(f'{x:.2f}' for x in values))
    for key, values in runs(ROOT/'any-an00-landing-scenes.csv', cadence,
                            ('handoff', 'landing', 'scalar')).items():
        print(*key, *(f'{x:.2f}' for x in values))
    print('build fog_intervals under_25ms over_41ms max_ms')
    for (build, scene), rows in cadence.items():
        if scene == 'fog':
            frames, short, long, peak = zip(*rows)
            print(build, sum(frames), sum(short), sum(long), f'{max(peak)/1e6:.2f}')
