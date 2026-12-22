"""Summarize paired ring transport samples, weighting rates by elapsed time."""
import csv
import math
import sys
from collections import Counter
from pathlib import Path


def load_rows(path):
    with path.open(encoding='utf-8', newline='') as f:
        for row in csv.DictReader(f):
            sample = {k: int(v) if k not in ('mode', 'run', 'variant', 'hist_ms') else v
                      for k, v in row.items()}
            assert sample['mode'] == sample['run'][-1]
            assert sample['frames'] > 0 and sample['swaps'] > 0
            assert not (sample['errors'] or sample['wake_errors'])
            assert sample['draws'] == 1858 * sample['frames']
            assert sample['same_core'] <= sample['samples']
            if sample['stable']:
                assert sample['game_nice'] == sample['game_nice_end'] == 0
                assert sample['gl_nice'] == sample['gl_nice_end'] == -20
            yield sample


def summarize(runs):
    totals = Counter()
    hist = Counter()
    for row in runs:
        totals.update({k: v for k, v in row.items() if isinstance(v, int)})
        for bucket in row['hist_ms'].split():
            ms, count = map(int, bucket.split(':'))
            hist[ms] += count
    n = totals['frames']
    assert sum(hist.values()) == n
    p95 = sorted(hist.elements())[math.ceil(n * .95) - 1]
    print(runs[0]['variant'], runs[0]['mode'], len(runs), n, round(n * 1e9 / totals['wall_ns'], 2), p95,
          *(round(totals[key] / n / 1e6, 3) for key in ('cpu_ns', 'queue_ns', 'gl_ns', 'gl_queue_ns')),
          *(round(totals[key] / totals['swaps'], 3) for key in ('commands', 'empty', 'partial', 'wakes', 'timeouts')),
          round(totals['empty_ns'] / totals['swaps'] / 1e6, 3),
          round(totals['partial_ns'] / totals['swaps'] / 1e6, 3),
          round(100 * totals['gl_kernel_ticks'] / (totals['gl_kernel_ticks'] + totals['gl_user_ticks']), 1),
          totals['full_windows'])


if __name__ == '__main__':
    rows = list(load_rows(Path(sys.argv[1])))
    print('run fps game_nice_start game_nice_end samples stable')
    for row in rows:
        print(row['run'], round(row['frames'] * 1e9 / row['wall_ns'], 2),
              row['game_nice'], row['game_nice_end'], row['samples'], row['stable'])
    print('variant mode runs frames fps p95_ms game_ms ready_ms gl_ms gl_ready_ms '
          'commands empty partial wakes timeouts empty_ms partial_ms gl_kernel_pct full_windows')
    for variant in 'YXU':
        for mode in 'APSEBL':
            selected = [r for r in rows if r['mode'] == mode and r['variant'] == variant
                        and r['samples'] and r['stable']]
            if selected:
                summarize(selected)
