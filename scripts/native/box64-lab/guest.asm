%ifdef PE32
bits 32
global _bench
section .bss
counter: resd 1
section .text
_bench:
    push ebp
    push ebx
    push edi
    push esi
    mov edi, [esp+20]
    mov esi, [esp+24]
    mov edx, [esp+28]
%else
; Only the freestanding clock and output harness runs in long mode.
; Enter the same x86 compatibility mode used by 32-bit guest code.
bits 64
global _start, bench
extern run
section .bss
align 16
scratch: resb 32768
stack_end:
saved_sp: resq 1
counter: resd 1
section .text
_start:
    and rsp, -16
    call run

bench:
    push rbp
    push rbx
    mov [saved_sp], rsp
    mov esp, stack_end
    push qword 0x23
    push qword guest
    retfq
bits 32
guest:
%endif
    mov ebp, esi
    xor ebx, ebx
    jmp [targets+edx*4]

; Data contains zeros at the four excluded positions and at the SIMD pad.
; Thus the three independent changes below preserve this input's count.
%ifndef INDEXED_SCAN
%define INDEXED_SCAN 0
%endif
%macro scan 3
align 32
%1:
    xor ecx, ecx
    xor eax, eax
%if %3 && INDEXED_SCAN
    ; Keep the counter and input in one allocation. See harness.c.
    mov esi, ebp
    mov ebp, 2048
    lea eax, [edi-2048*4-44]
    mov dword [eax+7460], 0
    push edx
%elif %3
    mov dword [counter], 0
%endif
.next:
%if %3 && INDEXED_SCAN
    lea edx, [ecx+ebp]
    cmp dword [eax+edx*4+44], 0
    je near .advance
    add dword [eax+7460], 1
%else
    cmp dword [edi+ecx*4], 0
    je .advance
%if %3
    add dword [counter], 1
%else
    add eax, 1
%endif
%endif
.advance:
    add ecx, 1
%if %2
    cmp ecx, 265
    je .advance
    cmp ecx, 275
    je .advance
    cmp ecx, 294
    je .advance
    cmp ecx, 295
    je .advance
%endif
    cmp ecx, 562
    jle .next
%if %3 && INDEXED_SCAN
    pop edx
    mov ebp, esi
    mov eax, [eax+7460]
%elif %3
    mov eax, [counter]
%endif
    add ebx, eax
    dec ebp
%ifdef ROTATING_SCAN
    ; The sparse harness supplies a multiple of 32 repetitions.
    jz done
    add edi, 4096
    test ebp, 31
    jnz %1
    sub edi, 32*4096
    jmp %1
%else
    jnz %1
    jmp done
%endif
%endmacro
scan guarded,1,1
scan reg,1,0
scan plain,0,1
scan both,0,0
align 32
vector:
    pxor xmm0, xmm0
    pxor xmm1, xmm1
    xor ecx, ecx
.vec:
    movdqa xmm2, [edi+ecx]
    pcmpeqd xmm2, xmm0
    psubd xmm1, xmm2
    add ecx, 16
    cmp ecx, 2256
    jne .vec
    pshufd xmm2, xmm1, 0x4e
    paddd xmm1, xmm2
    pshufd xmm2, xmm1, 0xb1
    paddd xmm1, xmm2
    movd eax, xmm1
    add ebx, 564
    sub ebx, eax
    dec ebp
    jnz vector
    jmp done

%macro calls 2
align 32
%1:
    xor ecx, ecx
.again:
%if %2 = 0
    add ebx, 1
%elif %2 = 1
    call leaf
%else
    call [leaves+ecx*4]
%endif
    add ecx, 1
    cmp ecx, 128
    jne .again
    dec ebp
    jnz %1
    jmp done
%endmacro
calls inline_loop,0
calls direct,1
calls indirect,2
leaf:
    add ebx, 1
    ret
done:
    mov eax, ebx
%ifdef PE32
    pop esi
    pop edi
    pop ebx
    pop ebp
    ret
%else
    push dword 0x33
    push dword back
    retf
bits 64
back:
    mov rsp, [saved_sp]
    pop rbx
    pop rbp
    ret
bits 32
%endif
%ifndef LEAF_STRIDE
%define LEAF_STRIDE 16
%endif
align 64
group:
%rep 128
    add ebx, 1
    ret
    times LEAF_STRIDE-4 db 0x90
%endrep
%ifdef PE32
section .rdata
%else
section .rodata
%endif
targets: dd guarded, reg, plain, both, vector, inline_loop, direct, indirect
leaves:
%assign i 0
%rep 128
    dd group + i*LEAF_STRIDE
%assign i i+1
%endrep
