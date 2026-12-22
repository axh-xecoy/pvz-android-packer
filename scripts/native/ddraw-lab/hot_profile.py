"""Attribute one process lifetime of the fog selection CPU experiment."""
import csv
import mmap
import re
import sys
from pathlib import Path
from collections import Counter

import profile_box64 as box


def group(pc, labels, maps):
    label = labels.get(pc)
    if not label:
        return box.classify(pc, labels, maps, '', 0, 1)
    match = box.REGION.search(label)
    if not match:
        return 'jit_other'
    name = match[1].decode(errors='replace').lower()
    offset = int(match[2], 16)
    if name == 'plantsvszombies.exe':
        if 0xb4d000 <= offset < 0xb4e000:
            return 'fixture'
        if 0x530000 <= offset < 0x530089:
            return 'caller'
        if 0x21cbc4 <= offset < 0x21cd1c or 0x2289c6 <= offset < 0x228a3d:
            return 'crt'
        return 'game'
    if name in ('wined3d.dll', 'ddraw.dll', 'wow64cpu.dll'):
        return name[:-4]
    if name in ('ntdll.dll', 'ntdll.so'):
        return 'ntdll'
    if name in ('opengl32.dll', 'opengl32.so', 'win32u.so', 'win32u.dll', 'winex11.so'):
        return 'wine_gl_window'
    return 'jit_other'


def interval(path):
    raw = path.read_text().splitlines()
    assert len(raw) == 6
    cpu, queue, _ = (int(y)-int(x) for x, y in zip(raw[0].split(), raw[3].split()))
    info = [dict(re.findall(r'(\w+)=(\d+)', line)) for line in raw[2::3]]
    for row in info:
        for k in ('mismatch', 'badcmp', 'foreign', 'errors', 'fail', 'off'):
            assert int(row[k]) == 0
        assert int(row['code']) == ord(path.stem[-1])
    def delta(k):
        return int(info[1][k]) - int(info[0][k])
    assert delta('offered') == 1858 * delta('frames')
    return dict(frames=delta('frames'), cpu_ns=cpu, queue_ns=queue, wall_ns=int(raw[4])-int(raw[1]))


def analyze(folder):
    pid = int((folder / 'pid').read_text())
    runs = {p.stem: box.main_samples(p.read_text(), pid) for p in sorted(folder.glob('*.dump'))}
    with (folder / 'game.map').open('rb') as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as buf:
        info = {}
        labels = box.index_jit(buf, (pc for c in runs.values() for pc in c), info)
    for tag, counts in runs.items():
        maps = box.native_ranges((folder / (tag+'.maps')).read_text())
        result = Counter()
        detail = Counter()
        for pc, n in counts.items():
            owner = group(pc, labels, maps)
            result[owner] += n
            if info.get(pc) is None:
                continue
            mnemonic, length, arg = info[pc]
            detail['mapped'] += n
            if length >= 8:
                detail['long_seq'] += n
            if mnemonic == b'CALL' and arg == b'ED':
                detail['call_ret_indirect'] += n
                if owner == 'wined3d':
                    detail['call_ret_indirect_wined3d'] += n
            if mnemonic == b'JMP' and arg == b'ED':
                detail['jump_indirect'] += n
            if mnemonic in (b'CALL', b'RET', b'RETN', b'LOCK'):
                family = 'locked' if mnemonic == b'LOCK' else 'call_ret'
                detail[family] += n
                if owner in ('ntdll', 'wined3d', 'game'):
                    detail[family+'_'+owner] += n
            # Specific to the i386 Wine binaries used in this experiment.
            label = labels[pc]
            if label.endswith((b'i386-windows/ntdll.dll + 0x208b0', b'i386-windows/ntdll.dll + 0x2a607')):
                detail['critical_pair'] += n
            if label.endswith((b'i386-windows/wined3d.dll + 0x1e8509', b'i386-windows/wined3d.dll + 0x1e0cfe')):
                detail['texture_pair'] += n
        yield dict(run=tag, samples=sum(counts.values()), **interval(folder / (tag+'.ctl')), **result, **detail)


def summarize(path):
    with path.open(encoding='utf8', newline='') as f:
        rows = list(csv.DictReader(f))
    keys = list(rows[0])
    modules = keys[keys.index('wall_ns')+1:keys.index('mapped')]
    for mode in 'YL':
        total = Counter()
        for row in rows:
            if row['run'].endswith(mode):
                total.update({k: int(v) for k, v in row.items() if k != 'run'})
        assert sum(total[k] for k in modules) == total['samples']
        assert total['texture_pair'] <= total['locked_wined3d']
        assert total['critical_pair'] <= total['locked_ntdll']
        ms = total['cpu_ns'] / total['frames'] / 1e6
        print(mode, total['samples'], total['frames'], round(ms, 3))
        for key in keys[keys.index('wall_ns')+1:]:
            frac = total[key] / total['samples']
            print(key, total[key], round(100 * frac, 2), round(ms * frac, 3))


if __name__ == '__main__':
    source = Path(sys.argv[1])
    if source.is_file():
        summarize(source)
    else:
        rows = list(analyze(source))
        keys = list(dict.fromkeys(k for r in rows for k in r))
        # Keep disjoint modules before the overlapping instruction metrics.
        split = keys.index('mapped')
        extras = [k for k in keys[split:] if k.startswith(('call_ret', 'locked'))
                  or k in ('mapped', 'long_seq', 'critical_pair', 'texture_pair', 'jump_indirect')]
        fields = [k for k in keys if k not in extras] + extras
        out = csv.DictWriter(sys.stdout, fields, restval=0, lineterminator='\n')
        out.writeheader()
        out.writerows(rows)
