"""Check the actual ARM64 CMP emitted for guest.asm from a Box64 DYNAREC_DUMP."""
from pathlib import Path
import re
import sys

from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_MEM_READ
from unicorn.arm64_const import (UC_ARM64_REG_X10, UC_ARM64_REG_X11, UC_ARM64_REG_X12,
                                 UC_ARM64_REG_NZCV, UC_ARM64_REG_PC)


def extract(dump):
    for block in dump.split('New Instruction x86:'):
        if '83 7C 90 2C 00  CMP' in block:
            words = re.findall(r'^\s*([0-9a-fA-F]{8})\s', block, re.M)
            if len(words) == 66 and block.count('CBNZ') == 9:
                return b''.join(int(w, 16).to_bytes(4, 'little') for w in words)
    raise ValueError('No split8 CMP in dump, check the selected range and JIT settings')


def check(code):
    start, buf = 0x10000, 0x20000
    u = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    u.mem_map(start, 4096)
    u.mem_write(start, code)
    u.mem_map(buf, 8192)
    reads = []
    u.hook_add(UC_HOOK_MEM_READ, lambda uc, typ, addr, size, value, data: reads.append((addr, size)))

    def run(index, offset, hit):
        addr = buf + offset
        needle = addr + 4*hit
        u.mem_write(needle, b'\xff'*4)
        reads.clear()
        # x86 eax + edx*4 + 44. Keep the same effective address for all starting indices.
        temp = (index + 123) & 0xffffffff
        base = (addr - 4*temp - 44) & 0xffffffff
        u.reg_write(UC_ARM64_REG_X10, base)
        u.reg_write(UC_ARM64_REG_X11, index)
        u.reg_write(UC_ARM64_REG_X12, temp)
        u.emu_start(start, start+len(code), count=2000)
        u.mem_write(needle, bytes(4))
        # Last legal data index before the next excluded index, or the tail.
        end = 264 if index < 265 else 562 if 295 <= index <= 562 else index
        available = min(end-index, max(0, (4092-offset)//4))
        taken = min(hit, available//8*8)
        expected = [(addr+4*k, 4) for k in range(taken+1)]
        # CMP 0,0 sets Z,C. CMP 0xffffffff,0 sets N,C.
        flags = 0xa if taken == hit else 0x6
        if (u.reg_read(UC_ARM64_REG_PC) != start+len(code) or reads != expected
                or u.reg_read(UC_ARM64_REG_X10) != base
                or u.reg_read(UC_ARM64_REG_X11) != index+taken
                or u.reg_read(UC_ARM64_REG_X12) != (temp+taken) & 0xffffffff
                or u.reg_read(UC_ARM64_REG_NZCV) >> 28 != flags):
            raise ValueError((index, offset, hit, taken, len(reads)))

    cases = [(i, 0, 300) for i in (*range(564), 0x80000000, 0xffffffff)]
    cases.extend((0, 0, i) for i in range(265))
    cases.extend((296, offset, k) for offset in range(4024, 4096) for k in range(18))
    for case in cases:
        run(*case)
    return len(cases)


if __name__ == '__main__':
    print(check(extract(Path(sys.argv[1]).read_text(encoding='utf8', errors='replace'))), 'cases passed')
