; Enter x86 compat mode for the entire test. Check both the guest stack
; contents and where execution really resumes, including a changed return.
bits 64
global _start
section .bss
align 16
resb 32768
stack_end:
section .text
_start:
    mov esp,stack_end
    push 0x23
    push guest
    retfq
bits 32
guest:
    xor ebp,ebp
    mov ebx,128
again:
    xor eax,eax
    mov esi,after_direct
    call leaf
after_direct:
    inc ebp
    mov esi,after_indirect
    mov edi,leaf
    call edi
after_indirect:
    inc ebp
    mov esi,after_memory
    call [pointer]
after_memory:
    inc ebp
    push dword 0x12345
    push dword 0x6789
    call cleanup
    cmp esp,stack_end
    jne failure
    cmp eax,4
    jne failure
    mov ecx,48
    call nested
    cmp eax,52
    jne failure
    call redirect
    jmp failure
redirected:
    cmp esp,stack_end
    jne failure
    dec ebx
    jnz again
    cmp ebp,384
    jne failure
    ; Enter a location following a CALL using a separate branch target.
    mov eax,9
    xor edx,edx
    mov esi,shared
    call leaf
shared:
    inc eax
    test edx,edx
    jnz .second
    cmp eax,11
    jne failure
    inc edx
    mov edi,shared
    jmp edi
.second:
    cmp eax,12
    jne failure
    cmp esp,stack_end
    je success
    jmp failure
leaf:
    cmp esi,[esp]
    jne failure
    inc eax
    ret
cleanup:
    cmp dword [esp+4],0x6789
    jne failure
    cmp dword [esp+8],0x12345
    jne failure
    inc eax
    ret 8
nested:
    dec ecx
    jz .done
    call nested
.done:
    inc eax
    ret
redirect:
    mov dword [esp],redirected
    ret
failure:
    mov edi,1
    jmp finish
success:
    xor edi,edi
finish:
    push 0x33
    push exit64
    retf
bits 64
exit64:
    mov eax,60
    syscall
section .rodata
pointer: dd leaf
