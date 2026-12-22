"""Recompute independent GL swap and DirectDraw lock windows from the Adreno trial."""
import csv
from pathlib import Path

DATA = Path(__file__).resolve().parents[3] / "docs/benchmarks/any-an00-atlas.csv"


def report():
    print("run mode FPS main_ms GL_ms requests draws atlas_misses")
    with DATA.open(encoding="ascii", newline="") as f:
        for row in csv.DictReader(f):
            name, mode = row.pop("run"), row.pop("mode")
            r = {k: int(v) for k, v in row.items()}
            frames, locks = r["swaps"], r["locks"]
            if (mode not in {"b", "i", "n", "o"} or min(r.values()) < 0 or
                    not frames or frames % 8 or not locks or not r["ns"] or
                    r["groups"] != r["constant"] + r["uploads"] or
                    r["draw"] != r["offered"] - r["accepted"] + r["batches"] or
                    not r["atlas"] <= r["accepted"] <= r["offered"] or
                    r["errors"] or r["mapfail"] or r["fail"]):
                raise ValueError(f"Inconsistent counters in {name}/{mode}")
            print(name, mode, f"{frames * 1e9 / r['ns']:.2f}",
                  f"{r['main_ns'] / frames / 1e6:.2f}", f"{r['gl_ns'] / frames / 1e6:.2f}",
                  f"{r['requests'] / frames:.1f}", f"{r['draw'] / locks:.1f}",
                  f"{(r['accepted'] - r['atlas']) / locks:.1f}")


if __name__ == "__main__":
    report()
