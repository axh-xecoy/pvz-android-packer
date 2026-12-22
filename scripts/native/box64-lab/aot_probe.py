"""Offline x86 -> AArch64 branch probe. No EXE launch, APK changes or code export.

Read local Box64 instruction maps from distinct runs. Their offsets are hints,
not proof that those runs had identical code. Decode only the supplied PE.
The emulator sees one isolated comparison and branch at a time. No guest DLL,
stack, memory operands or unrelated game instructions are needed.
"""
import argparse
import hashlib
import json
import re
import struct
from dataclasses import dataclass
from pathlib import Path

import pefile
from iced_x86 import ConditionCode as CC, Decoder, Mnemonic, OpKind, Register


MASK = 0xffffffff
# x86 unsigned less is borrow, while A64 subtraction sets C for no borrow.
CONDITIONS = {CC.E: 0, CC.NE: 1, CC.AE: 2, CC.B: 3, CC.S: 4, CC.NS: 5,
              CC.O: 6, CC.NO: 7, CC.A: 8, CC.BE: 9, CC.GE: 10, CC.L: 11,
              CC.G: 12, CC.LE: 13}


def offsets(path, module):
    pattern = re.compile(rb'(?:/|\\\\)' + re.escape(module.encode()) +
                         rb'\s*\+\s*0x([0-9a-f]{1,8}):', re.I)
    found = {int(m[1], 16) for m in pattern.finditer(path.read_bytes())}
    if not found:
        raise ValueError(f'No module offsets in {path.name}')
    return found


@dataclass(frozen=True)
class Pair:
    rva: int
    branch: int
    fallthrough: int
    target: int
    lhs: int
    rhs: int
    immediate: bool
    test: bool
    cond: int
    source: bytes

    def arm64(self):
        # W0..7 model the x86 register file, W8 is scratch, W9 selects an
        # exit (1 = target, 0 = fallthrough). The exits are kept as guest RVAs.
        words = []
        right = self.rhs
        if self.immediate:
            words.append(0x52800008 | (right & 0xffff) << 5)  # MOVZ W8
            if right >> 16:
                words.append(0x72a00008 | (right >> 16) << 5)  # MOVK W8, LSL 16
            right = 8
        words.append((0x6a00001f if self.test else 0x6b00001f)
                     | self.lhs << 5 | right << 16)  # TST or CMP
        words.append(0x1a9f07e9 | (self.cond ^ 1) << 12)  # CSET W9, cond
        return struct.pack('<' + 'I' * len(words), *words)


def decode(data, start, end, common):
    for rva in sorted(common):
        if not start <= rva < end:
            continue
        pos = rva - start
        d = Decoder(32, data[pos:pos+16], ip=rva)
        op = d.decode()
        if op.mnemonic not in (Mnemonic.CMP, Mnemonic.TEST):
            continue
        if op.op0_kind != OpKind.REGISTER or not Register.EAX <= op.op0_register <= Register.EDI:
            continue
        if op.op1_kind == OpKind.REGISTER and Register.EAX <= op.op1_register <= Register.EDI:
            imm, rhs = False, op.op1_register - Register.EAX
        elif op.op1_kind in (OpKind.IMMEDIATE32, OpKind.IMMEDIATE8TO32):
            imm, rhs = True, op.immediate(1) & MASK
        else:
            continue
        j = d.decode()
        if not j.is_jcc_short_or_near or j.ip not in common or j.condition_code not in CONDITIONS:
            continue
        if not (start <= j.near_branch_target < end and j.next_ip < end):
            continue
        if j.next_ip == j.near_branch_target:
            continue
        test = op.mnemonic == Mnemonic.TEST
        if test and j.condition_code in (CC.A, CC.AE, CC.B, CC.BE):
            continue  # TST clears C, so the inverted borrow convention doesn't apply.
        yield Pair(rva, j.ip, j.next_ip, j.near_branch_target, op.op0_register - Register.EAX,
                   rhs, imm, test, CONDITIONS[j.condition_code], data[pos:pos+d.position])


def candidates(exe, maps):
    raw = exe.read_bytes()
    pe = pefile.PE(data=raw, fast_load=True)
    if pe.FILE_HEADER.Machine != 0x14c or pe.OPTIONAL_HEADER.Magic != 0x10b:
        raise ValueError('Expected PE32 i386')
    sets = [offsets(path, exe.name) for path in maps]
    common = set.intersection(*sets)
    union = set.union(*sets)
    counts, pairs = [], []
    for section in pe.sections:
        if not section.Characteristics & 0x20000000:
            continue
        start = section.VirtualAddress
        data = section.get_data()
        end = start + min(section.Misc_VirtualSize, len(data))
        writable = bool(section.Characteristics & 0x80000000)
        counts.append(dict(section=section.Name.rstrip(b'\0').decode('ascii', 'replace'),
                           writable=writable, common=sum(start <= i < end for i in common),
                           union=sum(start <= i < end for i in union)))
        if not writable:
            pairs.extend(decode(data[:end-start], start, end, common))
    if not pairs:
        raise ValueError('No supported compare/branch pairs')
    info = dict(exe_sha256=hashlib.sha256(raw).hexdigest(),
                distinct_per_run=list(map(len, sets)), common=len(common), union=len(union),
                sections=counts, pairs=len(pairs), source_bytes=sum(len(p.source) for p in pairs),
                arm_bytes=sum(len(p.arm64()) for p in pairs))
    return pairs, info


