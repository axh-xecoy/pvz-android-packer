"""Compile the real Gladio request writers/readers against a tiny in-memory ring."""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
PRELUDE = r"""
#include <assert.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include "request_codes.h"
#define HEADER_SIZE 6
#define ENSURE_ARRAY_CAPACITY(n, cap, buf, unit) assert((n) <= (cap))
typedef struct {atomic_uint *head,*tail; unsigned char *buffer; uint32_t bufferSize;} RingBuffer;
typedef struct {int size, capacity, position; unsigned char *buffer;} ArrayBuffer;
static void ArrayBuffer_rewind(ArrayBuffer *data) { data->size=data->position=0; }
static void gladioObserveFramebufferRequest(short code) { (void)code; }
static int reads,writes;
#define RING_STATUS_PACKET_MODE 256
#define RING_STATUS_EXIT 2
static unsigned flags_for_test, sleeps;
static unsigned RingBuffer_size(RingBuffer *r) { return *r->tail - *r->head; }
static bool RingBuffer_hasStatus(RingBuffer *r, unsigned flag) { return flags_for_test & flag; }
static void usleep(unsigned n) { assert(n==100); ++sleeps; }
static bool RingBuffer_write(RingBuffer *r,const void *data,uint32_t n) {
    writes++;
    if (n > r->bufferSize - (*r->tail - *r->head)) return false;
    for (unsigned i=0; i<n; ++i) r->buffer[(*r->tail)++ % r->bufferSize]=((const unsigned char*)data)[i];
    return true;
}
static bool RingBuffer_read(RingBuffer *r,void *data,uint32_t n) {
    reads++;
    if (n > *r->tail - *r->head) return false;
    for (unsigned i=0; i<n; ++i) ((unsigned char*)data)[i]=r->buffer[(*r->head)++ % r->bufferSize];
    return true;
}
"""
TEST = r"""
int main(void) {
    atomic_uint head=0,tail=0;
    unsigned char storage[64],src[64],dst[64];
    RingBuffer r={&head,&tail,storage,sizeof(storage)};
    ArrayBuffer a={0,sizeof(dst),0,dst};
    for (int i=0;i<64;i++) src[i]=(unsigned char)(i*31);
    for(int offset=0;offset<64;offset++) for(int n=0;n<=58;n++) {
        head=tail=UINT32_MAX-63+offset;
        reads=writes=0;
        assert(gl_send(&r,321,src,n));
        bool contiguous=offset+HEADER_SIZE+n<=64;
#ifdef PVZ_PACKET_MODE
        assert(writes == (contiguous ? 0 : (n ? 2 : 1)));
#else
        assert(writes == (n ? 2 : 1));
#endif
        assert(tail-head==HEADER_SIZE+(unsigned)n);
        short code=0;
        assert(gl_recv(&r,&code,&a,offset & 1 ? REQUEST_CODE_GL_GET_UNIFORM_LOCATION : 0));
        if(contiguous) assert(!reads);
        assert(code==321 && a.position==0 && a.size==n && head==tail);
        assert(!memcmp(src,dst,n));
    }
    head=tail=7;
    assert(gl_send(&r,11,src,8));
    assert(gl_send(&r,12,src+8,29));
    assert(gl_recv(&r,NULL,&a,0) && a.size==8 && !memcmp(src,dst,8));
    assert(gl_recv(&r,NULL,&a,11) && a.size==29 && !memcmp(src+8,dst,29));
    /* Old writer with just the header published must release it before
       waiting for the full-ring payload (mock read returns false). */
    head=tail=0;
    int length=64;
    short code=5;
    assert(RingBuffer_write(&r,&code,2) && RingBuffer_write(&r,&length,4));
    assert(!gl_recv(&r,NULL,&a,0) && head==tail);
    assert(!sleeps);
    flags_for_test=RING_STATUS_PACKET_MODE;
    assert(!gl_recv(&r,NULL,&a,REQUEST_CODE_GL_GET_UNIFORM_LOCATION) && !sleeps);
    assert(!gl_recv(&r,NULL,&a,REQUEST_CODE_GL_GET_INTERNALFORMATIV) && !sleeps);
    assert(!gl_recv(&r,NULL,&a,REQUEST_CODE_SWAP_DISPLAY_BUFFERS) && sleeps==1);
    /* An incomplete payload still sleeps once, even after a query. */
    assert(RingBuffer_write(&r,&code,2) && RingBuffer_write(&r,&length,4));
    assert(!gl_recv(&r,NULL,&a,REQUEST_CODE_GL_GET_UNIFORM_LOCATION) && head==tail && sleeps==2);
    flags_for_test|=RING_STATUS_EXIT;
    assert(!gl_recv(&r,NULL,&a,0) && sleeps==2);
}
"""


def body(path, name):
    source = (ROOT / path).read_text(encoding="utf-8")
    start = source.index("static inline bool " + name + "(")
    helper = body(path, "gl_read_request") if name == "gl_recv" else ""
    return helper + source[start:source.index("\n}", start) + 2] + "\n"


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory) / "test.c"
        source.write_text(PRELUDE + body("gladio/include/gladio.h", "gl_send")
                          + body("winlator/app/src/main/cpp/gladiorenderer/include/gladio.h", "gl_recv")
                          + TEST, encoding="utf-8")
        for flags in ([], ["-DPVZ_PACKET_MODE"]):
            # Windows may keep the previous executable mapped briefly after exit.
            exe = source.with_name("packet.exe" if flags else "stream.exe")
            headers = ROOT / "winlator/app/src/main/cpp/gladiorenderer/include"
            subprocess.run(["gcc", "-std=c11", "-O2", "-Wall", "-Werror", "-I", str(headers),
                            *flags, str(source), "-o", str(exe)], check=True)
            subprocess.run([str(exe)], check=True)
