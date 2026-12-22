"""Exercise signed loop backedges with equality guards under 32-bit Box64."""
import argparse
from pathlib import Path
import subprocess
from check_guest import flags, MASK, SIGN


def generate():
    code = ['bits 64', 'global _start', 'section .bss', 'align 16', 'resb 32768',
            'top:', 'section .text', '_start:', 'mov esp,top', 'push 0x23', 'push guest',
            'retfq', 'bits 32', 'guest:', 'mov edi,1']
    data = ['section .rodata', 'align 16']
    count = 0
    cases = [((132, 210, 200, 244), 450), ((4, 3, 2, 1), 5),
             ((198, 198, 198, 198), 400), ((138, 150, 171, 191, 233), 300),
             ((4094, 4091, 4089, 4001), 4095), ((345, 367, 389, 450), 449),
             ((125, 131, 145, 147), 4096), ((312, 344, 346), 420)]
    for i, (keys, limit) in enumerate(cases * 2):
        live = i >= len(cases)
        values = sorted(set(range(-5, 514)) | {SIGN-1, SIGN, MASK-1, MASK} |
                        {v + d for v in (*keys, limit) for d in range(-2, 3)})
        data.append(f'data{i}:')
        for v in values:
            v &= MASK
            signed = v - (1 << 32) if v & SIGN else v
            result = keys.index(v) + 2 if v in keys else int(signed <= limit)
            data.append(f'dd {v},{result},{flags(v, v if v in keys else limit)}')
        count += len(values)
        code += [f'mov esi,data{i}', f'mov ebp,{len(values)}', f'loop{i}:',
                 'mov ecx,[esi]', f'jmp short start{i}', f'below{i}:']
        if live:
            code += ['pushfd', 'pop eax']
        code += ['xor ebx,ebx', 'inc ebx', f'jmp short check{i}', f'start{i}:']
        for k, x in enumerate(keys):
            code += [f'cmp ecx,strict dword {x}', f'je short hit{i}_{k}']
        code += [f'cmp ecx,strict dword {limit}', f'jle short below{i}',
                 'mov ebx,0', f'jmp short collect{i}']
        for k in range(len(keys)):
            code += [f'hit{i}_{k}:', f'mov ebx,{k+2}', f'jmp short collect{i}']
        code.append(f'collect{i}:')
        if live:
            code += ['pushfd', 'pop eax']
        code.append(f'check{i}:')
        if live:
            code += ['and eax,0x8d5', 'cmp eax,[esi+8]', 'jne finish']
        code += ['cmp ebx,[esi+4]', 'jne finish', 'add esi,12', 'dec ebp', f'jnz loop{i}']
    code += ['xor edi,edi', 'finish:', 'push 0x33', 'push back', 'retf',
             'bits 64', 'back:', 'mov eax,60', 'syscall', 'ud2']
    return '\n'.join(code + data) + '\n', count


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('tools', type=Path)
    parser.add_argument('out', type=Path)
    args = parser.parse_args()
    source, n = generate()
    args.out.mkdir(exist_ok=True, parents=True)
    asm = args.out / 'edges.asm'
    obj = args.out / 'edges.o'
    asm.write_text(source, encoding='ascii')
    subprocess.run(['nasm', '-felf64', asm, '-o', obj], check=True)
    subprocess.run([args.tools / 'ld.lld', '-static', '-z', 'noexecstack', '-z',
                    'max-page-size=16384', obj, '-o', args.out / 'edges'], check=True)
    print(n, 'backedge and flag cases')
