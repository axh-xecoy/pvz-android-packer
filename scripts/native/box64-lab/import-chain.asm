; Cost of a stable i386 import call, one forwarding jump and a short leaf.
bits 64
global _start, bench
extern run
section .bss
align 16
resb 32768
saved: resq 1
section .data
slot: dd stub
next: dd leaf
value: dd 17
section .text
_start:
    and rsp, -16
    call run
bench:
    push rbp
    push rbx
    mov [saved],rsp
    mov esp,saved
    push qword 0x23
    push qword guest
    retfq
bits 32
guest:
    mov ebp,esi
    xor ebx,ebx
    jmp [modes+edx*4]
%macro tail 1
%ifdef KEEP_FLAGS
    add ebx,eax
    dec ebp
    jnz %1
%else
    lea ebx,[ebx+eax]
    sub ebp,1
    jnz %1
    xor ecx,ecx
%endif
    jmp finish
    align 64
%endmacro
align 64
chain:
    call [slot]
    tail chain
first:
    call stub
    tail first
one:
    call [next]
    tail one
direct:
    call leaf
    tail direct
guard:
    mov ecx,[slot]
    cmp ecx,stub
    jne .cold
    mov ecx,[next]
    cmp ecx,leaf
    jne .cold
    call leaf
    tail guard
.cold:
    call ecx
    tail guard
inlined:
    mov eax,[value]
    tail inlined
finish:
    mov eax,ebx
    push dword 0x33
    push dword back
    retf
bits 64
back:
    mov rsp,[saved]
    pop rbx
    pop rbp
    ret
bits 32
align 4096
stub:
    jmp [next]
align 4096
leaf:
    mov eax,[value]
    ret
section .rodata
modes: dd chain,first,one,direct,guard,inlined
