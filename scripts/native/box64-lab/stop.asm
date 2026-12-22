; A nonzero dword is the last accessible word. A read of the next element
; would fault. Vary the offset from the start to exercise every exit.
bits 64
global _start
section .bss
align 16384
resb 32768
stack:
resb 16384
guard:
resb 16384
section .text
_start:
    mov eax,10
    mov edi,guard
    mov esi,16384
    xor edx,edx
    syscall
    test rax,rax
    jnz failure
    mov esp,stack
    push 0x23
    push guest
    retfq
bits 32
guest:
    mov dword [guard-4],0x80000000
    xor ebx,ebx
again:
    mov eax,guard-4-44-4*123
    mov edi,ebx
    shl edi,2
    sub eax,edi
    mov ebp,123
    xor ecx,ecx
top:
    lea edx,[ecx+ebp]
    cmp dword [eax+edx*4+44],0
    je near advance
    jmp found
advance:
    add ecx,1
    cmp ecx,strict dword 545
    je short advance
    cmp ecx,strict dword 549
    je short advance
    cmp ecx,strict dword 599
    jle short top
    xor edi,edi
    jmp fail
found:
    cmp ebx,ecx
    jne fail
    sub edx,123
    cmp ebx,edx
    jne fail
    add ebx,1
    cmp ebx,513
    jne again
    xor edi,edi
    jmp finish
fail:
    mov edi,1
finish:
    push 0x33
    push exit64
    retf
bits 64
failure:
    mov edi,2
exit64:
    mov eax,60
    syscall
