"""Summarize complete frames captured by instrument.py --profile."""
from collections import defaultdict
import argparse
import csv
from math import ceil
from pathlib import Path
from statistics import fmean

GROUPS = ("draw", "texture", "state", "scene", "lock", "blit", "flip")
COLUMNS = ["seq", "mode", "kind", "hz", "elapsed"] + [g + suffix for g in GROUPS for suffix in ("_calls", "_ticks")]


def read_frames(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        previous = None
        for i, row in enumerate(csv.reader(f)):
            if not i and row == COLUMNS:
                continue
            if len(row) != len(COLUMNS):
                raise ValueError(f"{path}: incomplete frame")
            data = dict(zip(COLUMNS, map(int, row)))
            if previous is not None and data["seq"] <= previous:
                raise ValueError(f"{path}: unordered frames")
            previous = data["seq"]
            if min(data.values()) < 0 or not data["hz"] or not data["elapsed"]:
                raise ValueError(f"{path}: invalid clock or count")
            if data["kind"] != {2: 1, 6: 2}.get(previous % 8, 0) or data["flip_calls"] != bool(data["kind"]):
                raise ValueError(f"{path}: invalid Flip boundary")
            for g in GROUPS:
                if (not data["kind"] and data[g + "_calls"]) or (not data[g + "_calls"] and data[g + "_ticks"]):
                    raise ValueError(f"{path}: inconsistent {g} counters")
            if sum(data[g + "_ticks"] for g in GROUPS) > data["elapsed"]:
                raise ValueError(f"{path}: nested time counted twice")
            yield data


def summary(frames):
    by_kind = [[f for f in frames if f["kind"] == k] for k in range(3)]
    plain, measured, control = by_kind
    if not all(by_kind) or len({f["mode"] for f in frames}) != 1 or len({f["hz"] for f in frames}) != 1:
        raise ValueError("Need all three clock groups in one mode at the same frequency")
    scale = 1000 / plain[0]["hz"]
    plain_ms, measured_ms, control_ms = [fmean(f["elapsed"] for f in part) * scale for part in by_kind]
    # Remove the per-call cost estimated by the paired timer controls.
    # Do not force negative estimates to zero or label the residual as game CPU.
    def calibrated(g):
        n = sum(f[g + "_calls"] for f in measured)
        c = sum(f[g + "_calls"] for f in control)
        if n and not c:
            raise ValueError(f"Missing empty clock pairs for {g}")
        background = sum(f[g + "_ticks"] for f in control) * n / c if c else 0
        return (sum(f[g + "_ticks"] for f in measured) - background) * scale / len(measured)
    times = {g: calibrated(g) for g in GROUPS}
    spans = sorted(f["elapsed"] for f in plain)
    return {"mode": plain[0]["mode"], "frames": len(frames), "sampled": len(measured),
            "ordinary": len(plain), "flips_s": 1000 / plain_ms,
            "p95_ms": spans[ceil(.95 * len(spans)) - 1] * scale,
            "over50_pct": 100 * sum(t * 20 > plain[0]["hz"] for t in spans) / len(spans),
            "plain": plain_ms, "timed": measured_ms, "control": control_ms,
            **times, "d3d7": sum(times[g] for g in GROUPS[:4]), "other": plain_ms - sum(times.values()),
            "draw_calls": fmean(f["draw_calls"] for f in measured)}


def block_stats(path, frames):
    """Validate the sequence ranges and weight GL and thread samples separately."""
    totals = defaultdict(lambda: defaultdict(int))
    offset = 0
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            first, last, mode = (int(row[k]) for k in ("first", "last", "mode"))
            size = last - first + 1
            part = frames[offset:offset + size]
            if size <= 0 or len(part) != size or any(
                    x["seq"] != first + i or x["mode"] != mode for i, x in enumerate(part)):
                raise ValueError(f"Trace disagrees with {row['block']}")
            offset += size
            data = totals[mode]
            for k in ("swaps", "draws", "reads"):
                data[k] += int(row[k])
            sched = [row[k] for k in ("sched_first", "sched_last", "runtime_ns", "runqueue_ns")]
            if any(sched):
                start, end, run, wait = map(int, sched)
                if not first <= start < end <= last or min(run, wait) < 0:
                    raise ValueError(f"Invalid schedstat for {row['block']}")
                data["intervals"] += end - start
                data["run"] += run
                data["wait"] += wait
    if offset != len(frames):
        raise ValueError("Unassigned frames")
    result = {}
    for mode, data in totals.items():
        swaps = data["swaps"]
        result[mode] = {"gl_draws_swap": data["draws"] / swaps, "reads_swap": data["reads"] / swaps}
        if data["intervals"]:
            for k in ("run", "wait"):
                result[mode][k + "_ms"] = data[k] / data["intervals"] / 1e6
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("traces", nargs="+", type=Path)
    parser.add_argument("--blocks", type=Path, help="Companion GL and scheduler CSV, in trace order")
    args = parser.parse_args()
    rows = [frame for path in args.traces for frame in read_frames(path)]
    stats = block_stats(args.blocks, rows) if args.blocks else {}
    modes = defaultdict(list)
    for frame in rows:
        modes[frame["mode"]].append(frame)
    for mode, frames in modes.items():
        values = summary(frames)
        values.update(stats.get(mode, {}))
        print(" ".join(f"{k}={v:.3f}" if isinstance(v, float) else f"{k}={v}"
                       for k, v in values.items()))
