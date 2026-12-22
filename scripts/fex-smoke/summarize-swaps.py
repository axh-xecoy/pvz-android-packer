"""Check contiguous GLAB samples and report interval-weighted swap statistics."""
import argparse
import csv
from pathlib import Path


def summarize(rows):
    if len(rows) < 2:
        raise ValueError("Need at least two samples per window")
    for a, b in zip(rows, rows[1:]):
        if (len(a) != 5 or len(b) != 5 or a[:2] != b[:2] or b[2] - a[2] != 16
                or b[3] <= a[3] or b[4] < a[4]):
            raise ValueError(f"Invalid sample pair: {a}, {b}")
    swaps, wall, cpu = (rows[-1][i] - rows[0][i] for i in (2, 3, 4))
    return swaps, swaps * 1e9 / wall, wall / swaps / 1e6, cpu / swaps / 1e6


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    windows = {}
    endpoints = {}
    with parser.parse_args().csv.open(newline="", encoding="utf8") as f:
        data = csv.reader(f)
        if next(data, None) != ["run", "scene", "pid", "tid", "swap", "wall_ns", "cpu_ns"]:
            raise ValueError("Unexpected header")
        for run, scene, *fields in data:
            row = tuple(map(int, fields))
            if not run or not scene or len(row) != 5 or min(row) < 0 or row[2] % 16:
                raise ValueError(f"Invalid sample on line {data.line_num}")
            windows.setdefault((run, scene), []).append(row)
    if not windows:
        raise ValueError("Missing samples")
    for (run, scene), rows in windows.items():
        n, fps, wall, cpu = summarize(rows)
        if run in endpoints:
            last = endpoints[run]
            first = rows[0]
            # Adjacent samples can share one endpoint, never an interval.
            if last != first and (last[:2] != first[:2] or last[2] >= first[2]
                                  or last[3] >= first[3] or last[4] > first[4]):
                raise ValueError("Overlapping windows or changed process")
        endpoints[run] = rows[-1]
        print(f"{run} {scene} {n} swaps: {fps:.2f}/s, {wall:.2f} ms, thread CPU {cpu:.2f} ms")


if __name__ == "__main__":
    main()
