; Only for the fixed-base image identified in pack_classic.py.
; The two leaf functions are relocation free. Keep all application registers.
bits 32
org 0xf4d000

%macro save_state 0
    pushad
    mov ebp,esp
    and esp,-16
    sub esp,144
%assign k 0
%rep 8
    movdqu [esp+16+k*16],xmm%+k
%assign k k+1
%endrep
%endmacro
%macro restore_state 0
%assign k 0
%rep 8
    movdqu xmm%+k,[esp+16+k*16]
%assign k k+1
%endrep
    mov esp,ebp
    popad
%endmacro

    save_state
    mov esi,[0x6a9ec0]
    mov esi,[esi+0x82c]
    lea eax,[esi+0x202c]
    mov [esp],eax
    call count_entries
    mov [esi+0x1d24],eax
    mov eax,563
    cmp eax,562
    restore_state
    jmp 0x930061

times 0x100-($-$$) db 0x90
    cmp dword [edi+0x24],0
    jle .original
    cmp dword [edi+0x28],0
    jle .original
    save_state
    mov eax,[edi+0x38]
    mov [esp],eax
    mov eax,[edi+0x24]
    mov [esp+4],eax
    mov eax,[edi+0x28]
    mov [esp+8],eax
    call scan
    restore_state
    jmp 0x512cd5
.original:
    mov ebp,[edi+0x38]
    xor eax,eax
    jmp 0x512c92

times 0x200-($-$$) db 0x90
    dd 0,65536,32768,21846,16384,13108,10923
align 16
count_entries: incbin 'count.bin'
align 16
scan: incbin 'scan.bin'
