"""Validate the ARM Wine probes and compare matched process medians."""
import argparse
import csv
from pathlib import Path
import re
from statistics import median

from summarize import DATA, REPEATS
from summarize_wine import COUNTS, rows

ORDERS = ('wbf', 'bfw', 'fwb', 'fbw', 'bwf', 'wfb')
TESTS = {'cpu': REPEATS[:8], 'clock': COUNTS['clock'], 'wait': COUNTS['wait'],
         'dd': (32768, 32768), 'cpu-tuned': REPEATS[:8]}
HEADER = 'cycle config round mode count ticks frequency'.split()
HANDOFF = (256, 262144, 128, 128)


def sequence(test):
    counts = HANDOFF if test == 'handoff' else TESTS[test]
    rounds = 5 if test == 'handoff' else (6 if test in COUNTS else 7)
    for r in range(rounds):
        modes = range(len(counts))
        for m in (reversed(modes) if r % 2 and test not in COUNTS else modes):
            yield r, m, counts[m]


def parse(output, test, cycle, config):
    text = output.replace('\r', '')
    if 'private channel accepted' not in text:
        raise ValueError('No private Wine server')
    for k, flag in [('w', 'esync: up and running.'), ('f', 'starting FEX'), ('b', 'WowBox64')]:
        if (flag in text) != (config == k):
            raise ValueError('Unexpected backend')
    if test in COUNTS:
        yield from rows(text, test, cycle, config)
        return
    if test == 'handoff':
        timings = [tuple(map(int, x)) for x in re.findall(r'^sync ([0-3]) (\d+) (\d+)$', text, re.M)]
    elif test == 'dd':
        values = [(int(i), int(v, 16)) for i, v in re.findall(r'^probe (\d) ([a-f0-9]{8})$', text, re.M)]
        if (len(values) != 25 or values[:8] != [(i, 0) for i in range(8)] or
                values[8] != (8, 3) or values[9][0] != 9 or values[-1] != (2, 0)):
            raise ValueError('DirectDraw or D3D7 check failed')
        timings = [(i, t, values[9][1]) for i, t in values[10:-1]]
    else:
        timings = [tuple(map(int, x)) for x in re.findall(r'^cpu (\d) (\d+) (\d+)$', text, re.M)]
    for (r, m, n), (mode, ticks, hz) in zip(sequence(test), timings, strict=True):
        if m != mode or min(ticks, hz) <= 0:
            raise ValueError('Invalid probe timing')
        yield cycle, config, r, m, n, ticks, hz


def measure(path, test):
    samples = {}
    keys = [(i, k, *row) for i, order in enumerate(ORDERS) for k in order for row in sequence(test)]
    with path.open(encoding='ascii', newline='') as f:
        reader = csv.reader(f)
        if next(reader, []) != HEADER:
            raise ValueError('Invalid header')
        for key, row in zip(keys, reader, strict=True):
            i, k, r, m, n = key
            if row[:5] != list(map(str, key)):
                raise ValueError(f'Unexpected sample, expected {key}')
            ticks, hz = map(int, row[5:])
            if min(ticks, hz) <= 0:
                raise ValueError('Invalid duration')
            if r:
                samples.setdefault((i, k, m), []).append(1e9*ticks/hz/n)
    modes = HANDOFF if test == 'handoff' else TESTS[test]
    return {(k, m): [median(samples[i, k, m]) for i in range(len(ORDERS))]
            for k in 'wbf' for m in range(len(modes))}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--handoff', type=Path)
    args = parser.parse_args()
    if args.handoff:
        data = measure(args.handoff, 'handoff')
        for m, name in enumerate(('event poll', 'local poll', 'event round trip', 'local round trip')):
            print(name, 'ns, W/B/F', *(f'{median(data[k, m]):.2f}' for k in 'wbf'))
        raise SystemExit
    for test, counts in TESTS.items():
        data = measure(DATA / f'any-an00-armwine-{test}.csv', test)
        print(test, 'ns/iteration, median [min,max] per process: WoW64, wowbox64, FEX')
        for m in range(len(counts)):
            values = [data[k, m] for k in 'wbf']
            print(m, *(f'{median(v):.2f} [{min(v):.2f},{max(v):.2f}]' for v in values))
