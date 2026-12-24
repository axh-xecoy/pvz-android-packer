; Test both encodings of OR, TEST, and unsigned immediate comparisons.
; Each register sees every byte and nonzero bits in its other three bytes.
bits 64
global _start
section .bss
align 16
    resb 32768
top:
section .text
_start:
    mov esp, top
    push 0x23
    push guest
    retfq

bits 32
%macro verify 4
    ; check the full register before testing the control flow result
    j%1 %%taken
    mov edi, 0
    jmp %%check
%%taken:
    mov edi, 1
%%check:
    cmp %2, esi
    jne fail
    cmp ebp, %3
    set%4 cl
    movzx ecx, cl
    cmp ecx, edi
    jne fail
    mov %2, esi
%endmacro

%macro suite 3
    mov esi, ebp
    shl esi, %3
    or esi, (0x96a5783c & ~(0xff << %3))
    mov %1, esi
    db 0x08, (0xc0 + 9*%2)
    verify z, %1, 0, e
    db 0x0a, (0xc0 + 9*%2)
    verify nz, %1, 0, ne
    db 0x84, (0xc0 + 9*%2)
    verify z, %1, 0, e
    ; Preserve signed and parity flag consumers on the generic path.
    db 0x84, (0xc0 + 9*%2)
    verify s, %1, 128, ae
    db 0x08, (0xc0 + 9*%2)
    verify p, %1, 0, p
    %assign k 0
    %rep 6
        db 0x80, (0xf8 + %2), k
        verify b, %1, k, b
        db 0x80, (0xf8 + %2), k
        verify a, %1, k, a
        db 0x80, (0xf8 + %2), k
        verify e, %1, k, e
        %assign k (k*2+1)
    %endrep
    db 0x80, (0xf8 + %2), 255
    verify ae, %1, 255, ae
    db 0x80, (0xf8 + %2), 128
    verify be, %1, 128, be
    %if (%2 & 3) == 2
        %define other 4
        mov eax, 0x7f00
    %else
        %define other 6
        mov edx, 0x7f00
    %endif
    db 0x38, (0xc0 + %2 + 8*other)
    verify a, %1, 127, a
    db 0x3a, (0xc0 + 8*%2 + other)
    verify b, %1, 127, b
    %undef other
    %if %2 == 0
        db 0x3c, 200
        verify e, %1, 200, e
    %endif
%endmacro

guest:
    xor ebp, ebp
.next:
    suite eax,0,0
    suite ecx,1,0
    suite edx,2,0
    suite ebx,3,0
    suite eax,4,8
    suite ecx,5,8
    suite edx,6,8
    suite ebx,7,8
    inc ebp
    cmp ebp, 256
    jne .next
    xor edi, edi
    jmp done
fail:
    mov edi, 1
done:
    push 0x33
    push back
    retf
bits 64
back:
    mov eax, 60
    syscall
    ud2
