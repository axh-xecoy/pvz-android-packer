; CPU-only cost of 64 identical increments in 32-bit x86 code.
; The harness and clock are 64-bit, outside the repeated call section.
bits 64
global _start, bench
extern run
section .bss
align 16
resb 32768
stack_end:
saved_sp: resq 1
section .text
_start:
    and rsp,-16
    call run
bench:
    push rbp
    push rbx
    mov [saved_sp],rsp
    mov esp,stack_end
    push qword 0x23
    push qword guest
    retfq
bits 32
guest:
    mov ebp,esi
    xor eax,eax
    mov edi,increment
    jmp [targets+edx*4]

%macro workload 2
align 64
%1:
%assign i 0
%rep 64
%if %2 == 0
    add eax,1
%elif %2 == 1
    call increment
%elif %2 == 2
    call leaf%+i
%elif %2 == 3
    call edi
%elif %2 == 4
    call chain
%endif
%assign i i+1
%endrep
    dec ebp
    jne %1
    jmp back32
%endmacro
workload flat,0
workload direct,1
workload distinct,2
workload indirect,3
workload nested,4

align 64
chain:
    call sub1
    ret
sub1:
    call sub2
    ret
sub2:
    call increment
    ret
increment:
    add eax,1
    ret

%assign i 0
%rep 64
align 16
leaf%+i:
    add eax,1
    ret
%assign i i+1
%endrep

back32:
    push dword 0x33
    push dword back
    retf
bits 64
back:
    mov rsp,[saved_sp]
    pop rbx
    pop rbp
    ret

section .rodata
align 16
targets: dd flat,direct,distinct,indirect,nested
