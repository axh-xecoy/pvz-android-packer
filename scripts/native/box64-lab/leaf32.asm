; Cross 1 KiB and 4 MiB dispatch boundaries at the same indirect call site.
; The fourth target and its destination share the low ten bits in distinct leaves.
bits 64
global _start
section .bss
align 16
resb 16384
stack:
slot: resd 1
section .text
_start:
    mov esp, stack
    push 0x23
    push guest
    retfq
bits 32
guest:
    mov ecx, 256
again:
    xor ebx, ebx
next:
    mov eax, [targets + ebx*4]
    mov [slot], eax
    call dword [slot]
    cmp eax, ebx
    jne failure
    inc ebx
    cmp ebx, 4
    jb next
    loop again
    xor edi, edi
    jmp done
failure:
    mov edi, 1
done:
    push 0x33
    push finish
    retf
bits 64
finish:
    mov eax, 60
    syscall
section .rodata
targets: dd first, second, third, fourth
section .leaves progbits alloc exec nowrite align=1024
bits 32
first:  xor eax, eax
        ret
times 1018-($-$$) db 0x90
second: mov eax, 1
        ret
third:  mov eax, 2
        ret
times 2048-($-$$) db 0x90
fourth: mov eax, landing
        jmp eax
times 3072-($-$$) db 0x90
landing: mov eax, 3
         ret
