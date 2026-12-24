"""Summarize scene-sched.c traces between two CLOCK_MONOTONIC timestamps."""
import argparse
import bisect
import csv
import json


def interval(stream, start_ns, end_ns):
    times, samples = [], []
    for row in csv.DictReader(stream):
        a, b = int(row['start_ns']), int(row['end_ns'])
        if b < a or (times and a <= times[-1]):
            raise ValueError('Invalid sample clock')
        times.append((a + b) // 2)
        samples.append(tuple(int(row[name]) for name in
                             ('cpu_ns', 'queue_ns', 'slices', 'minflt', 'majflt', 'map_bytes')))
    if not times or not times[0] <= start_ns < end_ns <= times[-1]:
        raise ValueError('Interval outside trace')
    # Use the first sample at or after each boundary. Report actual span and
    # skew, since the kernel counters are not continuous between switches.
    i = bisect.bisect_left(times, start_ns)
    j = bisect.bisect_left(times, end_ns)
    if i == j:
        raise ValueError('No complete sample interval')
    for prev, cur in zip(samples[i:j], samples[i+1:j+1]):
        if any(x > y for x, y in zip(prev, cur)) or (prev[-1] < 0) != (cur[-1] < 0):
            raise ValueError('Inconsistent counters or map')
    cpu, queue, slices, minor, major, growth = (y-x for x, y in zip(samples[i], samples[j]))
    return dict(wall_ns=times[j]-times[i], cpu_ns=cpu, queue_ns=queue, slices=slices,
                process_minflt=minor, process_majflt=major,
                map_growth=None if samples[i][-1] < 0 else growth,
                start_skew_ns=times[i]-start_ns, end_skew_ns=times[j]-end_ns)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trace', type=argparse.FileType('r'))
    parser.add_argument('start_ns', type=int)
    parser.add_argument('end_ns', type=int)
    args = parser.parse_args()
    print(json.dumps(interval(args.trace, args.start_ns, args.end_ns)))
