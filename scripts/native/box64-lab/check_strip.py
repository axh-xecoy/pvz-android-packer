"""Boundary and operand tests for indexed zero runs. No APK or game input."""
from pathlib import Path
import argparse
import subprocess

MASK = (1 << 32) - 1


def model(start, limit, holes, data, bias, alias=False):
    """Count every nonzero in order, with an optional write to the next element."""
    data = list(data)
    i, checksum = start, 0
    while i <= limit:
        last = i + bias
        if data[i-start]:
            checksum = (checksum*33 + last) & MASK
            if alias and i < limit:
                data[i-start+1] = 1
        i += 1
        while i in holes:
            i += 1
    return i, last & MASK, checksum


def generate():
    # The last legal dword ends immediately before a 16 KiB no-access range.
    asm = ['bits 64', 'global _start', 'section .bss', 'align 16384', 'resb 32768',
           'stack:', 'resb 16384', 'guard:', 'resb 16384',
           'section .text', '_start:', 'mov eax,10', 'mov edi,guard', 'mov esi,16384',
           'xor edx,edx', 'syscall', 'test rax,rax', 'jnz fail64', 'mov esp,stack',
           'push 0x23', 'push guest', 'retfq', 'bits 32', 'guest:']
    tables = ['section .rodata', 'align 16']
    count = 0
    for case, (start, limit, holes, bias, disp, alias) in enumerate([
        (0, 83, (15, 16, 33, 34), 64, 44, False),
        (0, 71, (24, 25, 37, 36), 123, -128, False),
        (-19, 58, (11, 12, 13, 17), 42, 127, False),
        (0, 81, (16, 23, 48, 73), -5, -5, False),
        (0, 89, (9, 9, 10, 11), 512, 4, False),
        (1, 72, (18, 21, 45, 46), 39, 31, True),
        (0, 49, (3, 9, 14, 49), 61, 12, False),
        (0, 63, (17, 26, 40), 73, 55, False),
    ]):
        length = limit-start+1
        rows = []
        for index in range(length+3):
            values = [int(i == index or index == length+1 or
                          (index == length+2 and (i+start) in holes)) for i in range(length)]
            end, last, digest = model(start, limit, holes, values, bias, alias)
            rows += [f'dd {end},{last},{digest}', 'dd '+','.join(map(str, values))]
            count += 1
        tables += [f'data{case}:', *rows]
        asm += [f'mov esi,data{case}', f'case{case}:', 'push esi', 'add esi,12',
                f'mov edi,guard-{4*length}', f'mov ecx,{length}', 'cld', 'rep movsd',
                'pop esi', f'mov eax,guard-{4*(limit+1+bias)+disp}', f'mov ebp,{bias}',
                'xor ebx,ebx', f'mov ecx,{start}', f'top{case}:', 'lea edx,[ecx+ebp]',
                f'cmp dword [eax+edx*4+{disp}],0', f'je near advance{case}',
                'imul ebx,ebx,33', 'add ebx,edx']
        if alias:
            asm += [f'cmp ecx,{limit}', f'je advance{case}', f'mov dword [eax+edx*4+{disp+4}],1']
        asm += [f'advance{case}:', 'add ecx,1']
        for h in holes:
            asm += [f'cmp ecx,strict dword {h}', f'je short advance{case}']
        asm += [f'cmp ecx,strict dword {limit}', f'jle short top{case}', 'cmp ecx,[esi]',
                'jne fail', 'cmp edx,[esi+4]', 'jne fail', 'cmp ebx,[esi+8]', 'jne fail',
                f'add esi,{(3+length)*4}', f'cmp esi,end{case}', f'jne case{case}']
        tables += [f'end{case}:']
    asm += ['xor edi,edi', 'jmp finish', 'fail: mov edi,1', 'finish: push 0x33',
            'push back', 'retf', 'bits 64', 'fail64: mov edi,2', 'back: mov eax,60',
            'syscall', 'ud2']
    return '\n'.join(asm+tables)+'\n', count


def build(tools, out):
    src, count = generate()
    out.mkdir(exist_ok=True, parents=True)
    path = out/'bounds.asm'
    path.write_text(src, encoding='ascii')
    subprocess.run(['nasm','-felf64',path,'-o',out/'bounds.o'], check=True)
    subprocess.run([tools/'ld.lld','-static','-z','noexecstack','-z','max-page-size=16384',
                    out/'bounds.o','-o',out/'bounds'], check=True)
    print(count, 'guard page and indexed tests')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('tools', type=Path)
    parser.add_argument('out', type=Path)
    args = parser.parse_args()
    build(args.tools, args.out)
