"""Reconcile D3D7 profiling frames, Gladio windows and sparse API entry times."""
import csv
from pathlib import Path
from statistics import median

from summarize_frames import read_frames, summary

DATA = Path(__file__).resolve().parents[3] / 'docs/benchmarks'


def samples(path):
    result = {}
    with path.open(encoding='ascii', newline='') as src:
        for row in csv.DictReader(src):
            r = {k: int(v) for k, v in row.items() if v}
            seq, n = r['seq'], r['draws']
            marks = [r[f'draw{i}'] for i in range(1, n + 1, 128)]
            times = [r['begin'], *marks, r['end'], r['elapsed']]
            if (seq in result or seq % 8 != 4 or not r['hz'] or len(marks) < 3
                    or times != sorted(times) or min(times) < 0):
                raise ValueError(f'Invalid API entry timestamps at {seq}')
            spans = [y - x for x, y in zip(marks, marks[1:])]
            # Compare complete groups only. The last group can have fewer than 128 calls.
            result[seq] = r, [1000 * x / r['hz'] for x in (
                r['begin'], r['end'] - r['begin'], r['elapsed'] - r['end'],
                spans[1], median(spans[:1] + spans[2:]))]
    return result


def report(run):
    base = 'any-an00-' + run
    entries = samples(DATA / (base + '.csv')) if run == 'gaps' else {}
    frames = list(read_frames(DATA / (base + '-frames.csv')))
    print('block swaps fps main_ms queue_ms gl_cpu_ms plain_ms d3d7_ms other_ms'
          ' [sparse_n pre_ms scene_ms post_ms group2_ms other_group_ms]')
    offset = 0
    with (DATA / (base + '-windows.csv')).open(encoding='ascii', newline='') as src:
        for row in csv.DictReader(src):
            name = row.pop('block')
            r = {k: int(v) for k, v in row.items()}
            n = r['swaps']
            count = r['last'] - r['first'] + 1
            part = frames[offset:offset+count]
            offset += count
            if (not n or n % 8 or not r['ts'] or min(r.values()) < 0 or r['errors'] or r['rejected']
                    or r['partial'] > r['returned'] or r['returned'] + r['aborted'] > r['armed']
                    or count <= 0 or len(part) != count):
                raise ValueError(f'Invalid window {name}')
            spans = []
            for seq, frame in enumerate(part, r['first']):
                if frame['mode'] != r['mode'] or frame['seq'] != seq:
                    raise ValueError(f'Frame mismatch at {name}/{seq}')
                if run == 'gaps' and seq % 8 == 4:
                    data, gaps = entries.pop(seq)
                    if any(frame[k] != data[k] for k in ('mode','hz','elapsed')):
                        raise ValueError(f'Sparse frame mismatch at {name}/{seq}')
                    spans.append(gaps)
            stats = summary(part)
            values = [n * 1e9 / r['ts'], *(r[k] / n / 1e6 for k in ('cpu', 'q', 'glcpu')),
                      stats['plain'], stats['d3d7'], stats['other']]
            suffix = [len(spans), *(f'{median(g):.2f}' for g in zip(*spans))] if spans else []
            print(name, n, *(f'{x:.2f}' for x in values), *suffix)
    if entries or offset != len(frames):
        raise ValueError('Unmatched trace rows')


if __name__ == '__main__':
    for run in ('seg', 'gaps'):
        report(run)
