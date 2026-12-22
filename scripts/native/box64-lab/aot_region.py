"""Offline experiment: lower a bounded i386 scan region to AArch64.

Only builds the synthetic guest.asm fixture. No game is needed to build or run
the benchmarks. An optional local profile checks the shape against a PE.
"""
import argparse
from collections import Counter
from dataclasses import dataclass
import hashlib
import lzma
from pathlib import Path
import struct
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from pack_runtime import SCAN_ARCHIVE, SCAN_ELF


@dataclass(frozen=True)
class Scan:
    disp: int
    counter: int
    holes: tuple
    limit: int
    size: int

    def spans(self):
        begin = 0
        for stop in (*self.holes, self.limit + 1):
            if begin < stop:
                yield begin, stop
            begin = stop + 1


def recognize(data):
    """Exact encoding grammar. Entry requires ECX=0. Check every branch edge."""
    if (len(data) < 32 or data[:6] != bytes.fromhex('8d1429837c90')
            or data[7:16] != bytes.fromhex('000f84070000008380')
            or data[20:24] != bytes.fromhex('0183c101')):
        return None
    # lea edx,[ecx+ebp]; cmp [eax+edx*4+disp8],0; je advance;
    # add dword [eax+disp32],1; advance: add ecx,1
    holes = []
    for pos in range(24, min(96, len(data)-7), 8):
        if data[pos:pos+2] != b'\x81\xf9':
            break
        n, jump, delta = struct.unpack_from('<IBb', data, pos+2)
        if not 1 <= n < 4095 or (holes and n <= holes[-1]):
            break
        target = pos + 8 + delta
        if jump == 0x74 and target == 21:
            holes.append(n)
        elif jump == 0x7e and target == 0:
            return Scan(struct.unpack_from('b', data, 6)[0], struct.unpack_from('<i', data, 16)[0],
                        tuple(holes), n, pos+8)
        else:
            break
    return None


def environment_profile(exe, folder, pid, fixture):
    """Count samples only for matching continuous regions in one process."""
    import pefile
    sys.path.insert(0, str(HERE.parent / 'ddraw-lab'))
    import profile_box64 as prof
    pe = pefile.PE(str(exe), fast_load=True)
    if pe.FILE_HEADER.Machine != 0x14c or pe.OPTIONAL_HEADER.Magic != 0x10b:
        raise ValueError('Expected PE32 i386')
    runs = {f.stem: prof.main_samples(f.read_text(), pid) for f in sorted(folder.glob('*.dump'))}
    if not runs:
        raise ValueError('Missing profile')
    labels = prof.index_jit((folder/'game.map').read_bytes(), set().union(*runs.values()))
    hits = Counter()
    for pc, label in labels.items():
        match = label and prof.REGION.search(label)
        if match and match[1].lower() == exe.name.encode().lower():
            hits[int(match[2], 16)] += sum(row[pc] for row in runs.values())
    total = sum(row.total() for row in runs.values())
    candidates = []
    for section in pe.sections:
        if not section.Characteristics & 0x20000000:
            continue
        data = section.get_data()
        start = section.VirtualAddress
        for rva in sorted(i for i in hits if start <= i < start+len(data)):
            shape = recognize(data[rva-start:rva-start+96])
            if shape:
                weight = sum(hits[k] for k in range(rva, rva+shape.size))
                candidates.append((weight, rva, bool(section.Characteristics & 0x80000000), shape))
    if not candidates:
        raise ValueError('No compatible region')
    weight, rva, writable, shape = max(candidates)
    print(f'profile: {len(candidates)} candidates, top {weight}/{total} at RVA {rva:#x}, writable={writable}')
    if fixture != shape:
        raise ValueError('Top region differs from the synthetic benchmark')


