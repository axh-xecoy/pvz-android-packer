; 64-bit Linux host stub, 32-bit scan. Deliberately read a protected page.
; The handler must see the precise guest CMP, index and LEA destination.
bits 64
global _start
section .bss
align 16384
resb 65536
stack:
resb 16384
guard:
resb 16384
section .rodata
action: dq handler, 0x4000004, restorer, 0
passed: db 'fault-ok', 10
section .text
_start:
    cmp qword [rsp],2
    jne failure
    mov rax,[rsp+16]
    movzx ebx,byte [rax]
    sub ebx,'0'
    cmp ebx,7
    ja failure
    add ebx,17
    mov eax,13
    mov edi,11
    mov esi,action
    xor edx,edx
    mov r10d,8
    syscall
    test rax,rax
    jnz failure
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
    mov eax,guard-44-4*123
    mov edi,ebx
    shl edi,2
    sub eax,edi
    mov ebp,123
    xor ecx,ecx
top:
    lea edx,[ecx+ebp]
read_word:
    cmp dword [eax+edx*4+44],0
    je near advance
    jmp unexpected
advance:
    add ecx,1
    cmp ecx,strict dword 545
    je short advance
    cmp ecx,strict dword 549
    je short advance
    cmp ecx,strict dword 599
    jle short top
unexpected:
    push 0x33
    push failure
    retf
bits 64
restorer:
    mov eax,15
    syscall
handler:
    mov edi,3
    cmp qword [rsi+16],guard
    jne finish
    ; x86-64 ucontext, gregs start at 40.
    inc edi
    cmp qword [rdx+40+16*8],read_word
    jne finish
    inc edi
    mov eax,[rdx+40+11*8] ; ebx
    cmp [rdx+40+14*8],eax ; ecx
    jne finish
    inc edi
    add eax,123
    cmp [rdx+40+12*8],eax ; edx
    jne finish
    mov eax,1
    mov edi,1
    mov esi,passed
    mov edx,9
    syscall
    xor edi,edi
    jmp finish
failure:
    mov edi,2
finish:
    mov eax,60
    syscall
