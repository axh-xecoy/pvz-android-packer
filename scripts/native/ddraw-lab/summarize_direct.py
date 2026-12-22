"""Reconcile guest and ARM64 windows without treating swaps as screen refreshes."""
import csv
import math
from pathlib import Path
from statistics import mean

DATA = Path(__file__).resolve().parents[3] / 'docs/benchmarks'
TIMES = ('prepare_ms', 'render_ms', 'read_ms', 'convert_ms')


def rows(suffix):
    with (DATA / f'any-an00-direct{suffix}.csv').open(encoding='ascii', newline='') as src:
        yield from csv.DictReader(src)


def report():
    worker = list(rows('-worker'))
    for seq, entry in enumerate(worker, 1):
        if (int(entry['seq']) != seq or int(entry['reset']) != (seq == 1)
                or not 0 < int(entry['draws']) <= int(entry['commands'])
                or any(not math.isfinite(float(entry[k])) or float(entry[k]) < 0 for k in TIMES)):
            raise ValueError(f'Bad worker data at sequence {seq}')
    print('case mode swaps fps wall_ms main_ms queued_ms other_ms gl_ms req/swap wine/lock')
    last = 0
    for row in rows(''):
        name, mode = row.pop('case'), row.pop('mode')
        r = {k: int(v) for k, v in row.items()}
        swaps, locks = r['swaps'], r['locks']
        if (min(r.values()) < 0 or not locks or not swaps or swaps % 8 or not r['ns']
                or r['aborted'] or r['rejected'] or r['errors'] or mode not in ('o', 'q')):
            raise ValueError(f'Invalid window {name}/{mode}')
        ms = 1e6 * swaps
        rest = r['ns'] - r['cpu_ns'] - r['queue_ns']
        print(name, mode, swaps, *(f'{v:.2f}' for v in (
            1e9 * swaps / r['ns'], r['ns']/ms, r['cpu_ns']/ms, r['queue_ns']/ms,
            rest/ms, r['gl_ns']/ms, r['requests']/swaps, r['wine_draws']/locks)))
        if mode == 'o':
            if r['returned'] or r['seq_first'] or r['seq_last'] or r['wait_ms']:
                raise ValueError('Unexpected worker activity in control')
            continue
        start, end = r['seq_first'], r['seq_last']
        if not last < start <= end <= len(worker) or end-start+1 != locks or r['returned'] != locks:
            raise ValueError('Missing or overlapping worker responses')
        last = end
        part = worker[start-1:end]
        print('  worker', start, end, 'wait_ms', round(r['wait_ms']/locks, 2),
              *(f'{key}={mean(float(x[key]) for x in part):.3f}'
                for key in ('commands', 'draws', 'bytes', *TIMES)))


if __name__ == '__main__':
    report()
