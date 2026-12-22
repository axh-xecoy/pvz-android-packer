"""Recompute the Adreno 619 Wine I/O study. All inputs are aggregate counts."""
import csv
from pathlib import Path

from meter import OPS

ROOT = Path(__file__).resolve().parents[3] / "docs" / "benchmarks"


def load(name):
    with (ROOT / f"any-an00-wine-{name}.csv").open(encoding="utf8", newline="") as f:
        return [{k: v if k in {"window", "op", "scene"} else int(v)
                 for k, v in row.items()} for row in csv.DictReader(f)]


def check_window(row):
    if (row["locks"] != row["returned"] or row["locks"] <= 0 or row["swaps"] <= 0 or
            any(row[k] for k in ("errors", "rejected", "aborted", "partial"))):
        raise ValueError("incomplete frame window")


def summarize():
    windows, calls = load("windows"), load("calls")
    print("window fps wall_ms cpu_ms queue_ms remainder_ms")
    for w in windows:
        check_window(w)
        n = w["swaps"]
        wall, cpu, q = (w[k] / n / 1e6 for k in ("ns", "cpu_ns", "queue_ns"))
        print(w["window"], *(round(x, 3) for x in (1000/wall, wall, cpu, q, wall-cpu-q)))
        names = [r["op"] for r in calls if r["window"] == w["window"]]
        if names != (OPS if w["enabled"] else []):
            raise ValueError("missing or unexpected measurements")
    for scene in ("fog", "menu"):
        active = [w for w in windows if w["enabled"] and w["window"].endswith(scene)]
        samples = [r for r in calls if r["window"] in {w["window"] for w in active}]
        n = sum(w["swaps"] for w in active)
        print(scene, n, "swaps, calls/swap, ms/swap")
        for op in OPS:
            rows = [r for r in samples if r["op"] == op]
            count = sum(r["calls"] for r in rows)
            if count:
                print(op, round(count/n, 3), round(sum(r["ns"] for r in rows)/n/1e6, 3))
        pipes = [r for r in load("pipes") if r["scene"] == scene]
        for r in pipes:
            if sum(r[k] for k in ("read_server", "pselect6", "ppoll", "futex",
                                  "clock_nanosleep", "running")) != r["total"]:
                raise ValueError("unclassified syscall samples")
        print("read samples matched to wineserver:", sum(r["read_server"] for r in pipes))
    server, = load("server")
    check_window(server)
    print("wineserver CPU ms/swap", round(server["server_cpu_ns"]/server["swaps"]/1e6, 3))
    for r in load("loader"):
        print("loader", r["point"], r["op"], r["calls"], round(r["ns"]/1e6, 3), "ms")


if __name__ == "__main__":
    summarize()
