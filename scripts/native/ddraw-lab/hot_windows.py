"""Reduce the private fog lab traces to frame, scheduler and verification totals."""
import csv
import math
import re
import sys
from collections import Counter
from pathlib import Path


def fields(line):
    return {k: int(v) for k, v in re.findall(r'(\w+)=(\d+)', line)}


def measure(path):
    lines = path.read_text().splitlines()
    extra = path.with_suffix('.extra').read_text().splitlines()
    status = path.with_suffix('.status').read_text().splitlines()
    variant = path.stem[-1]
    assert len(lines) % 4 == 0 and len(extra) == 3 * (len(lines)//4)
    assert len(status) == 12
    assert status[0].split()[:2] == status[6].split()[:2]
    assert status[3].split()[:2] == status[9].split()[:2]
    logs = lines[3::4]
    first, last = fields(logs[0]), fields(logs[-1])
    hist = Counter()
    for i, line in enumerate(logs):
        values = fields(line)
        assert values['code'] == ord(variant) and values['batch'] == 2
        assert values['path'] == dict(Y=2, Z=1, J=4, K=5, L=6)[variant]
        assert all(values[k] == 0 for k in ('mismatch','badcmp','foreign','errors','fail','off'))
        assert extra[3*i+2].startswith('S,') and extra[3*i+2].endswith(',1')
        if i:
            parts = line.split(' gap=')[1].split(',')
            hist[160] += int(parts[0])
            for pair in parts[1:]:
                ms, n = map(int, pair.split(':'))
                hist[ms] += n
    cols = 'frames calls dual eligible cmpcheck fastzero zcheck offered'.split()
    result = {k: last[k]-first[k] for k in cols}
    n = result['frames']
    assert n == sum(hist.values())
    same_draws = all(fields(b)['offered']-fields(a)['offered'] ==
                     1858*(fields(b)['frames']-fields(a)['frames'])
                     for a,b in zip(logs, logs[1:]))
    main = [int(s.split()[0]) for s in extra[::3]]
    gl = [int(s.split()[0]) for s in extra[1::3]]
    main += [int(status[j].split()[5]) for j in (0, 6)]
    gl += [int(status[j].split()[5]) for j in (3, 9)]
    def diff(k):
        return int(lines[-4+k].split()[0])-int(lines[k].split()[0])
    return dict(run=path.stem, mode=variant, **result, wall_ns=diff(2), cpu_ns=diff(0),
                queue_ns=int(lines[-4].split()[1])-int(lines[0].split()[1]), gl_ns=diff(1),
                same_draws=int(same_draws), nice_deviations=sum(x!=0 for x in main)+sum(x!=-20 for x in gl),
                hist_ms=' '.join(f'{k}:{v}' for k,v in sorted(hist.items()) if v))


def show(rows, label):
    print(label, 'mode runs frames fps p95_ms cpu_ms queue_ms gl_ms')
    for mode in 'YJKL':
        group = [r for r in rows if r['mode']==mode]
        if not group:
            continue
        def total(k):
            return sum(int(r[k]) for r in group)
        n = total('frames')
        gaps = Counter()
        for r in group:
            for entry in r['hist_ms'].split():
                ms,count = map(int,entry.split(':'))
                gaps[ms] += count
        assert sum(gaps.values()) == n
        print(mode,len(group),n,round(n*1e9/total('wall_ns'),2),
              sorted(gaps.elements())[math.ceil(n*0.95)-1],
              *(round(total(k)/n/1e6,3) for k in ('cpu_ns','queue_ns','gl_ns')))


if __name__ == '__main__':
    src = Path(sys.argv[1])
    if src.is_dir():
        runs = sorted(src.glob('*[0-9][YJKLZ].txt'), key=lambda p: (p.stem[0], int(p.stem[1:-1])))
        rows = [measure(p) for p in runs]
        out = csv.DictWriter(sys.stdout, list(rows[0]), lineterminator='\n')
        out.writeheader()
        out.writerows(rows)
    else:
        with src.open(newline='',encoding='utf8') as f:
            rows = list(csv.DictReader(f))
        # The initial map transfer overlapped part of the exploratory g block.
        runs = [r for r in rows if not r['run'].startswith('g') and int(r['same_draws'])]
        show(runs, 'all')
        show([r for r in runs if int(r['nice_deviations'])==0], 'stable')
