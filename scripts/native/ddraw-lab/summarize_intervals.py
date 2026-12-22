"""Cross-check CPU clocks and locate the unaccounted time in the slow group."""
import csv
from pathlib import Path
from statistics import median, fmean
from collections import Counter

ROOT = Path(__file__).resolve().parents[3] / 'docs/benchmarks'


def load(name):
    with (ROOT / ('any-an00-profile-' + name + '.csv')).open(encoding='ascii', newline='') as src:
        for row in csv.DictReader(src):
            block = row.pop('block')
            values = {k:int(v) for k,v in row.items()}
            if min(values.values()) < 0 or not values['hz']:
                raise ValueError(f'Invalid counters in {block}')
            yield block, values


def check_sample(r, window, residue):
    if not (r['mode'] == 38 and r['hz'] == window['hz'] and r['seq'] % 8 == residue
            and window['first'] <= r['seq'] <= window['last']):
        raise ValueError('Incorrect timing window or frame type')


def report():
    runs = {}
    for block, window in load('runs'):
        if block in runs:
            raise ValueError(f'Duplicate window in {block}')
        runs[block] = window
    if not runs:
        raise ValueError('No timing windows')
    intervals, cpu = {}, {}
    for label, table, residue in [('intervals',intervals,2),('thread',cpu,5)]:
        for block,r in load(label):
            check_sample(r,runs[block],residue)
            if r['seq'] in table.setdefault(block,{}):
                raise ValueError('Duplicate sample')
            table[block][r['seq']] = r
    print('block forward timed cpu_samples fps main_ms queue_ms pre_gap_ms band_api_ms '
          'band_gap_ms longest_ms pre_wall_ms pre_cpu_ms band_wall_ms band_cpu_ms clock_ms peaks')
    for block,w in runs.items():
        if not w['ns'] or not w['swaps'] or not w['locks'] or w['locks'] != w['returned']:
            raise ValueError('Fallback or empty window')
        for table, residue in ((intervals, 2), (cpu, 5)):
            expected = {n for n in range(w['first'], w['last']+1) if n % 8 == residue}
            if not expected or set(table[block]) != expected:
                raise ValueError(f'Missing samples in {block}')
        timed = list(intervals[block].values())
        clocks = list(cpu[block].values())
        for r in timed:
            if (r['band_inside'] < r['band_slowest'] or r['band_outside'] < r['band_longest']
                    or not 129 <= r['band_draw'] <= 256 or
                    sum(r[k] for k in ('pre_inside','pre_outside','band_inside','band_outside')) > r['elapsed']):
                raise ValueError('Invalid draw interval')
        def ms(key):
            return median(r[key]*1000/r['hz'] for r in timed)
        def wall(key):
            return fmean(r[key]*1000/r['hz'] for r in clocks)
        def runtime(key):
            return fmean(r[key]/10000 for r in clocks)
        print(block, w['forward'], len(timed), len(clocks),
              *(f'{x:.3f}' for x in (1e9*w['swaps']/w['ns'], w['cpu_ns']/w['swaps']/1e6,
                w['queue_ns']/w['swaps']/1e6, ms('pre_outside'),ms('band_inside'),
                ms('band_outside'),ms('band_longest'),wall('pre_wall'),runtime('pre_cpu'),
                wall('band_wall'), runtime('band_cpu'),wall('cost'))),
              Counter(r['band_draw'] for r in timed).most_common(2))
    positions = {}
    for block,r in load('positions'):
        check_sample(r,runs[block],2)
        values = [r[f'after_{i}'] for i in range(129,257)]
        recorded = intervals[block][r['seq']]
        if sum(values) != recorded['band_outside']:
            raise ValueError('Missing inter-call time')
        by_frame = positions.setdefault(block, {})
        if r['seq'] in by_frame:
            raise ValueError(f'Duplicate position sample in {block}')
        by_frame[r['seq']] = [n*1000/r['hz'] for n in values]
    # Only the final run used the DLL with per-draw logging.
    if set(positions) != {'d-fog', 'd-menu'}:
        raise ValueError('Missing or unexpected position windows')
    for block, by_frame in positions.items():
        if by_frame.keys() != intervals[block].keys():
            raise ValueError('Incomplete position data')
        samples = list(by_frame.values())
        cols = list(map(median,zip(*samples)))
        top = sorted(enumerate(cols,129),key=lambda p:-p[1])
        print(block,'median gaps over 0.1 ms',[(i,round(x,3)) for i,x in top if x>0.1])
        slow = [i for i,x in enumerate(cols) if x > 0.1]
        times = [sum(row[i] for i in slow) for row in samples]
        shares = [t/sum(row) for t,row in zip(times,samples)]
        print('positions', len(slow), 'median_ms',round(median(times),3),
              'median_share_pct',round(100*median(shares),2))


if __name__ == '__main__':
    report()
