"""Verify independent Adreno scheduler and D3D7 captures. No device required."""
import csv
from collections import defaultdict
from pathlib import Path

from summarize_frames import read_frames, summary


DATA = Path(__file__).resolve().parents[3] / "docs/benchmarks"


def rows(name):
    with (DATA / f"any-an00-fog-{name}.csv").open(encoding="utf-8", newline="") as f:
        yield from csv.DictReader(f)


def cpu_report():
    groups = defaultdict(list)
    end = 0
    for r in rows("cpu"):
        n = int(r["frames"])
        first, last = int(r["first"]), int(r["last"])
        if first < end or last - first != n or n <= 0 or n % 8:
            raise ValueError(f"Invalid exchange range in {r['run']}")
        end = last
        for fields in ("cpu q other", "glcpu glq glother"):
            if abs(sum(float(r[k]) for k in fields.split()) - float(r["wall"])) > 0.001:
                raise ValueError(f"Inconsistent scheduler deltas in {r['run']}")
        if float(r["draw"]) != float(r["solid"]) + float(r["extra"]):
            raise ValueError(f"Inconsistent color counts in {r['run']}")
        groups[r["scene"], r["mode"]].append(r)

    print("scene mode swaps fps wall cpu ready other gl_cpu finish groups requests")
    for (scene, mode), group in groups.items():
        n = sum(int(r["frames"]) for r in group)

        def mean(key):
            return sum(float(r[key]) * int(r["frames"]) for r in group) / n

        print(scene, mode, n, f"{1000 / mean('wall'):.2f}",
              *(f"{mean(k):.2f}" for k in "wall cpu q other glcpu finish draw req".split()))
        if mode == "P":
            print("  GL", *(f"{k}={mean(k):.2f}" for k in "recv all shader attr submit flush".split()))


def phase_report():
    frames = list(read_frames(DATA / "any-an00-fog-phases.csv"))
    scenes = defaultdict(list)
    pos = 0
    for block in rows("blocks"):
        first, last = int(block["first"]), int(block["last"])
        n = last - first + 1
        part = frames[pos:pos+n]
        # The thread snapshots cover their own window at eight-swap granularity.
        if (n <= 0 or len(part) != n or abs(int(block["swaps"]) - n) > 8
                or any(f["seq"] != first + i or f["mode"] != int(block["mode"])
                       for i, f in enumerate(part))):
            raise ValueError(f"Invalid Flip range in {block['block']}")
        pos += n
        scenes[block["scene"]].extend(part)
    if pos != len(frames):
        raise ValueError("Unassigned Flip samples")

    print("scene frames timed_frames plain_ms draw texture state scene d3d7 flip residual")
    for scene, part in scenes.items():
        values = summary(part)
        print(scene, len(part), values["sampled"],
              *(f"{values[k]:.3f}" for k in "plain draw texture state scene d3d7 flip other".split()))


if __name__ == "__main__":
    cpu_report()
    phase_report()
