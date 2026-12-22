"""Generate paired sources for the isolated transport experiment under tmp/."""
from pathlib import Path
import shutil

here = Path(__file__).resolve().parent
root = here.parents[2]
work = root / 'tmp/ringlab'
client = work / 'gladio'
server = root / 'winlator/app/src/main/cpp/gladiorenderer'


def replace(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f'expected one anchor: {old}')
    return text.replace(old, new)


def prepare():
    for part in ('include', 'src'):
        shutil.copytree(root / 'gladio' / part, client / part, dirs_exist_ok=True)
    for target in (client / 'include', work):
        shutil.copyfile(here / 'ring-lab.h', target / 'ring-lab.h')

    path = client / 'include/gladio.h'
    s = path.read_text(encoding='utf8')
    s = replace(s, 'static inline bool gl_send(', '#include "ring-lab.h"\nstatic inline bool gl_send(')
    s = replace(s, '    char header[HEADER_SIZE];',
                '    if (lab_pair(ring, requestCode, data, size)) return true;\n    char header[HEADER_SIZE];')
    s = replace(s, '        if (!gl_recv(currentGLContext',
                '        lab_notify(currentGLContext->serverRing, true); \\\n        if (!gl_recv(currentGLContext')
    path.write_text(s, encoding='utf8')
    path = client / 'src/gl_calls.c'
    s = path.read_text(encoding='utf8')
    flush = 'gl_send(currentGLContext->serverRing, REQUEST_CODE_GL_FLUSH, NULL, 0);'
    path.write_text(replace(s, flush, flush + '\n    lab_notify(currentGLContext->serverRing, true);'), encoding='utf8')

    path = client / 'src/ring_buffer.c'
    s = path.read_text(encoding='utf8')
    s = replace(s, '#include "ring_buffer.h"', '#include "ring_buffer.h"\n#define HEADER_SIZE 6\n#include "ring-lab.h"')
    s = replace(s, 'return atomic_store_explicit(ring->tail, tail, memory_order_release);',
                'atomic_store(ring->tail, tail);\n    lab_notify(ring, false);')
    full = 'if (RingBuffer_freeSpace(ring) >= size) break;'
    s = replace(s, full, full + '\n        if (!busyWaitIter) { atomic_fetch_or(ring->status, LAB_FULL); lab_notify(ring, true); }')
    path.write_text(s, encoding='utf8')

    h = (server / 'include/gladio.h').read_text(encoding='utf8')
    read = h[h.index('static inline bool gl_recv('):h.index('static inline bool glx_send(')]
    read = replace(read, 'gl_recv(', 'lab_recv(Lab *lab, ')
    for args, payload in [('header, HEADER_SIZE', 'false'), ('data->buffer, size', 'true')]:
        read = replace(read, f'gl_read_request(ring, {args})', f'lab_read(lab, ring, {args}, {payload})')
    s = (server / 'src/gl_context.c').read_text(encoding='utf8')
    anchor = 'static void* requestHandlerThread('
    s = replace(s, anchor, '#include "ring-lab.h"\n' + read + anchor)
    s = replace(s, '    while (context->running) {',
                "    Lab lab = {.mode = 'A'};\n    while (context->running) {\n        ++lab.commands;")
    s = replace(s, 'bool received = gl_recv(', 'bool received = lab_recv(&lab, ')
    swap = 'case REQUEST_CODE_SWAP_DISPLAY_BUFFERS: {'
    s = replace(s, swap, swap + '\n                lab_swap(&lab, context->serverRing);')
    (work / 'gl_context.c').write_text(s, encoding='utf8')


if __name__ == '__main__':
    prepare()
