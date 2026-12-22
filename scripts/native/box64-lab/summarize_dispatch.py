"""Validate and reduce the 32-bit dispatch experiment without raw phone data."""
from collections import defaultdict
import csv
from statistics import median

from summarize_scene import FIELDS, ROOT
from variants import CLUSTER_BUILDS, parse_queries

OPS = ['other_cmp', 'other_call', 'other_jmp', 'other_ret']


def timings(path, builds=CLUSTER_BUILDS):
    groups = defaultdict(list)
    with path.open(encoding='ascii', newline='') as stream:
        for r in csv.DictReader(stream):
            if r['layout'] != 'query' or r['rss_kib']:
                raise ValueError('Expected a query run')
            groups[int(r['cycle']), r['build']].append('sample,' + ','.join(
                r[k] for k in ('mode', 'round', 'repeats', 'checksum', 'cpu_ns', 'wall_ns')))
    cycles = range(len(groups) // len(builds))
    if not cycles or groups.keys() != {(i, b) for i in cycles for b in builds}:
        raise ValueError('Missing or unexpected cycle or build')
    for build in builds:
        samples = [parse_queries('\n'.join(groups[i, build])) for i in cycles]
        yield build, [median(median(s[m, rep][2]/s[m, rep][0]/517 for rep in range(2, 10))
                             for s in samples) for m in range(3)]


def windows(path):
    with path.open(encoding='ascii', newline='') as stream:
        rows = list(csv.DictReader(stream))
    if [r['window'] for r in rows] != ['fogA', 'menu', 'second', 'fogB']:
        raise ValueError('Wrong scene sequence')
    for row in rows:
        label = row.pop('window')
        values = {k: int(v) for k, v in row.items()}
        if (min(values.values()) < 0 or values['map_bytes'] != 0
                or min(values[k] for k in ('samples', 'frames', 'cpu_ns', 'present_ns')) <= 0
                or sum(values[k] for k in FIELDS) != values['samples']
                or sum(values[k] for k in OPS) > values['exe_other']):
            raise ValueError('Inconsistent CPU samples')
        yield label, values


def summary(rows):
    frames = sum(r['frames'] for r in rows)
    values = [frames*1e9/sum(r['present_ns'] for r in rows)]
    for key in ['cpu_ns', 'queued_ns', 'region', 'exe_other', *OPS]:
        if key.endswith('_ns'):
            ns = sum(r[key] for r in rows)
        else:
            ns = sum(r['cpu_ns']*r[key]/r['samples'] for r in rows)
        values.append(ns / (1e6*frames))
    return values


if __name__ == '__main__':
    print('build ordered_ns mixed_ns memory_ns')
    for name, times in timings(ROOT/'any-an00-dispatch.csv'):
        print(name, *(f'{x:.2f}' for x in times))
    print('build scene fps cpu_ms queued_ms loop_ms exe_other_ms cmp_ms call_ms jmp_ms ret_ms')
    for build in ('loop', 'cluster'):
        data = dict(windows(ROOT/f'any-an00-{build}-cpu.csv'))
        for label, group in [('fog', ('fogA', 'fogB')), ('menu', ('menu',)), ('second', ('second',))]:
            print(build, label, *(f'{x:.2f}' for x in summary([data[k] for k in group])))