def emit(shape, split, lanes=16):
    """X0=input, X1=counter, W2=bias. Return W3=index, W4=last subscript and NZCV.

    Caller guarantees a valid contiguous 32-bit address range and stable code.
    Use separate loads and increment memory on *each* hit, including aliasing.
    """
    if not 1 <= lanes <= 64:
        raise ValueError('Invalid unroll factor')
    body, cold = ['.text', '.global region', 'region:'], []
    increment = ['ldr w7,[x1]', 'add w7,w7,#1', 'str w7,[x1]']

    def lane(label, offset):
        body.append(f'ldr w6,[x5,#{offset}]')
        if split:
            body.append(f'cbnz w6,hit{label}')
            cold.extend([f'hit{label}:', *increment, f'b next{label}'])
        else:
            body.extend([f'cbz w6,next{label}', *increment])
        body.append(f'next{label}:')

    for span, (start, stop) in enumerate(shape.spans()):
        groups, tail = divmod(stop - start, lanes)
        body.extend([f'mov w5,#{4*start}', 'add x5,x0,x5'])
        if groups:
            body.extend([f'mov w8,#{groups}', f'loop{span}:'])
            for i in range(lanes):
                lane(f'{span}_{i}', i*4)
            body.extend([f'add x5,x5,#{4*lanes}', 'subs w8,w8,#1', f'b.ne loop{span}'])
        for i in range(tail):
            lane(f't{span}_{i}', i*4)
    body.extend([f'mov w3,#{shape.limit+1}', f'add w4,w2,#{shape.limit}',
                 f'cmp w3,#{shape.limit}', 'ret'])
    return '\n'.join(body+cold)+'\n'


def wrapper(shape, rotating):
    # Match guest.asm's base pointer and bias. No call to a C counting function.
    delta = 2048*4 + shape.disp - shape.counter
    if not 0 <= delta <= 4095:
        raise ValueError('Unsupported fixture layout')
    advance = """cbz w10,finish
    add x0,x0,#4096
    add x1,x1,#4096
    tst w10,#31
    b.ne repeat
    sub x0,x0,#32,lsl #12
    sub x1,x1,#32,lsl #12
    b repeat
finish:""" if rotating else 'b.ne repeat'
    return f"""
.global _start, bench
_start:
    bl run
    brk #0
bench:
    mov x12,x30
    mov w10,w1
    mov w11,wzr
    sub x1,x0,#{delta}
    mov w2,#2048
repeat:
    str wzr,[x1]
    bl region
    ldr w9,[x1]
    add w11,w11,w9
    subs w10,w10,#1
    {advance}
    mov w0,w11
    ret x12
"""


def build(tools, out, profile=None, rotating=False):
    out.mkdir(parents=True, exist_ok=True)
    def run(*args):
        subprocess.run(args, check=True)

    static = ('-static', '-z', 'noexecstack', '-z', 'max-page-size=16384')
    extra = ['-DROTATING_SCAN=1'] if rotating else []
    run('nasm', '-felf64', '-DINDEXED_SCAN=1', '-DLEAF_STRIDE=16', *extra,
        HERE/'guest.asm', '-o', out/'guest.o')
    flags = ('-ffreestanding', '-fno-pic', '-O2', '-DINDEXED_SCAN', '-DSPARSE_BENCH')
    for arch in ('x86_64', 'aarch64'):
        run(tools/'clang.exe', '--target='+arch+'-linux-gnu', *flags, *extra, '-c',
            HERE/'harness.c', '-o', out/(arch+'.o'))
    run(tools/'ld.lld.exe', *static, out/'guest.o', out/'x86_64.o', '-o', out/'sparse')
    run(tools/'llvm-objcopy.exe', '-O', 'binary', '--only-section=.text', out/'guest.o', out/'guest.bin')
    raw = (out/'guest.bin').read_bytes()
    # Mode 0 has exclusions. The same assembly also has a plain scan (mode 2).
    found = [(i, s) for i in range(len(raw)) if (s := recognize(raw[i:i+96])) and s.holes]
    if len(found) != 1:
        raise ValueError('Expected one synthetic scan with exclusions')
    i, shape = found[0]
    print(shape)
    if profile:
        environment_profile(*profile, shape)
    guest = raw[i:i+shape.size]
    for split, name in [(False, 'inline'), (True, 'split')]:
        (out/(name+'.s')).write_text(emit(shape, split), encoding='ascii')
        run(tools/'clang.exe', '--target=aarch64-linux-gnu', '-c', out/(name+'.s'), '-o', out/(name+'.o'))
        run(tools/'llvm-objcopy.exe', '-O', 'binary', '--only-section=.text', out/(name+'.o'), out/(name+'.bin'))
        (out/'wrapper.s').write_text(wrapper(shape, rotating), encoding='ascii')
        run(tools/'clang.exe', '--target=aarch64-linux-gnu', '-c', out/'wrapper.s', '-o', out/'wrapper.o')
        run(tools/'ld.lld.exe', *static, out/'wrapper.o', out/(name+'.o'), out/'aarch64.o', '-o', out/name)
        native = (out/(name+'.bin')).read_bytes()
        print(name, len(native), verify(shape, guest, native))
    archive = (HERE/'prebuilt/box64-scan.xz').read_bytes()
    if hashlib.sha256(archive).hexdigest() != SCAN_ARCHIVE:
        raise ValueError('Unrecognized scan runtime archive')
    runtime = lzma.decompress(archive)
    if hashlib.sha256(runtime).hexdigest() != SCAN_ELF:
        raise ValueError('Unrecognized scan runtime')
    (out/'scan').write_bytes(runtime)


