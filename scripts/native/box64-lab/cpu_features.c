#include <sys/auxv.h>
#include <asm/hwcap.h>
#include <stdio.h>
#include <unistd.h>
#include <signal.h>
#include <setjmp.h>
static sigjmp_buf out;
static void unsupported(int unused) { siglongjmp(out, 1); }
#define REG(n, s)                                                                                  \
    do {                                                                                           \
        if (!sigsetjmp(out, 1)) {                                                                  \
            unsigned long v;                                                                       \
            asm volatile("mrs %0, " #s : "=r"(v));                                                 \
            printf("\"CP " #n "\"=hex(b):");                                                       \
            for (int j = 0; j < 8; j++)                                                            \
                printf("%s%02x", j ? "," : "", (unsigned)(v >> (8 * j)) & 255);                    \
            puts("");                                                                              \
        }                                                                                          \
    } while (0)
int main(void) {
    if (!(getauxval(AT_HWCAP) & HWCAP_CPUID))
        return 2;
    signal(SIGILL, unsupported);
    puts("\n[Hardware\\\\Description\\\\System\\\\CentralProcessor\\\\0] 0");
    REG(5801, ctr_el0);
    REG(4000, midr_el1);
    REG(4030, id_aa64isar0_el1);
    REG(4031, id_aa64isar1_el1);
    REG(4032, S3_0_C0_C6_2);
    REG(4033, S3_0_C0_C6_3);
    REG(4038, id_aa64mmfr0_el1);
    REG(4039, id_aa64mmfr1_el1);
    REG(403A, id_aa64mmfr2_el1);
    REG(403B, S3_0_C0_C7_3);
    REG(4020, id_aa64pfr0_el1);
    REG(4021, id_aa64pfr1_el1);
    REG(4022, S3_0_C0_C4_2);
    REG(4024, S3_0_C0_C4_4);
    REG(4025, S3_0_C0_C4_5);
    return 0;
}
