"""Validate the three-frame TL replay and compare like-for-like rounds."""
import argparse
import csv
from collections import defaultdict
from math import isfinite
from pathlib import Path
from statistics import median
import struct


def report(path):
    groups = defaultdict(dict)
    layout = {}
    with path.open(newline="", encoding="utf-8-sig") as data:
        for row in csv.DictReader(data):
            key = int(row["frame"]), int(row["round"])
            mode = row["variant"]
            counts = tuple(int(row[k]) for k in ("commands", "layers", "vertices"))
            draws = int(row["draws"])
            samples = int(row["samples"])
            values = tuple(float(row[k]) for k in ("p50_ms", "p95_ms", "cpu_ms"))
            if (row["pixels"] != "equal" or key in groups[mode] or samples < 1 or
                    not 0 < draws <= counts[0] or min(counts) <= 0 or
                    (mode == "single" and draws != counts[0]) or
                    layout.setdefault(key[0], counts) != counts or
                    not all(isfinite(v) and v > 0 for v in values) or values[1] < values[0]):
                raise ValueError(f"Invalid sample {mode} {key}")
            groups[mode][key] = (samples, draws, *values)
    cases = {"array", "bridge"} if "bridge" in groups else {"single", "page", "array"}
    expected = {(f, r) for f in layout for r in range(3)}
    if set(groups) != cases or any(set(g) != expected for g in groups.values()):
        raise ValueError("Missing variants or incomplete rounds")
    print(path.name, "samples draws p50_ms p95_ms cpu_ms")
    for mode, group in groups.items():
        n, *columns = zip(*group.values())
        print(mode, sum(n), *(median(c) for c in columns))
    if "bridge" in cases:
        diffs = []
        for key, a in groups["array"].items():
            b = groups["bridge"][key]
            if a[1] != b[1]:
                raise ValueError("Mismatched draw counts")
            diffs.append(b[2] - a[2])
        print(f"paired p50 difference {median(diffs):.4f} ms")


def inspect(path, previous):
    raw = path.read_bytes()
    magic, w, h, n, v, s, textures, errors = struct.unpack_from("<8I", raw)
    first = 32 + 112*s
    base = first + 32*n
    if magic != 0x314c5450 or errors or not n or len(raw) != base + 32*v:
        raise ValueError("Incomplete TL capture")
    draws = list(struct.iter_unpack("<8I", raw[first:base]))
    sizes = {d[3]: d[4:6] for d in draws if d[3]}
    if len(sizes) != textures or sum(d[2] for d in draws) != v:
        raise ValueError("Inconsistent packet counts")
    changes = [sum(a[i] != b[i] for a, b in zip(draws, draws[1:])) for i in (3, 6, 7)]
    print(f"{path.name} {w}x{h} bytes={len(raw)} draws={n} vertices={v} states={s} textures={textures}",
          f"texels={sum(x*y for x, y in sizes.values())} texture/state/barrier changes={changes}")
    if previous and previous[:base] == raw[:base]:
        offset = base
        changed = 0
        for d in draws:
            end = offset + 32*d[2]
            changed += raw[offset:end] != previous[offset:end]
            offset = end
        print(f"identical command headers, {changed} draws with changed vertex bytes")
    return raw


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="+")
    previous = None
    for path in parser.parse_args().files:
        if path.suffix == ".tl":
            previous = inspect(path, previous)
        else:
            report(path)
