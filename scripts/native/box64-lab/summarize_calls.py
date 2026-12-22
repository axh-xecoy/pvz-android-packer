"""Report independent in-game windows and historical instruction samples."""
import csv
from pathlib import Path

DATA = Path(__file__).resolve().parents[3] / 'docs/benchmarks'


def rows(name, key):
    result = {}
    with (DATA / name).open(encoding='ascii', newline='') as src:
        for r in csv.DictReader(src):
            label = r.pop(key)
            if label in result:
                raise ValueError(f'Duplicate {label}')
            values = {k:float(v) for k,v in r.items()}
            if not all(0 <= v < float('inf') for v in values.values()):
                raise ValueError('Bad counter')
            result[label] = values
    return result


def report():
    old = rows('plc110-bridge-samples.csv', 'run')
    for pair in ('AF', 'BE', 'CD'):
        def total(*keys):
            return int(sum(old[k][name] for k in pair for name in keys))
        n = total('samples')
        w = total('wow64cpu','wow64','wow64win')
        calls = total('call','ret')
        print(pair, n, f'WoW64 {w} ({100*w/n:.2f}%), CALL+RET {calls} ({100*calls/n:.2f}%)')
    current = rows('any-an00-callret.csv', 'window')
    for phase in ('fog','menu'):
        for key, flag in [('a',1),('b',0),('c',1)]:
            r = current[key+phase]
            if (r['callret'] != flag or not r['swaps'] or not r['sampled'] or not r['wall_ns']
                    or not r['armed'] or r['armed'] != r['returned']
                    or any(r[k] for k in ['errors','rejected','aborted','partial'])):
                raise ValueError(f'Invalid window {key+phase}')
            n = r['swaps']
            print(key+phase, flag, f"{1e9*n/r['wall_ns']:.2f} FPS",
                  f"{r['cpu_ns']/n/1e6:.2f} ms CPU, {r['queue_ns']/n/1e6:.2f} ms queue")


if __name__ == '__main__':
    report()
