"""Join the diagnostic thread CPU clock samples to SurfaceFlinger present fences."""
import argparse
from collections import Counter
import csv
import json
import mmap
from pathlib import Path
import struct
import sys

from cpu_windows import pb

# Module-relative offsets label samples for this specific 3.20.1 EXE only.
FIELDS = ('neighbors', 'pixels', 'scan', 'exe_other', 'wined3d', 'ddraw', 'jit_other',
          'box64', 'libGL', 'libc', 'native_other', 'unresolved')


def read_records(data):
    header = struct.unpack_from('<8Q', data)
    version, pid, hz, period, count, missed, error, capacity = header
    if (version != 2 or hz != 1_000_000_000 or error or min(pid, period) <= 0
            or not 0 < count < capacity or len(data) != 64 + 16 * capacity):
        raise ValueError('Expected unsaturated CLOCK_MONOTONIC CPU trace')
    rows = list(struct.iter_unpack('<QQ', data[64:64 + 16*count]))
    if any(t[0] <= s[0] for s, t in zip(rows, rows[1:])):
        raise ValueError('Non-monotonic CPU sample timestamps')
    return header, rows


def split(header, records, edges, times):
    if len(times) < 2 or len(edges) < 2 or any(b <= a for a,b in zip(times, times[1:])):
        raise ValueError('Invalid presentation timestamps')
    if edges[0][0] != times[0] or edges[-1][0] != times[-1]:
        raise ValueError('Inconsistent window')
    last = None
    for ts, row in edges:
        if (ts not in times or len(row) != 12 or tuple(row[3:7]) != header[:4] or row[9]
                or not 0 < row[7] <= header[4] or row[8] > header[5]
                or abs(records[row[7]-1][0] - ts) > 5_000_000_000
                or (last and (ts < last[0] or any(row[k]<last[1][k] for k in (0,1,7,8,11))))):
            raise ValueError('Inconsistent process, clock, counter or map')
        last = (ts, row)
    if records[0][0] > times[0] or records[-1][0] < times[-1]:
        raise ValueError('Incomplete sample coverage')
    _, left, right = max((b-a,a,b) for a,b in zip(times, times[1:]))
    tail = times[-1] - 5_000_000_000
    if tail < right:
        raise ValueError('No independent stable tail')
    for tag,x,y in [('peak',left,right),('tail',tail,times[-1])]:
        counts = Counter(pc for t,pc in records if x <= t < y)
        if not counts:
            raise ValueError('Empty CPU window')
        yield tag, x-times[0], y-x, counts


def summarize(root):
    h, records = read_records((root/'cpu.dat').read_bytes())
    maps = pb.native_ranges((root/'maps.txt').read_text(encoding='utf8'))
    trials = {}
    pcs = set()
    end = 0
    for trial in ('cold', 'warm'):
        edges, times = json.loads((root/(trial+'.json')).read_bytes())
        if times[0] <= end:
            raise ValueError('Overlapping trials')
        end = times[-1]
        windows = list(split(h, records, edges, times))
        trials[trial] = edges, windows
        for _,_,_,counts in windows:
            pcs.update(counts)
    with (root/'perf.map').open('rb') as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
        if len(mm) < edges[-1][1][11]:
            raise ValueError('Truncated instruction map')
        labels = pb.index_jit(mm, pcs)
    for trial, (edges, windows) in trials.items():
        a,b = edges[0][1], edges[-1][1]
        for tag,offset,duration,counts in windows:
            totals = Counter()
            for pc,n in counts.items():
                lib = pb.classify(pc, labels, maps, 'PlantsVsZombies.exe', 0x530000, 0x530061)
                if lib == 'region':
                    lib = 'scan'
                elif lib == 'exe_other':
                    addr = int(pb.REGION.search(labels[pc])[2],16)
                    if 0x112ac0 <= addr < 0x112c5b:
                        lib = 'neighbors'
                    elif 0x112c60 <= addr < 0x112cd5:
                        lib = 'pixels'
                totals[lib] += n
            yield [trial,tag,offset,duration,b[11]-a[11],b[7]-a[7],b[8]-a[8],
                   sum(counts.values()), *(totals[k] for k in FIELDS)]


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('capture', type=Path)
    args = parser.parse_args()
    writer = csv.writer(sys.stdout, lineterminator='\n')
    writer.writerow(('trial','window','offset_ns','duration_ns','trial_map_bytes','trial_samples',
                     'trial_overruns','samples',*FIELDS))
    writer.writerows(summarize(args.capture))
