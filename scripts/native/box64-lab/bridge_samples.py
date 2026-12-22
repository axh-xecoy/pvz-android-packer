"""Aggregate old Box64 instruction maps. No bytes or guest addresses are exported."""
from collections import Counter
import csv
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'ddraw-lab'))
from profile_box64 import REGION, index_jit, main_samples


def summarize(folder, pid):
    windows = {k:main_samples((folder/(k+'.dump')).read_text(), pid) for k in 'ABCDEF'}
    instructions = {}
    labels = index_jit((folder/'game.map').read_bytes(), set().union(*windows.values()), instructions)
    writer = csv.writer(sys.stdout, lineterminator='\n')
    fields = 'samples wow64cpu wow64 wow64win ntdll_pe ntdll_unix call ret far_jmp exe_call_ret wined3d_call_ret ddraw_call_ret'.split()
    writer.writerow(['run', *fields])
    for run, samples in windows.items():
        stats = Counter(samples=sum(samples.values()))
        for pc, count in samples.items():
            match = REGION.search(labels.get(pc) or b'')
            if not match:
                continue
            lib = match[1].decode(errors='replace').lower()
            key = {'wow64cpu.dll':'wow64cpu', 'wow64.dll':'wow64', 'wow64win.dll':'wow64win',
                   'ntdll.dll':'ntdll_pe', 'ntdll.so':'ntdll_unix'}.get(lib)
            if key:
                stats[key] += count
            op, _, arg = instructions.get(pc) or (None,None,None)
            if op in (b'CALL', b'RET', b'RETN'):
                stats['call' if op==b'CALL' else 'ret'] += count
                for suffix, module in (('.exe','exe'),('wined3d.dll','wined3d'),('ddraw.dll','ddraw')):
                    if lib.endswith(suffix):
                        stats[module+'_call_ret'] += count
            elif op==b'JMP' and arg==b'FAR':
                stats['far_jmp'] += count
        writer.writerow([run, *(stats[key] for key in fields)])


if __name__ == '__main__':
    summarize(Path(sys.argv[1]), int(sys.argv[2]))
