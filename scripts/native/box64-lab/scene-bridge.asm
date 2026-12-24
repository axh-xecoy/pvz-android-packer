; 64-bit Linux harness enters 32-bit mode once per entire timing window.
bits 64
global _start, bench
extern run
section .bss
align 16
    resb 32768
saved_sp: resq 1
section .text
_start:
    and rsp, -16
    call run
bench:
    push rbp
    push rbx
    mov [saved_sp], rsp
    mov esp, saved_sp
    push qword 0x23
    push qword enter32
    retfq
bits 32
enter32:
    sub esp, 4
    push edx
    push esi
    push edi
    call kernel
    add esp, 16
    push dword 0x33
    push dword exit64
    retf
bits 64
exit64:
    mov rsp, [saved_sp]
    pop rbx
    pop rbp
    ret
section .guest progbits alloc exec nowrite align=64
kernel: incbin "i386.bin"