def verify(pairs):
    """Differential test with emulated CPUs. Never run generated bytes on the host."""
    from unicorn import Uc, UC_ARCH_X86, UC_ARCH_ARM64, UC_MODE_32, UC_MODE_ARM
    from unicorn import x86_const as x, arm64_const as a
    from random import Random

    x86 = Uc(UC_ARCH_X86, UC_MODE_32)
    arm = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    regs = [x.UC_X86_REG_EAX, x.UC_X86_REG_ECX, x.UC_X86_REG_EDX, x.UC_X86_REG_EBX,
            x.UC_X86_REG_ESP, x.UC_X86_REG_EBP, x.UC_X86_REG_ESI, x.UC_X86_REG_EDI]
    # Separate addresses avoid stale translations in the reference emulator.
    # Map padding for the x86 destination fetch, but stop after the Jcc.
    size = (len(pairs)*32 + 4095) & ~4095
    margin = (max(abs(p.target-p.rva) for p in pairs) + 8191) & ~4095
    if size + 2*margin >= 0x10000000:
        raise ValueError('Probe image too large')
    base = 0x10000000
    x86.mem_map(base-margin, size+2*margin)
    arm.mem_map(base, size)
    # A branch may cause the emulator to cache a translation at a later
    # pair's address before that pair runs. Populate both images up front.
    x86.mem_write(base, b''.join(p.source.ljust(32, b'\xcc') for p in pairs))
    arm.mem_write(base, b''.join(p.arm64().ljust(32, b'\0') for p in pairs))
    rng = Random(6040021)
    total = taken = 0
    for i, pair in enumerate(pairs):
        entry = base + i*32
        block = pair.arm64()
        for left, right in [(0, 0), (1, 0), (0, 1), (MASK, 1), (MASK, MASK),
                            (0x80000000, 1), (0x7fffffff, MASK), (0x80000000, 0x7fffffff),
                            (pair.rhs if pair.immediate else 42, 42),
                            (rng.getrandbits(32), rng.getrandbits(32))]:
            if pair.immediate:
                right = pair.rhs
            elif pair.lhs == pair.rhs:
                right = left
            else:
                x86.reg_write(regs[pair.rhs], right)
                arm.reg_write(a.UC_ARM64_REG_W0 + pair.rhs, right)
            x86.reg_write(regs[pair.lhs], left)
            arm.reg_write(a.UC_ARM64_REG_W0 + pair.lhs, left)
            x86.emu_start(entry, entry + len(pair.source), count=2)
            arm.emu_start(entry, entry + len(block), count=len(block)//4)
            expected = pair.rva + x86.reg_read(x.UC_X86_REG_EIP) - entry
            decision = arm.reg_read(a.UC_ARM64_REG_W9)
            result = pair.target if decision else pair.fallthrough
            # Validate NZCV. PF and AF aren't inputs to these branches. A future
            # runtime must preserve the operands for deferred x86 flag calculation.
            flags = x86.reg_read(x.UC_X86_REG_EFLAGS)
            n, z, c, v = (flags >> 7 & 1, flags >> 6 & 1,
                          0 if pair.test else 1 ^ (flags & 1), flags >> 11 & 1)
            nzcv = (n << 3) | (z << 2) | (c << 1) | v
            if (decision not in (0, 1) or result != expected
                    or arm.reg_read(a.UC_ARM64_REG_NZCV) >> 28 != nzcv):
                raise ValueError(f'Diverged at RVA {pair.rva:#x} with {left:#x}, {right:#x}')
            taken += decision
            total += 1
    return dict(cases=total, taken=taken, fallthrough=total-taken)


def sample_coverage(folder, exe, pairs):
    """Match only the CPU samples and map from the same profiling process."""
    import sys
    from collections import Counter
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'ddraw-lab'))
    import profile_box64 as prof

    pid = int((folder / 'pid').read_text())
    counts = Counter()
    for dump in sorted(folder.glob('*.dump')):
        counts.update(prof.main_samples(dump.read_text(), pid))
    if not counts:
        raise ValueError('No main-thread samples')
    labels = prof.index_jit((folder / 'game.map').read_bytes(), counts)
    samples = Counter()
    for pc, count in counts.items():
        label = labels.get(pc)
        match = label and prof.REGION.search(label)
        if match and match[1].lower() == exe.name.encode().lower():
            samples[int(match[2], 16)] += count
    selected = {rva for pair in pairs for rva in (pair.rva, pair.branch)}
    return dict(total=counts.total(), exe=sum(samples.values()),
                in_pairs=sum(samples[i] for i in selected),
                pairs_sampled=sum(bool(samples[p.rva] or samples[p.branch]) for p in pairs))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('exe', type=Path)
    parser.add_argument('maps', type=Path, nargs='+')
    parser.add_argument('--verify', action='store_true')
    parser.add_argument('--samples', type=Path, help='Profiler folder containing pid, *.dump, game.map')
    args = parser.parse_args()
    pairs, info = candidates(args.exe, args.maps)
    if args.verify:
        info.update(verify(pairs))
    if args.samples:
        info['main_thread_samples'] = sample_coverage(args.samples, args.exe, pairs)
    print(json.dumps(info, indent=2))
