; Synthetic i386 scans and ASCII comparisons. No game files required.
bits 64
global _start, bench
extern run
section .bss
align 16
resb 32768
saved: resq 1
left: resb 128
right: resb 128
total: resd 1
section .text
_start:
    and rsp, -16
    call run
bench:
    push rbp
    push rbx
    mov [saved],rsp
    mov esp,saved
    push qword 0x23
    push qword guest
    retfq
bits 32
guest:
    mov ebp,esi
    mov dword [total],0
    mov eax,edx
    and eax,3
    movzx eax,byte [lens+eax]
    xor ecx,ecx
.fill:
    mov byte [left+ecx],'a'
    mov byte [right+ecx],'A'
    inc ecx
    cmp ecx,128
    jb .fill
    mov byte [left+eax],0
    mov byte [right+eax],0
    cmp edx,4
    jb scan
    cmp edx,8
    jb compare
    mov byte [right],'B'
    jmp compare
align 32
scan:
    mov eax,left
    mov ecx,0x75dcca27
.next:
    mov cl,[eax]
    add eax,1
    test cl,cl
    jnz .next
    cmp ecx,0x75dcca00
    jne fail
    sub eax,left
    add [total],eax
    dec ebp
    jnz scan
    jmp finish
align 32
compare:
    mov esi,left
    mov edi,right
    mov ecx,128
    mov ebx,0x415a
    mov edx,0x2000
.loop:
    mov ah,[esi]
    db 0x0a,0xe4        ; or ah,ah
    mov al,[edi]
    jz .end
    db 0x0a,0xc0        ; or al,al
    jz .end
    add esi,1
    add edi,1
    db 0x3a,0xe7        ; cmp ah,bh
    jb .other
    db 0x3a,0xe3        ; cmp ah,bl
    ja .other
    db 0x02,0xe6        ; add ah,dh
.other:
    db 0x3a,0xc7        ; cmp al,bh
    jb .check
    db 0x3a,0xc3        ; cmp al,bl
    ja .check
    db 0x02,0xc6        ; add al,dh
.check:
    db 0x3a,0xe0        ; cmp ah,al
    jne .mismatch
    sub ecx,1
    jnz .loop
.end:
    xor ecx,ecx
    cmp ah,al
    je .match
.mismatch:
    add dword [total],1
    jmp .more
.match:
    add dword [total],2
.more:
    dec ebp
    jnz compare
    jmp finish
fail:
    mov dword [total],0
finish:
    mov eax,[total]
    push dword 0x33
    push dword back
    retf
bits 64
back:
    mov rsp,[saved]
    pop rbx
    pop rbp
    ret
section .rodata
lens: db 0,7,32,127
