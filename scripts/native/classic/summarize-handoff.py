"""Recompute scene presentation, producer cost and blocked time from the fixed trials."""
import csv
from collections import defaultdict
from pathlib import Path


def summarize(path):
    totals = defaultdict(lambda: defaultdict(int))
    seen = set()
    with path.open(encoding="ascii", newline="") as f:
        for row in csv.DictReader(f):
            build, scene, mode = (row.pop(k) for k in ("build", "scene", "mode"))
            key = build, scene, mode
            if key in seen:
                raise ValueError(f"Repeated trial {key}")
            seen.add(key)
            data = {k: int(v) for k, v in row.items() if v}
            if min(data.values()) < 0 or not data["frames"] or not data["present_ns"]:
                raise ValueError(f"Bad timing {key}")
            if build == "6040037":
                if (data["submitted"] != data["returned"] + data["deferred"]
                        or data["failed"] or data["busy"]
                        or abs(data["deferred"] - data["reclaimed"]) > 1):
                    raise ValueError(f"Check producer outcomes {key}")
            bucket = totals[build, "fog" if scene in ("fogA", "fogB") else scene, mode]
            for field, value in data.items():
                bucket[field] += value

    print("build scene mode FPS CPU_ms queued_ms under25/frames over41 publish_ms marker_ms wait_ms delays")
    for key, r in totals.items():
        n = r["frames"]
        print(*key, f'{n * 1e9 / r["present_ns"]:.2f}', f'{r["cpu_ns"] / n / 1e6:.2f}',
              f'{r["queued_ns"] / n / 1e6:.3f}', f'{r["under_25ms"]}/{n}', r["over_41ms"],
              *(f'{r[k + "_ticks"] / r["submitted"] / 10000:.3f}' for k in
                ("publish", "marker", "wait") if r["submitted"]),
              f'{r["sleeps"] / r["submitted"]:.2f}' if r["submitted"] else "")


if __name__ == "__main__":
    summarize(Path(__file__).resolve().parents[3] / "docs/benchmarks/any-an00-handoff.csv")
