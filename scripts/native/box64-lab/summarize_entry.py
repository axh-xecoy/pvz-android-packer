"""Recompute first-entry pauses and RSS deltas. No device or game data needed."""
import csv
from summarize_dispatch import ROOT


def report(path):
    data = {}
    with path.open(newline='', encoding='ascii') as stream:
        for record in csv.DictReader(stream):
            name = record.pop('trial')
            sample = {k: int(v) if v else None for k,v in record.items()}
            rows = data.setdefault(name, [])
            detailed = name in ('restart', 'reenter', 'profile')
            for key, value in sample.items():
                optional = key in ('elapsed_ns', 'minor', 'major', 'rss_pages', 'rchar', 'read_bytes', 'read_calls')
                if ((value is None) != (optional and not detailed)
                        or (key != 'rss_pages' and value is not None and value < 0)):
                    raise ValueError('Inconsistent counters')
            frames, interval, peak = (sample[k] for k in ('frames', 'present_ns', 'longest_gap_ns'))
            slow = sample['slow_frames']
            if (len(rows) != sample['sample'] or not peak <= interval <= frames*peak
                    or bool(frames) != bool(peak) or slow > frames or bool(slow) != (peak > 41_000_000)
                    or (detailed and not sample['elapsed_ns'])):
                raise ValueError('Invalid presentation window')
            rows.append(sample)
    if set(data) != {'cold', 'warm', 'restart', 'reenter', 'profile'}:
        raise ValueError('Missing or unexpected trial')
    for name, rows in data.items():
        if sum(r['present_ns'] for r in rows) < 15_000_000_000:
            raise ValueError('Truncated trial')
        yield name, rows


def memory(path):
    rows = {}
    with path.open(newline='', encoding='ascii') as stream:
        for row in csv.DictReader(stream):
            name = row.pop('class')
            resident = [int(row[phase+'_rss_kib']) for phase in ('pre','post','exit')]
            reserved = [int(row[phase+'_virtual_kib']) for phase in ('pre','post','exit')]
            if name in rows or any(not 0 <= r <= v for r,v in zip(resident,reserved)):
                raise ValueError('Invalid mapping totals')
            rows[name] = resident
    if not {'low_anon_x_p','high_anon_x_p'} <= rows.keys():
        raise ValueError('Missing executable memory classes')
    return rows


if __name__ == '__main__':
    print('trial max_gap_ms over_41ms present_intervals')
    for name, rows in report(ROOT/'any-an00-entry.csv'):
        print(name, round(max(r['longest_gap_ns'] for r in rows)/1e6, 2),
              sum(r['slow_frames'] for r in rows), sum(r['frames'] for r in rows))
        gaps = [r for r in rows if not r['frames'] and r['elapsed_ns']]
        if gaps:
            print('  no new presents in full polling intervals:')
            for key in ('elapsed_ns', 'cpu_ns', 'queued_ns', 'minor', 'major', 'read_bytes', 'rss_pages'):
                value = sum(r[key] for r in gaps)
                print(' ', key, value, 'RSS MiB %.2f' % (value/256) if key == 'rss_pages' else '')
    usage = memory(ROOT/'any-an00-entry-memory.csv')
    print('RSS MiB pre post exit')
    print('total', *(round(sum(v)/1024, 2) for v in zip(*usage.values())))
    for name, values in usage.items():
        print(name, *(round(v/1024, 2) for v in values))
