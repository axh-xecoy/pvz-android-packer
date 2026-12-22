; Same process, same 32-bit arithmetic, same data below 4 GiB.  Only guest
; mode, address generation, call/return width and pointer stride differ.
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
    mov ebp, esi
    xor ebx, ebx
    mov eax, [targets+rdx*4]
    cmp edx, 13
    je .to32
    test edx, 1
    jnz .to64
.to32:
    push qword 0x23
    push rax
    retfq
.to64:
    jmp rax

%macro suite 1
bits %1
%if %1 = 32
%define BASE edi
%define IDX ecx
%define SCALE 4
%else
%define BASE rdi
%define IDX rcx
%define SCALE 8
%endif
align 64
guard%1:
    xor ecx, ecx
    mov dword [counter], 0
.scan:
    cmp dword [BASE+IDX*4], 0
    je .advance
    add dword [counter], 1
.advance:
    add ecx, 1
    cmp ecx, 265
    je .advance
    cmp ecx, 275
    je .advance
    cmp ecx, 294
    je .advance
    cmp ecx, 295
    je .advance
    cmp ecx, 562
    jle .scan
    add ebx, [counter]
    dec ebp
    jnz guard%1
    jmp exit%1

%assign k 1
%rep 7
%if k != 6
align 64
loop%1_%+k:
    xor ecx, ecx
.again:
%if k = 1
    add ebx, 1
%elif k = 2
    call tiny%1
%elif k = 3
    call [single%1]
%elif k = 4
    call [table%1+IDX*SCALE]
%elif k = 5
    call outer%1
%elif k = 7
    call [work%1]
%endif
    add ecx, 1
    cmp ecx, 128
    jne .again
    dec ebp
    jnz loop%1_%+k
    jmp exit%1
%endif
%assign k k+1
%endrep
align 64
outer%1:
    call inner%1
    ret
inner%1:
    call tiny%1
    ret
tiny%1:
    add ebx, 1
    ret
; Synthetic small method. Verify its accumulated result in the C harness.
medium%1:
    mov eax, [BASE+IDX*4]
    mov edx, eax
    %rep 16
        rol edx, 3
        xor edx, eax
    %endrep
    add ebx, edx
    ret
align 64
leaves%1:
%rep 128
    add ebx, 1
    ret
    align 16
%endrep
%undef BASE
%undef IDX
%undef SCALE
%endmacro
suite 32
suite 64

; Mode 12 follows two near indirect jumps. Mode 13 follows two m16:32
; far jumps (32 -> 64 -> 32). The 64-bit target checks its decoding mode.
bits 32
align 64
near_loop:
    xor ecx, ecx
.again:
    jmp [near_enter]
.enter:
    add ebx, 1
    jmp [near_return]
.return:
    add ecx, 1
    cmp ecx, 128
    jne .again
    dec ebp
    jnz near_loop
    jmp exit32
align 64
far_loop:
    xor eax, eax
    xor ecx, ecx
.again:
    jmp far [far_enter]
bits 64
.enter:
    add rbx, 1              ; REX.W would decrement EAX if decoded as i386
    jmp far dword [far_return]
bits 32
.return:
    add ecx, 1
    cmp ecx, 128
    jne .again
    add ebx, eax
    dec ebp
    jnz far_loop
exit32:
    push dword 0x33
    push dword exit64
    retf
bits 64
exit64:
    mov eax, ebx
    mov rsp, [saved_sp]
    pop rbx
    pop rbp
    ret

section .rodata
targets: dd guard32,guard64,loop32_1,loop64_1,loop32_2,loop64_2,loop32_3,loop64_3
         dd loop32_4,loop64_4,loop32_5,loop64_5,near_loop,far_loop,loop32_7,loop64_7
near_enter: dd near_loop.enter
near_return: dd near_loop.return
far_enter: dd far_loop.enter
           dw 0x33
far_return: dd far_loop.return
            dw 0x23
single32: dd tiny32
work32: dd medium32
align 8
single64: dq tiny64
work64: dq medium64
align 64
table32:
%assign n 0
%rep 128
    dd leaves32+n*16
%assign n n+1
%endrep
table64:
%assign n 0
%rep 128
    dq leaves64+n*16
%assign n n+1
%endrep
