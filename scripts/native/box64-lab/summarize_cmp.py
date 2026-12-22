"""Recompute the Box64 CMP gameplay measurements from contiguous frame windows."""
import argparse
import csv
from pathlib import Path


def load(path, loop=False):
    expected = {'base': 'small-base', 'cmp': 'small-cmp', 'back': 'small-base',
                'built': 'small-cmp', 'stock': 'stock'}
    if loop:
        expected = {'first': 'small-loop', 'mid': 'small-cmp', 'again': 'small-loop',
                    'single': 'small-loop'}
    windows = {(run, scene, i) for run in expected for scene, n in [('fog', 2), ('menu', 1)]
               for i in range(n)}
    extra = 'single' if loop else 'cmp'
    windows.update({(extra, 'return', 0), (extra, 'page2', 0)})
    results = {}
    with path.open(encoding='ascii', newline='') as f:
        for row in csv.DictReader(f):
            run = row['run']
            key = run, row['scene'], int(row['window'])
            if key not in windows or row['build'] != expected[run]:
                raise ValueError(f'Duplicate or unexpected measurement {key}')
            windows.remove(key)
            frames, ns, cpu, queue = (int(row[k]) for k in
                                      ('intervals', 'elapsed_ns', 'main_cpu_ns', 'ready_ns'))
            if not (frames > 0 and 0 < cpu <= ns and queue >= 0):
                raise ValueError(f'Invalid counters {key}')
            results[key] = frames, ns, cpu, queue
    if windows:
        raise ValueError(f'Missing measurements {windows}')
    return results


def totals(samples):
    frames, ns, cpu, queue = map(sum, zip(*samples))
    return frames * 1e9 / ns, cpu * 1e-6 / frames, queue * 1e-6 / frames


def report(results, loop=False):
    print('run scene window fps main_cpu_ms ready_ms')
    for key, row in results.items():
        print(*key, *(f'{x:.2f}' for x in totals([row])))
    pairs = [(('base', 'back'), ('cmp',)), (('stock',), ('built',))]
    if loop:
        pairs = [(('mid',), ('first', 'again')), (('mid',), ('single',))]
    for control, candidate in pairs:
        def fog(runs):
            return totals([results[r, 'fog', i] for r in runs for i in (0, 1)])
        a, b = fog(control), fog(candidate)
        print(f'{"+".join(candidate)} vs {"+".join(control)} fog: {a[0]:.2f} -> {b[0]:.2f} FPS '
              f'({100*(b[0]/a[0]-1):+.1f}%), CPU {a[1]:.2f} -> {b[1]:.2f} ms '
              f'({100*(b[1]/a[1]-1):+.1f}%)')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--loop', action='store_true')
    args = parser.parse_args()
    tag = 'loop' if args.loop else 'cmp'
    data = Path(__file__).resolve().parents[3] / f'docs/benchmarks/any-an00-{tag}-scenes.csv'
    report(load(data, args.loop), args.loop)
