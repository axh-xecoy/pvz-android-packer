"""Check the public data for the Gladio scene CPU and branch experiments."""
from collections import defaultdict
import csv
from pathlib import Path
from statistics import median

from summarize import expected_count

ROOT = Path(__file__).resolve().parents[3]/'docs/benchmarks'
FIELDS = 'region exe_other wined3d ddraw jit_other box64 libGL libc native_other unresolved'.split()


def scene(path):
    with path.open(encoding='ascii', newline='') as stream:
        rows = list(csv.DictReader(stream))
    if [r['window'] for r in rows] != ['fogA','menu','second','fogB']:
        raise ValueError('Unexpected window sequence')
    for row in rows:
        name = row.pop('window')
        v = {k:int(x) for k,x in row.items()}
        n = v['samples']
        if (min(v.values()) < 0 or min(n,v['present_ns'],v['cpu_ns'],v['frames']) == 0
                or sum(v[k] for k in FIELDS) != n):
            raise ValueError(f'Invalid samples in {name}')
        cpu = v['cpu_ns'] / (1e6 * v['frames'])
        yield name, (v['frames']*1e9/v['present_ns'], cpu, v['queued_ns']/(1e6*v['frames']),
                     100*v['region']/n, cpu*v['region']/n, cpu*v['exe_other']/n,
                     cpu*(v['ddraw']+v['wined3d'])/n, cpu*v['box64']/n)


def timings(path):
    builds = ['small-base','small-cmp','guard']
    needed = {(cycle,build,mode,r) for cycle in range(4) for build in builds
              for mode in range(4) for r in range(2,8)}
    measurements = defaultdict(list)
    checksum = expected_count()
    with path.open(encoding='ascii', newline='') as stream:
        for row in csv.DictReader(stream):
            key = int(row['cycle']),row['build'],int(row['mode']),int(row['round'])
            count,cpu,wall = (int(row[k]) for k in ('count','cpu_ns','wall_ns'))
            if (key not in needed or count != 8192 or min(cpu,wall) <= 0
                    or int(row['checksum']) != checksum*count):
                raise ValueError(f'Invalid timing {key}')
            needed.remove(key)
            measurements[key[1],key[2]].append(cpu/count)
    if needed:
        raise ValueError('Missing timings')
    for name in builds:
        yield name,[median(measurements[name,i]) for i in range(4)]


if __name__ == '__main__':
    print('window fps cpu_ms queued_ms region_pct region_ms exe_other_ms ddraw_wined3d_ms box64_ms')
    for name,values in scene(ROOT/'any-an00-gles-cpu.csv'):
        print(name,*(f'{v:.2f}' for v in values))
    print('build guarded_memory_ns guarded_register_ns memory_ns register_ns')
    for name,values in timings(ROOT/'any-an00-box64-range.csv'):
        print(name,*(f'{v:.2f}' for v in values))
