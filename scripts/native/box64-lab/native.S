.global _start, bench
.text
_start:
    bl run
bench:
    mov x15, x30
    mov w3, wzr
    adr x12, counter
    adr x9, targets
    ldr x9, [x9, w2, uxtw #3]
    br x9

.macro scan name, guards, memory
.p2align 5
\name:
    mov w4, wzr
    mov w5, wzr
.if \memory
    str wzr, [x12]
.endif
1:
    ldr w6, [x0, w4, uxtw #2]
    cbz w6, 2f
.if \memory
    ldr w5, [x12]
.endif
    add w5, w5, #1
.if \memory
    str w5, [x12]
.endif
2:
    add w4, w4, #1
.if \guards
.irp n,265,275,294,295
    cmp w4, #\n
    b.eq 2b
.endr
.endif
    cmp w4, #562
    b.le 1b
.if \memory
    ldr w5, [x12]
.endif
    add w3, w3, w5
    subs w1, w1, #1
    b.ne \name
    b done
.endm
scan guarded,1,1
scan reg,1,0
scan plain,0,1
scan both,0,0

.p2align 5
vector:
    movi v1.4s, #0
    mov w4, wzr
1:
    ldr q2, [x0, x4]
    cmeq v2.4s, v2.4s, #0
    sub v1.4s, v1.4s, v2.4s
    add w4, w4, #16
    cmp w4, #2256
    b.ne 1b
    addv s1, v1.4s
    fmov w5, s1
    add w3, w3, #564
    sub w3, w3, w5
    subs w1, w1, #1
    b.ne vector
    b done

.macro calls name, kind
.p2align 5
\name:
    mov w4, wzr
    adr x9, leaves
1:
.if \kind == 0
    add w3, w3, #1
.elseif \kind == 1
    bl leaf
.else
    ldr x10, [x9, w4, uxtw #3]
    blr x10
.endif
    add w4, w4, #1
    cmp w4, #128
    b.ne 1b
    subs w1, w1, #1
    b.ne \name
    b done
.endm
calls inline_loop,0
calls direct,1
calls indirect,2
leaf:
    add w3, w3, #1
    ret
done:
    mov w0, w3
    ret x15

// Replay the instruction shapes observed in the diagnostic DUMP. Use the
// same offsets and loop alignment across cases. Only compare lowering varies.
.macro compare imm, kind
.if \kind == 0
    mov w7, #\imm
    subs w8, w4, w7
.elseif \kind == 1
    subs w8, w4, #\imm
.else
    cmp w4, #\imm
.endif
.endm

.macro replay name, kind
.p2align 6
\name:
    mov w4, wzr
    str wzr, [x12]
1:
    add w7, w0, w4, lsl #2
    ldr w6, [x7]
    subs w8, w6, #0
    b.eq 2f
    movz w7, #:abs_g0_nc:counter
    movk w7, #:abs_g1_nc:counter
    ldr w5, [x7]
    add w5, w5, #1
    str w5, [x7]
2:
    add w4, w4, #1
.irp n,265,275,294,295
    compare \n,\kind
    b.eq 2b
.endr
    compare 562,\kind
    b.le 1b
    ldr w5, [x12]
    add w3, w3, w5
    subs w1, w1, #1
    b.ne \name
    b done
.endm
replay register_cmp,0
replay immediate_sub,1
replay immediate_cmp,2
.p2align 6
group:
.rept 128
    add w3, w3, #1
    ret
    .p2align 4
.endr
.p2align 3
targets: .quad guarded, reg, plain, both, vector, inline_loop, direct, indirect
         .quad register_cmp, immediate_sub, immediate_cmp
leaves:
.set i,0
.rept 128
    .quad group + i*16
    .set i,i+1
.endr
.bss
.p2align 4
counter: .skip 4
