"""Review 32-bit call/compare sample coverage in archived battle runs.

Needs pefile and capstone. Use game and i386 Wine binaries matching the
capture. Only aggregate counts are written, never game bytes or addresses.
"""
import argparse
import csv
import json
import struct
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path

import pefile
from capstone import CS_ARCH_X86, CS_MODE_32, Cs


def report(archive, exe, wine, out):
    images = {f.name.lower(): pefile.PE(str(f)).get_memory_mapped_image()
              for f in (exe, wine / 'kernel32.dll', wine / 'kernelbase.dll')}
    dis = Cs(CS_ARCH_X86, CS_MODE_32)

    @lru_cache(None)
    def classify(module, offset):
        if module not in images:
            return 'unclassified'
        code = images[module][offset:offset + 15]
        ins = next(dis.disasm_lite(code, offset), None)
        if not ins:
            raise ValueError('Undecodable sample. Check that the PE files match the capture.')
        _, _, op, args = ins
        if op in ('call', 'jmp') and not args.startswith('0x'):
            return 'absolute_slot' if '[0x' in args else 'other_indirect'
        if op in ('call', 'ret', 'retf'):
            return 'call_ret'
        if op in ('cmp', 'test'):
            return 'compare_mem' if '[' in args else 'compare_reg'
        if op in ('inc', 'dec', 'add', 'sub'):
            return 'arithmetic'
        if op.startswith('f'):
            return 'x87'
        return 'remaining'

    writer = csv.writer(out, lineterminator='\n')
    writer.writerow(['speed', 'phase', 'module', 'group', 'samples'])
    for speed, tag, stem in [(1, 'N', 'regular'), (2, 'P', 'base')]:
        start = json.loads((archive / f'qfight{tag}.json').read_text())['start']
        samples = json.loads((archive / f'{stem}.samples').read_text())
        data = (archive / f'{stem}.meter').read_bytes()
        scenes = [r for r in struct.iter_unpack('<25I', data)
                  if r[1] and start+1 <= r[0]/1000 < r[9]/1000 < r[11]/1000 < start+8]

        def phase(t):
            for r in scenes:
                if r[0] <= t*1000 < r[11]:
                    return 'draw' if t*1000 < r[9] else 'gap'
            return 'outside'

        counts = Counter()
        hits = Counter()
        for t, name, offset in samples:
            if start+1 <= t < start+8:
                module = name.lower()
                if module == exe.name.lower():
                    hits[offset] += 1
                counts[phase(t), module if module in images else 'other',
                       classify(module, offset)] += 1
        print(speed, 'scenes', len(scenes), 'samples', sum(counts.values()),
              'EXE sites', len(hits), 'top 10', sum(n for _, n in hits.most_common(10)),
              file=sys.stderr)
        for key, n in sorted(counts.items()):
            writer.writerow([speed, *key, n])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('archive', 'exe', 'wine'):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    report(args.archive, args.exe, args.wine, sys.stdout)
