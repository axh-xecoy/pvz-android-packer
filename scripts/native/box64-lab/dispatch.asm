; Static ELF enters 32-bit compatibility mode, with three equivalent
; 128-case lookups. Include unsigned extremes and misses between keys.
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
    mov edi,queries
    jmp [targets+edx*4]

%macro lookup 2
align 64
%1:
    mov ecx,[edi]
%assign index 0
%rep 128
%if %2 = 1
%assign key 1+2*((index*77) % 128)
%else
%assign key 1+2*index
%endif
%if %2 = 2
    cmp dword [edi],key
%else
    cmp ecx,key
%endif
    jne near .miss%+index
    add eax,key+2048
    jmp .next
.miss%+index:
%assign index index+1
%endrep
    add eax,1
.next:
    add edi,4
    cmp edi,qend
    jne %1
    mov edi,queries
    dec ebp
    jne %1
    jmp back32
%endmacro
lookup ordered,0
lookup mixed,1
lookup memory,2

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
targets: dd ordered,mixed,memory
queries:
%assign i 0
%rep 512
    dd (i*53) % 512
%assign i i+1
%endrep
    dd 0xffffffff,0x80000000,0x7fffffff,4095,4096
qend:
