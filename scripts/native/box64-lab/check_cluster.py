"""Independent per-input tests for forward equality dispatch, including fallbacks."""
import argparse
from pathlib import Path
import subprocess

from check_guest import MASK, SIGN, flags


def generate(memory_chain=False):
    text = ['bits 64', 'global _start', 'section .bss', 'align 16', 'resb 32768',
            'stack:', 'section .text', '_start:', 'mov esp,stack', 'push 0x23', 'push test',
            'retfq', 'bits 32', 'test:', 'mov edi,1']
    data = ['section .rodata', 'align 16']
    count = 0
    for i, keys in enumerate([
            [8, 4, 8, 3, 1, 2, 7], list(range(100, 139)), [259]*17,
            [4095, 4001, 4025, 4077, 4011, 4094], list(range(11, 16)),
            [1, 40, 120, 127, 128, 129, 4096, 401, 0, 511, 300],
            list(range(101, 125)), list(range(51, 73)), list(range(1, 35))]):
        # End with live flags, change the register, or compare memory in the middle.
        live, swap, memory = i == 6, i == 7, i == 8
        values = sorted({(k+d) & MASK for k in keys for d in range(-2, 3)}
                        | {0, 1, MASK, MASK-1, SIGN, SIGN-1, 4096, 4095, *range(512)})
        data += [f'keys{i}:']
        count += len(values)
        for v in values:
            hit = 0
            for j, key in enumerate(keys):
                x = (v+1) & MASK if swap and j == 3 else v
                if x == key:
                    hit = j+1
                    break
            data += [f'dd {v},{hit},{flags(x, key)}']
        text += [f'mov esi,keys{i}', f'mov ebp,{len(values)}', f'next{i}:',
                 'mov ecx,[esi]', 'lea edx,[ecx+1]', 'xor ebx,ebx']
        if memory_chain:
            text += ['lea eax,[esi-2040]', 'mov [esp-32],edx']
        for j, key in enumerate(keys):
            operand = 'edx' if swap and j == 3 else 'dword [esi]' if memory and j == 3 else 'ecx'
            if memory_chain:
                operand = 'dword [eax+2040]' if i % 2 else 'dword [esi]'
                if swap and j == 3:
                    operand = 'dword [esp-32]'
                elif memory and j == 3:
                    operand = 'ecx'
            distance = 'near' if j % 2 else 'short'
            text += [f'cmp {operand},{key}', f'jne {distance} miss{i}_{j}',
                     f'mov ebx,{j+1}', f'jmp check{i}', f'miss{i}_{j}:']
        text += [f'check{i}:']
        if live:
            text += ['pushfd', 'pop eax', 'and eax,0x8d5', 'cmp eax,[esi+8]', 'jne finish']
        text += ['cmp ebx,[esi+4]', 'jne finish', 'add esi,12', 'dec ebp', f'jnz next{i}']
    text += ['xor edi,edi', 'finish:', 'push 0x33', 'push back', 'retf',
             'bits 64', 'back:', 'mov eax,60', 'syscall', 'ud2']
    return '\n'.join(text + data) + '\n', count


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('tools', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--memory-chain', action='store_true')
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    source, count = generate(args.memory_chain)
    name = 'memory-dispatch' if args.memory_chain else 'dispatch'
    asm = args.out / (name+'.asm')
    obj = args.out / (name+'.o')
    asm.write_text(source, encoding='ascii')
    subprocess.run(['nasm', '-felf64', asm, '-o', obj], check=True)
    subprocess.run([args.tools / 'ld.lld', '-static', '-z', 'noexecstack', '-z',
                    'max-page-size=16384', obj, '-o', args.out / name], check=True)
    print(count, 'dispatch checks')
