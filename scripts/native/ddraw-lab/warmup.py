"""Split CPU-clock and frame logs at the first sustained fog card grid."""
import csv
import mmap
import re
import sys
from collections import Counter
from pathlib import Path

import hot_profile
import profile_box64 as box


def snapshots(path):
    lines = path.read_text().splitlines()
    assert len(lines) % 7 == 0
    for i in range(0, len(lines), 7):
        cpu, gl, size, stat, freq, ring, line = lines[i:i+7]
        values = {k: int(v) for k,v in re.findall(r'(\w+)=(\d+)', line)}
        assert values['code'] == ord('Y') and values['path'] == 2
        assert all(not values[k] for k in ('off', 'fail', 'foreign', 'mismatch', 'errors'))
        assert ring.startswith('S,') and ring.endswith(',1')
        run, queue, _ = map(int, cpu.split())
        minor, major, nice, core = map(int, stat.split())
        yield dict(t=int(line.split()[0]), cpu_ns=run, queue_ns=queue,
                   gl_ns=int(gl.split()[0]), frames=values['frames'], draws=values['offered'],
                   jit_bytes=int(size), minor=minor, major=major, nice=nice, core=core,
                   peak_cluster_khz=int(freq.split()[-1]))


def samples(base, tag):
    if not (base / (tag+'.dump')).exists():
        return []
    g = int((base / (tag+'.ids')).read_text().split()[0])
    dump = (base / (tag+'.dump')).read_text()
    pcs = box.main_samples(dump, g)
    maps = box.native_ranges((base / (tag+'.maps')).read_text())
    with (base / f'map{g}.bin').open('rb') as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
        labels = box.index_jit(data, pcs)
    records = []
    pat = rf' +ip 0x([0-9a-f]+)\n +pid {g}, tid {g}\n +time (\d+)'
    for ip, time in re.findall(pat, dump):
        pc = int(ip, 16)
        module = hot_profile.group(pc, labels, maps)
        if module == 'game':
            rva = int(box.REGION.search(labels[pc])[2], 16)
            if 0x112ac0 <= rva < 0x112c5b:
                module = 'neighbors'
            elif 0x112c60 <= rva < 0x112cf6:
                module = 'pixels'
        records.append((int(time)//1000000, module))
    assert len(records) == sum(pcs.values())
    return records


def aggregate(folder, tag):
    rows = list(snapshots(folder / (tag+'.measure')))
    trace = samples(folder, tag)
    # Half-second counters, last observed before triggering the level.
    start = next(i for i, (x,y) in enumerate(zip(rows, rows[1:])) if y['jit_bytes'] > x['jit_bytes'])
    grid = []
    for x,y in zip(rows,rows[1:]):
        f = y['frames']-x['frames']
        grid.append(f > 0 and y['draws']-x['draws'] in (1858*f, 1860*f))
    first = next(i for i in range(start,len(grid)-2) if all(grid[i:i+3]))
    for i in range(start, len(rows)-1):
        a,b = rows[i:i+2]
        counts = Counter(k for t,k in trace if a['t'] <= t < b['t'])
        yield dict(run=tag, grid_index=i-first, grid_valid=int(grid[i]),
                   **{k:b[k]-a[k] for k in ('frames','draws','jit_bytes','cpu_ns','queue_ns','gl_ns','minor','major')},
                   ms=b['t']-a['t'],nice=b['nice'],core=b['core'],peak_cluster_khz=b['peak_cluster_khz'],
                   samples=sum(counts.values()),box64=counts['box64'],game_other=counts['game'],
                   neighbors=counts['neighbors'],pixels=counts['pixels'])


def summary(source):
    with source.open(encoding='utf8', newline='') as f:
        data = [{k: int(v) if k != 'run' else v for k,v in row.items()} for row in csv.DictReader(f)]
    print('run phase frames ms max_window_ms fps jit_bytes cpu_ms queue_ms samples box64 neighbors pixels')
    for tag in 'ABCD':
        for name,lo,hi in [('load',-100,0),('first',0,4),('next',4,10),('later',10,40)]:
            group = [r for r in data if r['run']==tag and lo <= r['grid_index'] < hi]
            if lo >= 0:
                assert all(r['grid_valid'] for r in group)
            def total(k):
                return sum(r[k] for r in group)
            frames = total('frames')
            print(tag, name, frames, total('ms'), max(r['ms'] for r in group),
                  round(1000*frames/total('ms'),2), total('jit_bytes'),
                  *(round(total(k)/frames/1e6,2) for k in ('cpu_ns','queue_ns')),
                  *(total(k) for k in ('samples','box64','neighbors','pixels')))


if __name__ == '__main__':
    path = Path(sys.argv[1])
    if path.is_file():
        summary(path)
    else:
        rows = [r for tag in 'ABCD' for r in aggregate(path, tag)]
        out = csv.DictWriter(sys.stdout, list(rows[0]), lineterminator='\n')
        out.writeheader()
        out.writerows(rows)
