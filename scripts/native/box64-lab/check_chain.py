"""Generate an independent branch oracle for 32-bit compare chains."""
import argparse
from pathlib import Path
import subprocess
from check_guest import flags, MASK


def generate():
    code = ['bits 64','global _start','section .bss','align 16','resb 32768',
            'top:','section .text','_start:','mov esp,top','push 0x23','push guest',
            'retfq','bits 32','guest:','mov edi,1']
    tables = ['section .rodata','align 16']
    total = 0
    combos = ((134,151,160,179), (288,245,284,243),
                             (4095,4092,4067,4081), (137,137,138,139),
                             (153,257,384,460), (199,200,201,202,203))
    for i,keys in enumerate(combos * 2):
        low,high = min(keys),max(keys)
        values = sorted(set(range(low-2,high+3)) |
                        {0,1,2**31-1,2**31,MASK-1,MASK,511,512,513})
        tables.append(f'data{i}:')
        for v in values:
            match = keys.index(v) + 1 if v in keys else 0
            tables.append(f'dd {v},{match},{flags(v,v if match else 512)}')
        total += len(values)
        code += [f'mov esi,data{i}',f'mov ebp,{len(values)}',f'loop{i}:',
                 'mov ecx,[esi]','xor ebx,ebx']
        for k,x in enumerate(keys):
            code += [f'cmp ecx, strict dword {x}', f'je short hit{i}_{k}']
        code += ['cmp ecx, strict dword 512', f'jmp short check{i}']
        for k in range(len(keys)):
            code += [f'hit{i}_{k}:',f'mov ebx,{k+1}',f'jmp short check{i}']
        code += [f'check{i}:']
        if i < len(combos):
            code += ['pushfd','pop eax','and eax,0x8d5','cmp eax,[esi+8]','jne finish']
        code += ['cmp ebx,[esi+4]','jne finish','add esi,12','dec ebp',f'jnz loop{i}']
    code += ['xor edi,edi','finish:','push 0x33','push back','retf',
             'bits 64','back:','mov eax,60','syscall','ud2']
    return '\n'.join(code + tables)+'\n', total


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('tools', type=Path)
    p.add_argument('out', type=Path)
    a = p.parse_args()
    src,n = generate()
    a.out.mkdir(exist_ok=True,parents=True)
    asm = a.out/'chain.asm'
    obj = a.out/'chain.o'
    asm.write_text(src,encoding='ascii')
    subprocess.run(['nasm','-felf64',asm,'-o',obj],check=True)
    subprocess.run([a.tools/'ld.lld','-static','-z','noexecstack','-z',
                    'max-page-size=16384',obj,'-o',a.out/'chain'],check=True)
    print(n, 'branch and flag cases')