def verify(shape, guest, native):
    """Compare guest and native memory events, loop exits and condition flags."""
    import unicorn as u
    from unicorn import arm64_const as a, x86_const as x
    code, base = 0x100000, 0x200000
    src = u.Uc(u.UC_ARCH_X86, u.UC_MODE_32)
    dst = u.Uc(u.UC_ARCH_ARM64, u.UC_MODE_ARM)
    logs = ([], [])
    for cpu, image, log in zip((src, dst), (guest, native), logs):
        cpu.mem_map(code, 0x10000)
        cpu.mem_write(code, image)
        cpu.mem_map(base, 0x4000)
        cpu.hook_add(u.UC_HOOK_MEM_READ | u.UC_HOOK_MEM_WRITE,
                     lambda _, kind, address, size, value, out:
                         out.append((kind, address, size, value if kind == u.UC_MEM_WRITE else 0)),
                     user_data=log)
    n = shape.limit + 1
    cases = 0
    # Every single nonzero position, then empty, full and interleaved.
    # The last cases place the counter inside the array and immediately before a guard page.
    for case in range(n+6):
        bias = 2048
        if case == n+4:
            bias = (shape.counter-shape.disp)//4 - 37
        if case == n+5:
            bias = (0x4000 - shape.disp)//4 - n
        data = base + shape.disp + 4*bias
        count = base + shape.counter
        words = [0xffffffff if k == case or case == n+1 or
                 (case > n+1 and k % 3 == 0) else 0 for k in range(n)]
        buf = struct.pack('<'+'I'*n, *words)
        for cpu, log in zip((src, dst), logs):
            log.clear()
            cpu.mem_write(data, buf)
            cpu.mem_write(count, struct.pack('<I', 0xffffffff if case == n+3 else 0))
        src.reg_write(x.UC_X86_REG_EAX, base)
        src.reg_write(x.UC_X86_REG_EBP, bias)
        src.reg_write(x.UC_X86_REG_ECX, 0)
        dst.reg_write(a.UC_ARM64_REG_X0, data)
        dst.reg_write(a.UC_ARM64_REG_X1, count)
        dst.reg_write(a.UC_ARM64_REG_W2, bias)
        dst.reg_write(a.UC_ARM64_REG_LR, code+len(native))
        src.emu_start(code, code+len(guest), count=30000)
        dst.emu_start(code, code+len(native), count=30000)
        flags = src.reg_read(x.UC_X86_REG_EFLAGS)
        nzcv = ((flags >> 7 & 1) << 3 | (flags >> 6 & 1) << 2 |
                (1 ^ (flags & 1)) << 1 | (flags >> 11 & 1))
        if (logs[0] != logs[1] or src.mem_read(count, 4) != dst.mem_read(count, 4)
                or src.reg_read(x.UC_X86_REG_EIP) != code+len(guest)
                or dst.reg_read(a.UC_ARM64_REG_PC) != code+len(native)
                or src.reg_read(x.UC_X86_REG_ECX) != dst.reg_read(a.UC_ARM64_REG_W3)
                or src.reg_read(x.UC_X86_REG_EDX) != dst.reg_read(a.UC_ARM64_REG_W4)
                or nzcv != dst.reg_read(a.UC_ARM64_REG_NZCV) >> 28):
            raise ValueError(f'Region mismatch in input {case}')
        cases += 1
    return cases


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tools', type=Path, help='NDK LLVM bin directory on Windows')
    parser.add_argument('out', type=Path)
    parser.add_argument('--profile', nargs=3, metavar=('PE', 'FOLDER', 'PID'))
    parser.add_argument('--rotating', action='store_true', help='Alternate 32 arrays, same density')
    args = parser.parse_args()
    profile = None
    if args.profile:
        exe, folder, pid = args.profile
        profile = (Path(exe), Path(folder), int(pid))
    build(args.tools, args.out, profile, args.rotating)
