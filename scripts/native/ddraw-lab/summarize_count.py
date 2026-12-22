"""Summarize the fog count experiment. Keep the dual-run check separate."""
import argparse
import csv
from collections import Counter, defaultdict
from pathlib import Path


def read_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            name, mode = row.pop("run"), row.pop("mode")
            hist = Counter()
            for item in row.pop("hist_ms").split():
                ms, n = map(int, item.split(":"))
                if not 0 <= ms <= 160 or n <= 0:
                    raise ValueError(f"{name}: invalid histogram bin")
                hist[ms] += n
            stats = Counter({k: int(v) for k, v in row.items()})
            frames = stats["frames"]
            if not frames or stats["wall_ns"] <= 0 or sum(hist.values()) != frames:
                raise ValueError(f"{name}: missing frames or elapsed time")
            if mode not in ("C", "U", "V", "X", "Y", "Z") or stats["errors"]:
                raise ValueError(f"{name}: unknown mode or count mismatch")
            if stats["checked"] != (stats["calls"] if mode == "Z" else 0):
                raise ValueError(f"{name}: unexpected number of dual evaluations")
            if "hits" in stats and mode in ("C", "Z"):
                if stats["hits"] + stats["misses"] != stats["calls"]:
                    raise ValueError(f"{name}: incomplete cache statistics")
            yield name, mode, stats, hist


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    args = parser.parse_args()
    totals, histograms = defaultdict(Counter), defaultdict(Counter)
    seen = set()
    for name, mode, stats, hist in read_rows(args.csv):
        if name in seen:
            raise ValueError(f"Duplicate run {name}")
        seen.add(name)
        if "gl_nice" in stats:
            # Group by observed values; a requested priority need not persist.
            mode = f"{name[0]}/{mode}/nice={stats['gl_nice']}"
        totals[mode].update(stats)
        histograms[mode].update(hist)
    if not seen:
        raise ValueError("No runs")
    threads = any("gl_ns" in row for row in totals.values())
    print("mode frames calls/frame check_count wall_ms cpu_ms queue_ms rate_hz p95_ms"
          + (" gl_ms gl_queue_ms" if threads else ""))
    for mode, row in sorted(totals.items()):
        n = row["frames"]
        elapsed = row["wall_ns"]
        count = 0
        for ms, freq in sorted(histograms[mode].items()):
            count += freq
            if 100 * count >= 95 * n:
                break
        print(mode, n, f"{row['calls']/n:.1f}", row["checked"],
              *(f"{row[k] / n / 1e6:.2f}" for k in ("wall_ns", "cpu_ns", "queue_ns")),
              f"{n * 1e9 / elapsed:.2f}", ms if ms < 160 else ">=160",
              *([f"{row[k] / n / 1e6:.2f}" for k in ("gl_ns", "gl_queue_ns")] if threads else []))


if __name__ == "__main__":
    main()
