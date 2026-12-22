"""Attribute main-thread simpleperf samples using Box64 ARM64 instruction maps.

Input for each prefix is PREFIX.dump (simpleperf dump) and PREFIX.maps
(/proc/PID/maps from the same run). Never combine process lifetimes.
Only aggregated counts are printed. Region bounds are module-relative.
"""
import argparse
import csv
import mmap
import re
import sys
from bisect import bisect_left, bisect_right
from collections import Counter
from pathlib import Path

# Some Box64 mnemonics are not newline terminated. Find the next header
# independently of line boundaries. Size is an instruction count, not bytes.
HEADER = re.compile(rb"0x([0-9a-fA-F]+) (\d+) ")
SAMPLE = re.compile(r"^ +ip 0x([0-9a-fA-F]+)\n +pid (\d+), tid (\d+)$", re.M)
REGION = re.compile(rb"(?:^|/)([^/]+) \+ 0x([0-9a-fA-F]+)$")
FIELDS = ("region", "exe_other", "wined3d", "ddraw", "jit_other",
          "box64", "libGL", "libc", "native_other", "unresolved")


def main_samples(dump, pid):
    matches = SAMPLE.findall(dump)
    if not matches or len(matches) != dump.count("record sample:"):
        raise ValueError("Missing or unrecognized simpleperf records")
    counts = Counter(int(pc, 16) for pc, proc, tid in matches if int(proc) == int(tid) == pid)
    if not counts:
        raise ValueError("No main-thread samples for PID")
    return counts


def index_jit(data, pcs, instructions=None):
    """Resolve just the sampled PCs. Reused addresses are ambiguous without timestamps."""
    pcs = sorted(set(pcs))
    labels = {}
    for match in HEADER.finditer(data):
        start = int(match[1], 16)
        end = start + 4 * int(match[2])
        i = bisect_left(pcs, start)
        if i == len(pcs) or pcs[i] >= end:
            continue
        offset = match.end()
        stop = data.find(b":", offset, offset + 2048)
        if stop < 0:
            continue
        label = data[offset:stop]
        if b"\n" in label or HEADER.search(label):
            continue
        if instructions is not None:
            # The next header may immediately follow a truncated mnemonic.
            raw = re.split(rb"0x[0-9a-fA-F]+ \d+ |[\r\n]", data[stop+1:stop+65], 1)[0]
            op, _, arg = raw.upper().partition(b' ')
            info = (op, int(match[2]), arg)
        while i < len(pcs) and pcs[i] < end:
            pc = pcs[i]
            labels[pc] = label if labels.get(pc, label) == label else None
            if instructions is not None:
                if labels[pc] is None or instructions.get(pc, info) != info:
                    instructions[pc] = None
                else:
                    instructions[pc] = info
            i += 1
    return labels


def native_ranges(text):
    starts, ranges = [], []
    for line in text.splitlines():
        parts = line.split(None, 5)
        start, end = (int(value, 16) for value in parts[0].split("-"))
        if "x" in parts[1] and len(parts) == 6 and parts[5].startswith("/"):
            starts.append(start)
            ranges.append((end, parts[5].rsplit("/", 1)[-1]))
    return starts, ranges


def classify(pc, labels, maps, exe, lo, hi):
    if pc in labels:
        label = labels[pc]
        if label is None:
            return "unresolved"
        m = REGION.search(label)
        if m:
            name = m[1].decode(errors="replace").lower()
            if name == exe.lower():
                return "region" if lo <= int(m[2], 16) < hi else "exe_other"
            if name in ("wined3d.dll", "ddraw.dll"):
                return name[:-4]
        return "jit_other"
    starts, ranges = maps
    index = bisect_right(starts, pc) - 1
    if index < 0 or pc >= ranges[index][0]:
        return "unresolved"
    name = ranges[index][1]
    if name == "box64":
        return name
    for lib in ("libGL", "libc"):
        if name.startswith(lib + ".so"):
            return lib
    return "native_other"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--jit", type=Path, required=True)
    parser.add_argument("--exe", required=True)
    parser.add_argument("--region", type=lambda x: int(x, 0), nargs=2, required=True,
                        metavar=("START", "EXCLUSIVE_END"))
    parser.add_argument("prefix", type=Path, nargs="+")
    args = parser.parse_args()
    if not 0 <= args.region[0] < args.region[1]:
        parser.error("Expected a nonempty region")
    runs = {p: main_samples(Path(str(p) + ".dump").read_text(encoding="utf-8"), args.pid)
            for p in args.prefix}
    with args.jit.open("rb") as file, mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as data:
        labels = index_jit(data, (pc for counts in runs.values() for pc in counts))
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("run", "samples", *FIELDS))
    for p, counts in runs.items():
        maps = native_ranges(Path(str(p) + ".maps").read_text(encoding="utf-8"))
        totals = Counter()
        for pc, count in counts.items():
            totals[classify(pc, labels, maps, args.exe, *args.region)] += count
        writer.writerow((p.name, sum(counts.values()), *(totals[key] for key in FIELDS)))


if __name__ == "__main__":
    main()
