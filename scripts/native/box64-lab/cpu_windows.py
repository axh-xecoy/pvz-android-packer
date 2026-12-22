"""Reduce local Box64 CPU timer records to counts per module and window."""
import argparse
from collections import Counter
import csv
import json
import mmap
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'ddraw-lab'))
import profile_box64 as pb


def read_samples(data, a, b, times):
    header = struct.unpack_from('<8Q', data)
    if (header[0] != 1 or header[6] or len(data) != 64+16*header[7] or
            header[:4] != tuple(a[3:7]) or a[3:7] != b[3:7] or
            not 0 <= a[7] < b[7] <= header[4] < header[7] or b[8] < a[8] or
            not (a[0] < b[0] and a[1] <= b[1] and a[11] <= b[11]) or
            len(times) < 2 or any(t <= s for s, t in zip(times, times[1:]))):
        raise ValueError('Inconsistent time window, process or timer')
    rows = list(struct.iter_unpack('<QQ', data[64+16*a[7]:64+16*b[7]]))
    if any(t[0] <= s[0] for s, t in zip(rows, rows[1:])):
        raise ValueError('Non-monotonic timestamps')
    return Counter(pc for _, pc in rows)


def reduce_runs(root, names, exe, low, high):
    data = (root/'cpu.dat').read_bytes()
    maps = pb.native_ranges((root/'maps.txt').read_text(encoding='utf8'))
    windows = {}
    end, count = 0, 0
    for name in names:
        a,b,ts = json.loads((root/(name+'.json')).read_text())
        pcs = read_samples(data, a, b, ts)
        if ts[0] <= end or a[7] < count:
            raise ValueError('Repeated frame or sample')
        windows[name] = (pcs, a, b, ts)
        end,count = ts[-1],b[7]
    instructions = {}
    with (root/'perf.map').open('rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as jit:
        if len(jit) < b[11]:
            raise ValueError('Truncated instruction map')
        labels = pb.index_jit(jit, (pc for pcs,*_ in windows.values() for pc in pcs), instructions)
    for name,(pcs,a,b,ts) in windows.items():
        totals, ops, hot = Counter(), Counter(), Counter()
        for pc,n in pcs.items():
            category = pb.classify(pc, labels, maps, exe, low, high)
            totals[category] += n
            if category in ('region','exe_other'):
                match = pb.REGION.search(labels[pc])
                offset = int(match[2],16)
                op = instructions[pc][0].decode('ascii',errors='replace') if instructions.get(pc) else '?'
                ops[(category,op)] += n
                hot[offset] += n
        row = [name, len(ts)-1, ts[-1]-ts[0], b[0]-a[0], b[1]-a[1],
               b[11]-a[11], b[8]-a[8], sum(pcs.values()), *(totals[k] for k in pb.FIELDS)]
        yield row, ops, hot


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('root', type=Path)
    parser.add_argument('--exe', required=True)
    parser.add_argument('--region', nargs=2, type=lambda v:int(v,0), required=True)
    parser.add_argument('--dispatch', action='store_true', help='Split out comparisons and transfers outside the hot region.')
    parser.add_argument('names', nargs='+')
    args = parser.parse_args()
    writer = csv.writer(sys.stdout, lineterminator='\n')
    extra = ['other_cmp','other_call','other_jmp','other_ret'] if args.dispatch else []
    writer.writerow(['window','frames','present_ns','cpu_ns','queued_ns','map_bytes',
                     'overruns','samples',*pb.FIELDS,*extra])
    for row,ops,hot in reduce_runs(args.root,args.names,args.exe,*args.region):
        if args.dispatch:
            row.extend(ops['exe_other', key] for key in ('CMP','CALL','JMP'))
            row.append(ops['exe_other','RET'] + ops['exe_other','RETN'])
        writer.writerow(row)
        print(row[0],ops.most_common(8),[(hex(o),c) for o,c in hot.most_common(12)],file=sys.stderr)
