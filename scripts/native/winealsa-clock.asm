; nasm -f bin scripts/native/winealsa-clock.asm -o timer.bin
; Wine 10.10, winealsa.so x86_64-unix, alsa_timer_loop after QPC.
; Only for the exact input and output hashes in WineAudioClock.java.
; r14 = next, [rbx+0x30] = last_period_time, rcx = positive period.
bits 64
org 0x6501
    mov rax, r14
    sub rax, [rbx+0x30]
    cmp rax, -10000000       ; one second in 100 ns units
    jge clamp
    sub r14, rax             ; next = last_period_time
    xor eax, eax
clamp:
    mov rdx, rcx
    sar rdx, 1
    cmp rax, rdx
    jg short 0x64a0          ; existing positive half-period clamp
    neg rdx
    cmp rax, rdx
    cmovl rax, rdx
    jmp near 0x64a3          ; existing delay and next-period update
    nop
