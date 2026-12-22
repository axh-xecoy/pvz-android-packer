"""Reduce private Box64 lab captures to aggregate CSV, or summarize the CSV."""
import csv
from pathlib import Path
import re
import sys


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def intervals(a, b):
    """Recover total long-gap duration, never assume one stall per log line."""
    parts = b['hist'].split(',')
    slow = int(parts[0])
    fast = [tuple(map(int, item.split(':'))) for item in parts[1:]]
    require(all(0 <= ms < 160 and n > 0 for ms, n in fast), 'invalid histogram')
    frames = b['frames'] - a['frames']
    require(frames > 0 and frames == slow + sum(n for ms, n in fast), 'missing frames')
    ms = b['t'] - a['t']
    elapsed = ms - sum(m * n for m, n in fast)
    require(ms > 0 and elapsed >= 160 * slow and (slow or elapsed == 0), 'invalid gap time')
    return slow, elapsed, b['offered'] - a['offered'] in (1858 * frames, 1860 * frames)


def sample(path):
    tag = path.stem
    mode, variant = tag[-2:]
    env = path.with_suffix('.check').read_text()
    require('BOX64_DYNACACHE=' + mode in env.splitlines() and 'PERFMAP' not in env, 'environment')
    trigger = int(path.with_suffix('.trigger').read_text())
    lines = path.read_text().splitlines()
    require(len(lines) % 5 == 0, 'incomplete sample')
    records = []
    for i in range(0, len(lines), 5):
        main, gl, stat, ring, log = lines[i:i+5]
        t = int(log.split()[0])
        if t < trigger:
            continue
        require(ring.startswith('S,') and ring.endswith(',1'), 'ring mode')
        r = {k: int(v) for k, v in re.findall(r'(\w+)=(\d+)', log)}
        require((r['code'], r['edge'], r['path'], r['batch']) ==
                (ord(variant), 'YJK'.index(variant), 2, 2), 'trial mode')
        require(not any(r[k] for k in ('mismatch', 'foreign', 'errors', 'fail', 'off',
                                       'diff', 'mapfail', 'reservefail')), 'validation error')
        cpu, queue, _ = map(int, main.split())
        records.append(dict(r, t=t, hist=log.split(' gap=')[1], cpu=cpu, queue=queue,
                            gl=int(gl.split()[0]), nice=int(stat.split()[2])))
    require(records and records[0]['t'] == trigger, 'missing trigger')
    windows = [intervals(a, b) for a, b in zip(records, records[1:])]
    grid = [w[2] for w in windows]
    start = next((i for i in range(len(grid)-2) if all(grid[i:i+3])), None)
    require(start is not None and all(grid[start:]), 'unstable card grid')
    first, ready, last = records[0], records[start], records[-1]
    end = next((r for r in records[start:] if r['t'] - ready['t'] >= 10000), None)
    require(end is not None, 'short grid sample')
    out = dict(run=tag, cache=int(mode), edge=variant, load_ms=ready['t']-trigger,
               long_count=sum(w[0] for w in windows[:start]),
               long_ms=sum(w[1] for w in windows[:start]),
               grid_ms=end['t']-ready['t'], full_ms=last['t']-ready['t'],
               full_frames=last['frames']-ready['frames'],
               nonzero_nice_samples=sum(r['nice'] != 0 for r in records))
    for k in 'images pixels applied'.split():
        out[k] = last[k] - first[k]
    require((variant == 'Y') == (out['images'] == 0) and
            out['applied'] == (out['images'] if variant == 'K' else 0), 'edge coverage')
    for k in ('frames cpu queue gl draw offered accepted atlas batches pagechg rawchg '
              'layout statebr surfbr devbr rejectbr dim copies').split():
        out[k] = end[k] - ready[k]
        require(out[k] >= 0, 'counter reset: ' + k)
    require(out['draw'] == out['offered'] - out['accepted'] + out['batches'], 'draw accounting')
    evidence = path.with_suffix('.evidence')
    out.update(loads='', exe_blocks='', ddraw_blocks='', wined3d_blocks='')
    if evidence.exists():
        log = evidence.read_text()
        require('BOX64_DYNACACHE=' + mode in log, 'unexpected cache mode')
        hits = re.findall(r'Loaded DynaCache for .*/([^/,\n]+), with (\d+) blocks?', log)
        if hits:
            out['loads'] = len(hits)
            for col, name in zip(('exe', 'ddraw', 'wined3d'),
                                 ('plantsvszombies.exe', 'ddraw.dll', 'wined3d.dll')):
                out[col+'_blocks'] = sum(int(n) for f, n in hits if f.lower() == name)
    return out


def show(rows):
    print('run load_ms long_ms first10/s full/s main_ms queue_ms gl_ms draws pages raw')
    for r in rows:
        n = int(r['frames'])
        values = [1000*n/int(r['grid_ms']), 1000*int(r['full_frames'])/int(r['full_ms'])]
        values += [int(r[k])/n/1e6 for k in ('cpu', 'queue', 'gl')]
        values += [int(r[k])/n for k in ('draw', 'pagechg', 'rawchg')]
        print(r['run'], r['load_ms'], r['long_ms'], *(f'{v:.2f}' for v in values))


if __name__ == '__main__':
    source = Path(sys.argv[1])
    if source.is_dir():
        trials = []
        for path in sorted(source.glob('*.measure')):
            try:
                trials.append(sample(path))
            except (ValueError, KeyError, IndexError) as e:
                raise ValueError(f'{path.name}: {e}') from e
        require(trials, 'no captures')
        writer = csv.DictWriter(sys.stdout, trials[0].keys(), lineterminator='\n')
        writer.writeheader()
        writer.writerows(trials)
    else:
        with source.open(encoding='utf-8-sig', newline='') as f:
            show(csv.DictReader(f))
