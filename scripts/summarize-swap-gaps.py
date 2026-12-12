#!/usr/bin/env python3
"""Aggregate Gladio swap-request intervals for a stationary, verified scene."""
import argparse
from collections import Counter
import math
from pathlib import Path
import re

ROW = re.compile(r"^(\d+) swap n=(\d+).*?\| dt=([\d.]+)")
GAPS = re.compile(r"\| gap n=(\d+) avg=[\d.]+ms min=[\d.]+ms max=([\d.]+)ms gt50=(\d+) hist_ms=([\d:,]+)")
DRAWS = re.compile(r"\bglDrawArrays n=(\d+)")
BGRA = re.compile(r"bgra_pack_n=(\d+) bgra_orphan_n=(\d+) bgra_orphan_ms=([\d.]+) bgra_orphan_req_kb=([\d.]+)(?: bgra_pack_mask=([0-9a-fA-F]+))?")


def summarize(text, start, end):
    histogram = Counter()
    count = long_gaps = swaps = draws = draws_rows = rows = 0
    packed = orphans = pack_mask = 0
    duration = max_gap = orphan_ms = requested_kib = 0.0
    for line in text.splitlines():
        row = ROW.match(line)
        if row is None or not start <= int(row[1]) <= end:
            continue
        rows += 1
        swaps += int(row[2])
        duration += float(row[3])
        draw = DRAWS.search(line)
        if draw:
            draws_rows += 1
            draws += int(draw[1])
        bgra = BGRA.search(line)
        if bgra:
            packed += int(bgra[1])
            orphans += int(bgra[2])
            orphan_ms += float(bgra[3])
            requested_kib += float(bgra[4])
            pack_mask |= int(bgra[5] or '0', 16)
        gap = GAPS.search(line)
        if gap is None:
            raise ValueError(f"second {row[1]}: missing gap samples; choose a stable window")
        n, max_ms, over50, bins = gap.groups()
        entries = [tuple(map(int, pair.split(":"))) for pair in bins.split(",")]
        if sum(freq for _, freq in entries) != int(n) or any(not 0 <= ms <= 255 for ms, _ in entries):
            raise ValueError(f"second {row[1]}: incomplete or invalid histogram")
        for ms, freq in entries:
            histogram[ms] += freq
        count += int(n)
        max_gap = max(max_gap, float(max_ms))
        long_gaps += int(over50)
    if not count or duration <= 0:
        raise ValueError("no samples in selected window")
    print(f"{rows} windows, {duration:.2f}s; {swaps} swaps, {swaps / duration:.2f} swaps/s, {count} intervals")
    if draws_rows == rows and swaps:
        print(f"glDrawArrays per swap: {draws / swaps:.1f} (top-call entries)")
    if orphans:
        print(f"BGRA packed {packed}/{orphans}, mask 0x{pack_mask:02x}; "
              f"{requested_kib/orphans:.1f} KiB requested/orphan, {1000*orphan_ms/orphans:.2f} us/orphan")
    for percentile in (50, 95, 99):
        rank = math.ceil(count * percentile / 100)
        for ms, freq in sorted(histogram.items()):
            rank -= freq
            if rank <= 0:
                print(f"P{percentile}: {ms}–<{ms+1} ms" if ms < 255 else f"P{percentile}: >=255 ms")
                break
    print(f"max {max_gap:.1f} ms; >50 ms: {long_gaps}/{count} ({100 * long_gaps / count:.1f}%)")
    if count < 300:
        print("Warning: fewer than 300 intervals; tail estimates are coarse.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("--start", type=int, required=True, help="first perf-log t(s), inclusive")
    parser.add_argument("--end", type=int, required=True, help="last perf-log t(s), inclusive")
    args = parser.parse_args()
    try:
        summarize(args.log.read_text(encoding="utf-8-sig"), args.start, args.end)
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
