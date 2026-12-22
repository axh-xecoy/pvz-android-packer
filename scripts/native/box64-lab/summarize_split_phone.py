"""Aggregate the scan / split8 / scan phone runs using elapsed presentation time."""
from collections import defaultdict
import csv
from pathlib import Path

CSV = Path(__file__).resolve().parents[3] / 'docs/benchmarks/dual-split8-scenes.csv'


def summarize(path=CSV):
    groups = defaultdict(dict)
    with path.open(encoding='ascii', newline='') as stream:
        for r in csv.DictReader(stream):
            key = r['device'], r['build'], int(r['run']), r['scene']
            slot = int(r['window'])
            values = tuple(int(r[k]) for k in
                           'frames present_ns cpu_ns queued_ns under_25ms over_41ms max_ns'.split())
            frames, elapsed, cpu, queue, short, long, largest = values
            if (slot in groups[key] or min(frames, elapsed, cpu, largest) <= 0 or
                    min(queue, short, long) < 0 or short+long > frames or largest > elapsed):
                raise ValueError(f'Invalid sample {key} {slot}')
            groups[key][slot] = values
    expected = {(device, build, run, scene)
                for device in ('plc110', 'any-an00')
                for build, run in (('scan', 1), ('split8', 1), ('scan', 2))
                for scene in ('entry', 'fog', 'menu', 'second', 'back', 'steady')
                if not (scene == 'steady' and (build, run) == ('scan', 1))}
    # Discarded after the SurfaceFlinger ring no longer contained the last timestamp.
    expected.remove(('plc110', 'scan', 2, 'entry'))
    if groups.keys() != expected:
        raise ValueError(f'Unexpected scene coverage {groups.keys() ^ expected}')
    for key, samples in groups.items():
        if set(samples) != set(range(3 if key[-1] in ('fog', 'steady') else 1)):
            raise ValueError(f'Incomplete windows for {key}')
        frames, elapsed, cpu, queue, short, long, _ = map(sum, zip(*samples.values()))
        yield (*key, frames, frames*1e9/elapsed, cpu/frames/1e6, queue/frames/1e6,
               short*100/frames, long, max(v[-1] for v in samples.values())/1e6)


if __name__ == '__main__':
    print('device build run scene frames fps cpu_ms queue_ms under25_pct over41_count longest_ms')
    for row in summarize():
        print(*[round(x, 3) if isinstance(x, float) else x for x in row])
