"""Exercise the actual GLX context request builders against a local test endpoint."""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2] / 'gladio'
arrays = (ROOT / 'src/arrays.c').read_text()
glx = (ROOT / 'src/glx_calls.c').read_text()


def function(src, name):
    start = src.index('Bool ' + name + '(') if name == 'glXMakeCurrent' else src.index(name + '(')
    return src[src.rfind('\n', 0, start)+1:src.index('\n}', start)+2] + '\n'


code = r'''
#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include "arrays.h"
typedef void Display;
typedef int Bool, GLXFBConfig;
typedef int GLXDrawable;
static int maxContextId=1, serverFd, locked, created, received, fail;
typedef struct Context { int id, drawable, clientState; } *GLXContext;
static struct Thread {
    GLXContext glxContext;
    int *clientState, serverRing, clientRing;
} thread, *currentGLContext;
static ArrayBuffer inputBuffer;
#define REQUEST_CODE_SET_CURRENT_RENDER_WINDOW 1
static void createGLContextForCallingThread(void) {
    if (fail != 3) currentGLContext = &thread;
}
static void destroyGLContextForCallingThread(void) { currentGLContext = NULL; }
static bool gl_send(int ring, int code, void *data, int size) {
    assert(locked && size==8 && ((int *)data)[0]==42);
    return fail != 1;
}
static bool gl_recv(int ring, void *code, ArrayBuffer *reply) { return fail != 2; }
static int packet[16], length;
#define DEFAULT_FBCONFIG_ID 1
#define GLX_OPCODE_CREATE_CONTEXT_ATTRIBS_ARB 34
#define GLX_OPCODE_QUERY_VERSION 7
#define GLX_CALL_LOCK() assert(++locked==1)
#define GLX_CALL_UNLOCK() assert(--locked==0)
static bool gladioInitOnce(void) { return true; }
static bool glx_send(int fd, char op, void *data, int size) {
    assert(locked && (op == 34 || op == 7) && size <= sizeof(packet));
    memcpy(packet, data, size);
    length = size;
    return fail != 1;
}
static bool glx_recv(int fd, ArrayBuffer *reply) {
    received++;
    reply->buffer = malloc(24);
    reply->size = reply->capacity = 24;
    memcpy(reply->buffer, (int[]){1, 4}, 8);
    return fail != 2;
}
static GLXContext createGLXContext(Display *dpy, int id, GLXContext share) {
    static struct Context ctx;
    assert(locked && packet[0]==id);
    ctx.id = id;
    created++;
    return &ctx;
}
'''
code += arrays[arrays.index('#define ARRAY_BUFFER_PUT_TYPE'):arrays.index('void ArrayBuffer_put(')]
for name in ['ArrayBuffer_put', 'ArrayBuffer_putInt', 'ArrayBuffer_putBytes', 'ArrayBuffer_getInt', 'ArrayBuffer_free']:
    code += function(arrays, name)
for name in ['glXCreateContextAttribsARB', 'glXCreateNewContext', 'glXMakeCurrent', 'glXQueryVersion']:
    code += function(glx, name)
code += r'''
int main(void) {
    int empty[] = {0}, attrs[] = {0x2091,3,0x2092,0,0};
    struct Context share={77};
    assert(glXCreateNewContext(NULL,1,0,NULL,1));
    assert(length==24 && packet[1]==1 && packet[3]==0 && packet[4]==1 && packet[5]==0);
    assert(glXCreateContextAttribsARB(NULL,1,NULL,0,empty));
    assert(length==24 && packet[4]==0 && packet[5]==0);
    assert(glXCreateContextAttribsARB(NULL,1,&share,1,attrs));
    assert(length==40 && packet[3]==77 && packet[5]==2 && !memcmp(packet+6,attrs,16));
    for (fail=1; fail<=2; fail++) assert(!glXCreateNewContext(NULL,1,0,NULL,1));
    assert(!locked && created==3 && received==4);
    assert(!glXMakeCurrent(NULL,42,&share) && !locked && !currentGLContext);
    fail=0;
    assert(glXMakeCurrent(NULL,42,&share) && !locked && share.drawable==42);
    struct Context other={11};
    for (fail=1; fail<=2; ++fail) {
        assert(!glXMakeCurrent(NULL,42,&other) && !locked);
        assert(!other.drawable && currentGLContext->glxContext==&share);
    }
    assert(glXMakeCurrent(NULL,0,NULL) && !currentGLContext && !locked);
    int major = -1, minor = -1;
    for (fail=1; fail<=2; ++fail) {
        assert(!glXQueryVersion(NULL,&major,&minor) && !locked);
        assert(major == -1 && minor == -1);
    }
    fail=0;
    assert(glXQueryVersion(NULL,&major,&minor) && !locked);
    assert(length==8 && packet[0]==1 && packet[1]==4 && major==1 && minor==4);
}
'''
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / 'glx.exe'
    subprocess.run(['gcc', '-std=c11', '-O2', '-Wall', '-Werror', '-I', ROOT/'include',
                    '-x', 'c', '-', '-o', exe], input=code, text=True, check=True)
    subprocess.run([exe], check=True)
