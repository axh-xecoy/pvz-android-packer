"""Check and pool block-level results from the DirectDraw diagnostic build."""
import argparse
from collections import Counter, defaultdict
import csv
import math
from pathlib import Path

MODES = ("baseline", "GPU", "state", "GPU+state", "vertices", "GPU+vertices",
         "D3D7", "GPU+D3D7")
BATCH_MODES = {"a": "same texture", "b": "atlas batch", "c": "atlas single",
               "d": "shared cache", "e": "shared stream", "f": "wide atlas",
               "g": "wide+reserve", "h": "reserve", "i": "single page", "j": "page+reserve"}


def check_batches(block, mode, data):
    if mode == 7:
        valid = not any(data[k] for k in ("offered", "accepted", "batches", "atlas", "copies"))
    else:
        valid = (0 < data["batches"] <= data["accepted"] <= data["offered"]
                 and 0 <= data["atlas"] <= data["accepted"]
                 and bool(data["atlas"]) == (mode != "a")
                 and (data["batches"] == data["accepted"]) == (mode == "c")
                 and data["offered"] - data["accepted"] + data["batches"] == data["d3d_draw"])
    if not valid:
        raise ValueError(f"{block}: inconsistent batch counters")
    if "large" in data:
        if not (0 <= data["largehits"] <= min(data["large"], data["reuse"])
                and data["large"] <= data["d3d_draw"]
                and (mode in ("d", "g", "h", "j") or not data["largehits"])
                and not data.get("reservefail", 0)):
            raise ValueError(f"{block}: inconsistent stream counters")


def percentile(histogram, q):
    rank = math.ceil(sum(histogram.values()) * q / 100)
    for ms in sorted(histogram):
        rank -= histogram[ms]
        if rank <= 0:
            return ms
    raise ValueError("empty histogram")


def read_blocks(path):
    groups = defaultdict(list)
    last = -1
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            block = row.pop("block")
            hist = Counter()
            for entry in row.pop("hist_ms_count").split():
                ms, n = map(int, entry.split("="))
                if not 0 <= ms <= 255 or n <= 0 or ms in hist:
                    raise ValueError(f"{block}: invalid histogram")
                hist[ms] = n
            code = row.pop("mode")
            key = code if code in BATCH_MODES else int(code)
            mode = 7 if key in BATCH_MODES else key
            data = {k: float(v) if "." in v else int(v) for k, v in row.items()}
            if key in BATCH_MODES or "offered" in data:
                check_batches(block, key, data)
            if mode not in range(8) or not last < data["first_t"] < data["last_t"]:
                raise ValueError(f"{block}: unknown mode or overlapping times")
            last = data["last_t"]
            if data["seconds"] <= 0 or data["swaps"] <= 0 or data["d3d_draw"] <= 0:
                raise ValueError(f"{block}: missing duration or draws")
            if sum(hist.values()) != data["intervals"] or any(
                    percentile(hist, q) != data[f"p{q}_ms_floor"] for q in (50, 95, 99)):
                raise ValueError(f"{block}: histogram differs from summary")
            if (not data["forced_total"] or data["hits_total"] != data["forced_total"]
                    or (mode & 1 and data["get_tex_image"] != 0)
                    or (not mode & 1 and abs(data["get_tex_image"] - data["swaps"]) > 3)
                    or bool(mode & 2) != bool(data["stream"])
                    or bool(mode & 4) != bool(data["reuse"])
                    or not 0 <= data["reuse"] <= data["d3d_draw"]):
                raise ValueError(f"{block}: counters inconsistent with expected scene or mode")
            groups[key].append((data, hist))
    return groups


def summarize(blocks):
    total = Counter()
    histogram = Counter()
    for data, hist in blocks:
        total.update(data)
        histogram.update(hist)
    swaps = total["swaps"]
    # The benchmark device reported CLK_TCK=100 in the PerfLog header.
    return (swaps, swaps / total["seconds"], *(percentile(histogram, q) for q in (50, 95, 99)),
            100 * total["gt50_ms"] / total["intervals"],
            10 * (total["game_ut_ticks"] + total["game_st_ticks"]) / swaps,
            total["draws"] / swaps, 100 * total["reuse"] / total["d3d_draw"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    groups = read_blocks(parser.parse_args().csv)
    print("mode          runs  swaps  swap/s  p50 p95 p99   >50ms  CPU_ms   draws  reuse")
    for key in (0, 1, 6, 7, 2, 4, 3, 5, *BATCH_MODES):
        if key in groups:
            label = BATCH_MODES[key] if key in BATCH_MODES else MODES[key]
            print(f"{label:13} {len(groups[key]):4} " +
                  "{:6} {:7.2f}  {:3} {:3} {:3} {:6.2f}% {:7.2f} {:7.1f} {:5.1f}%".format(
                      *summarize(groups[key])))
