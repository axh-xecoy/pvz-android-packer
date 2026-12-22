"""Report in-context rendering and rejected scenes separately."""
import csv
from pathlib import Path

DATA = Path(__file__).resolve().parents[3] / 'docs/benchmarks/any-an00-gladio.csv'


def report():
    print('case mode fps wall_ms main_ms queue_ms gl_cpu_ms requests returned/locks aborted wait_ms')
    with DATA.open(encoding='ascii', newline='') as stream:
        for row in csv.DictReader(stream):
            case, mode = row.pop('case'), row.pop('mode')
            r = {k: int(v) for k, v in row.items()}
            n, locks, done = r['swaps'], r['locks'], r['returned']
            if (min(r.values()) < 0 or not n or n % 8 or not r['ns'] or not locks
                    or r['errors'] or r['rejected'] or mode not in ('s', 'o')
                    or done + r['aborted'] > locks):
                raise ValueError(f'Invalid window {case}/{mode}')
            if done:
                if (mode != 's' or done != locks or r['seq_last']-r['seq_first']+1 != done
                        or not 0 < r['batches'] <= r['commands'] or not r['submit_us_median']
                        or r['wine_draws'] != 2 * done):
                    raise ValueError(f'Incomplete native rendering {case}')
            elif any(r[k] for k in ('wait_ms','seq_first','seq_last','commands','batches','submit_us_median')):
                raise ValueError(f'Unexpected renderer data {case}')
            print(case, mode, f"{1e9*n/r['ns']:.2f}",
                  *(f'{r[k]/1e6/n:.2f}' for k in ('ns','cpu_ns','queue_ns','gl_ns')),
                  f"{r['requests']/n:.1f}", f"{done}/{locks}", r['aborted'],
                  f"{r['wait_ms']/done:.2f}" if done else '-')


if __name__ == '__main__':
    report()
