"""Check the experimental compare lowering with the v0.4.4 ARM64 emitter."""
import argparse
from pathlib import Path
import subprocess
import tempfile
import re


def check(source, cc):
    patch = Path(__file__).with_name('box64-v0.4.4-cmp.patch')
    d = source / 'src/dynarec/arm64'
    lines = patch.read_text(encoding='utf8').splitlines()
    body = '\n'.join(s[1:] for s in lines if s.startswith('+') and not s.startswith('+++'))
    if not body.startswith('#if STEP >= 2') or not body.endswith('#endif'):
        raise ValueError('Unexpected patch format')
    flags = ''
    for path in [d / 'dynarec_arm64_private.h', d.parent / 'dynarec_private.h']:
        flags += ''.join(s+'\n' for s in path.read_text(encoding='utf8').splitlines()
                         if re.match(r'^#define (NF_(EQ|SF|VF)|X_(ZF|SF|OF))\s', s))
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        code = work / 'test.c'
        code.write_text(flags + TEST.replace('/* candidate */', body), encoding='ascii')
        exe = work / 'check.exe'
        subprocess.run([cc, '-std=gnu11', '-O2', '-I', d, code, '-o', exe], check=True)
        subprocess.run([exe], check=True)


TEST = r"""
#include <stdint.h>
#include <stdio.h>
#include "arm64_emitter.h"
#define STEP 3
#define MODREG reg
#define FEMIT(word) emitted = (word)
#define SET_DFNONE() cleared = 1
static unsigned emit(int64_t i64, int reg, int wide, int ed, unsigned gen, unsigned need) {
    struct {int w;} rex = {wide};
    struct {struct {struct {unsigned gen_flags;} x64; unsigned need_nat_flags;} insts[1];} obj, *dyn = &obj;
    int ninst = 0, cleared = 0;
    unsigned emitted = 0;
    dyn->insts[0].x64.gen_flags = gen;
    dyn->insts[0].need_nat_flags = need;
    do {
        /* candidate */
    } while (0);
    return cleared ? emitted : 0;
}
int main(void) {
    unsigned tested = 0;
    int imm[] = {-2147483647, -1, 0, 1, 127, 265, 562, 4095, 4096, 65537};
    for (int reg=0; reg<2; ++reg)
    for (int wide=0; wide<2; ++wide)
    for (unsigned i=0; i<sizeof(imm)/sizeof(*imm); ++i)
    for (unsigned flags=0; flags<256; ++flags)
    for (unsigned native=0; native<16; ++native) {
        unsigned actual = emit(imm[i], reg, wide, 11, flags, native);
        int valid = reg && !wide && imm[i]>=1 && imm[i]<4096 && flags &&
            !(flags & ~(X_ZF | X_SF | X_OF)) &&
            (!(flags & X_ZF) || (native & NF_EQ)) &&
            (!(flags & X_SF) || (native & NF_SF)) &&
            (!(flags & X_OF) || (native & NF_VF));
        unsigned expected = valid ? 0x7100001fu | (11u<<5) | (imm[i]<<10) : 0;
        if (actual != expected) return 1;
        ++tested;
    }
    for (int ed=0; ed<31; ++ed)
    for (unsigned k=1; k<4096; ++k) {
        unsigned actual = emit(k, 1, 0, ed, X_ZF | X_OF | X_SF, NF_EQ | NF_SF | NF_VF);
        if (actual != (0x7100001fu | (ed<<5) | (k<<10))) return 2;
        ++tested;
    }
    printf("%u checks passed\n", tested);
}
"""

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('source', type=Path)
    parser.add_argument('--cc', default='gcc')
    args = parser.parse_args()
    check(args.source, args.cc)
