"""Build a freestanding x86 ELF that checks 32-bit CMP results against Python."""
import argparse
from pathlib import Path
import subprocess

MASK = (1 << 32) - 1
SIGN = 1 << 31


def flags(a, b):
    a, b = a & MASK, b & MASK
    r = (a - b) & MASK
    return ((a < b) | (int((r & 255).bit_count() % 2 == 0) << 2)
            | ((a ^ b ^ r) & 16) | ((r == 0) << 6) | ((r >> 31) << 7)
            | (int(bool((a ^ b) & (a ^ r) & SIGN)) << 11))


def generate(memory=False):
    lines = [
        'bits 64', 'global _start', 'section .bss', 'align 16',
        'resb 32768', 'top:', 'section .text', '_start:',
        'mov esp, top', 'push 0x23', 'push guest', 'retfq',
        'bits 32', 'guest:', 'mov edi, 1',
    ]
    count = 0
    operand = 'dword [esp-32]' if memory else 'ecx'
    for imm in (-128, -1, 0, 1, 127, 128, 265, 562, 4095, 4096):
        for a in sorted({0, 1, SIGN-1, SIGN, MASK, *(x & MASK for x in (imm-1, imm, imm+1))}):
            f = flags(a, imm)
            z, n, v = bool(f & 64), bool(f & 128), bool(f & 2048)
            lines.append(f'mov ecx, {a}')
            if memory:
                lines.append('mov [esp-32], ecx')
            for branch, expected in [('e', z), ('l', n != v), ('le', z or n != v),
                                     ('s', n), ('o', v), ('b', bool(f & 1)), ('p', bool(f & 4))]:
                # Neither MOV nor LEA modifies the flags between CMP and Jcc.
                lines += [f'cmp {operand}, {imm}', 'lea edx, [ecx+1]',
                          f'j{branch if expected else "n"+branch} short .ok{count}',
                          'jmp finish', f'.ok{count}:']
                count += 1
            # Require all arithmetic flags after a branch join, including CF, AF and PF.
            lines += [f'cmp {operand}, {imm}', f'je short .join{count}', 'mov edx, ecx',
                      f'.join{count}:', 'pushfd', 'pop eax', 'and eax, 0x8d5',
                      f'cmp eax, {f}', 'jne finish']
            count += 1
    lines += ['xor edi, edi', 'finish:', 'push 0x33', 'push back', 'retf',
              'bits 64', 'back:', 'mov eax, 60', 'syscall', 'ud2']
    return '\n'.join(lines) + '\n', count


def build(tools, out, memory=False):
    text, count = generate(memory)
    name = 'memory-flags' if memory else 'flags'
    out.mkdir(parents=True, exist_ok=True)
    asm, obj = out / (name+'.asm'), out / (name+'.o')
    asm.write_text(text, encoding='ascii')
    subprocess.run(['nasm', '-felf64', asm, '-o', obj], check=True)
    subprocess.run([tools / 'ld.lld', '-static', '-z', 'noexecstack', '-z',
                    'max-page-size=16384', obj, '-o', out / name], check=True)
    print(f'{count} guest checks generated')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('llvm_bin', type=Path)
    parser.add_argument('out', type=Path)
    args = parser.parse_args()
    build(args.llvm_bin, args.out)
