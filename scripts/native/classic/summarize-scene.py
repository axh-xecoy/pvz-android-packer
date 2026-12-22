"""Validate and summarize presentation intervals from the game's SurfaceView."""
import csv
from pathlib import Path
from statistics import median
from math import ceil


def summarize(path):
    runs = {}
    end = 0
    with path.open(newline="", encoding="ascii") as stream:
        rows = csv.reader(stream)
        if next(rows, None) != ["run", "scene", "index", "present_ns"]:
            raise ValueError("Unexpected header")
        for run, scene, index, stamp in rows:
            times = runs.setdefault((run, scene), [])
            if int(index) != len(times) or not end < int(stamp) < 2**62:
                raise ValueError(f"Out of order or repeated frame at line {rows.line_num}")
            end = int(stamp)
            times.append(end)
    if not runs:
        raise ValueError("No frames")
    for key, times in runs.items():
        if len(times) != 101:
            raise ValueError(f"{key} requires 100 full intervals")
        ms = sorted((b - a)/1e6 for a, b in zip(times, times[1:]))
        yield (*key, 1e9*len(ms)/(times[-1]-times[0]), median(ms), ms[ceil(.95*len(ms))-1], max(ms))


if __name__ == "__main__":
    path = Path(__file__).resolve().parents[3]/"docs/benchmarks/any-an00-gles-present.csv"
    print("run scene fps median_ms p95_ms max_ms")
    for run, scene, fps, p50, p95, worst in summarize(path):
        print(run, scene, f"{fps:.2f} {p50:.2f} {p95:.2f} {worst:.2f}")
