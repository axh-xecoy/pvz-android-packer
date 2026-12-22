"""Validate the two Wine ABI experiments and report wall ns per checked iteration."""
import csv
import re
from statistics import median

from summarize import DATA

ORDERS = ('pwe', 'wep', 'epw', 'ewp', 'wpe', 'pew')
COUNTS = {'wait': (65536, 4096, 512), 'clock': (65536, 65536)}
NAMES = ('GetCurrentThreadId', 'QueryPerformanceCounter', 'WaitForSingleObject')
LINE = re.compile(r'^pe32 ticks=([0-9]+) freq=([0-9]+) mode=([012])$', re.M)


def rows(output, kind, cycle, config):
    counts = COUNTS[kind]
    timings = LINE.findall(output.replace('\r', ''))
    if len(timings) != 6 * len(counts):
        raise ValueError('Incomplete PE output')
    for i, (ticks, freq, mode) in enumerate(timings):
        rnd, expected = divmod(i, len(counts))
        if int(mode) != expected or min(int(freq), int(ticks)) <= 0:
            raise ValueError('Unexpected PE output')
        yield cycle, config, rnd, expected, counts[expected], int(ticks), int(freq)


def measure(path, kind):
    counts = COUNTS[kind]
    expected = [(i, k, r, m) for i, order in enumerate(ORDERS) for k in order
                for r in range(6) for m in range(len(counts))]
    samples = {}
    with path.open(encoding='ascii', newline='') as f:
        reader = csv.DictReader(f)
        for row, key in zip(reader, expected, strict=True):
            i, k, r, m = key
            if (int(row['cycle']), row['config'], int(row['round']), int(row['mode'])) != key:
                raise ValueError(f'Missing or misordered record {key}')
            n, ticks, hz = (int(row[col]) for col in ('count', 'ticks', 'frequency'))
            if n != counts[m] or min(ticks, hz) <= 0:
                raise ValueError(f'Invalid timing {key}')
            samples[key] = 1e9 * ticks / hz / n
    return {(k, m): [median(samples[i, k, r, m] for r in range(1, 6)) for i in range(6)]
            for k in 'pwe' for m in range(len(counts))}


if __name__ == '__main__':
    for kind in COUNTS:
        values = measure(DATA / f'any-an00-wine-{kind}.csv', kind)
        for (config, mode), v in values.items():
            print(kind, config, NAMES[mode],
                  f'{median(v):.2f} ns [{min(v):.2f}, {max(v):.2f}]')
