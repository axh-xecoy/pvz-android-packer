/* Host-side regression test for the lab's vertex stream. No Wine or GPU needed. */
#include <assert.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

typedef unsigned int UINT;
typedef uint32_t DWORD;
typedef unsigned char BYTE;
typedef int BOOL, HRESULT;
#define TRUE 1
#define FALSE 0
#define WINED3D_BIND_VERTEX_BUFFER 1
#define D3D_OK 0
#define SUCCEEDED(hr) ((hr) >= 0)
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define LAB_VERTICES 4

struct lab_stats { UINT mode, draws, reuse, wraps, batch, large, large_hits, reserve_fail; };
struct wined3d_buffer { BYTE data[512]; };
struct wined3d_streaming_buffer { struct wined3d_buffer *buffer; UINT pos; };
struct d3d_device {
    int hardware_device, recording;
    void *wined3d_device;
    struct lab_cache *lab_cache;
    struct wined3d_streaming_buffer vertex_buffer;
};
static int fail_once;

static void wined3d_streaming_buffer_cleanup(struct wined3d_streaming_buffer *s)
{
    free(s->buffer);
    s->buffer = NULL;
}

static void wined3d_streaming_buffer_init(struct wined3d_streaming_buffer *s, UINT flags)
{
    assert(flags == WINED3D_BIND_VERTEX_BUFFER);
    memset(s, 0, sizeof(*s));
}

static HRESULT wined3d_streaming_buffer_upload(void *device, struct wined3d_streaming_buffer *s,
        const void *src, UINT size, UINT stride, UINT *offset)
{
    (void)device;
    if (fail_once) { fail_once = 0; return -1; }
    if (!s->buffer) s->buffer = malloc(sizeof(*s->buffer));
    assert(s->buffer && size <= sizeof(s->buffer->data));
    s->pos = (s->pos + stride - 1) / stride * stride;
    if (s->pos + size > sizeof(s->buffer->data)) s->pos = 0;
    if (!s->pos) memset(s->buffer, 0xff, sizeof(*s->buffer));
    *offset = s->pos;
    memcpy(s->buffer->data + *offset, src, size);
    s->pos += size;
    return D3D_OK;
}

static HRESULT wined3d_streaming_buffer_map(void *dev, struct wined3d_streaming_buffer *s,
        UINT size, UINT stride, UINT *pos, void **data)
{
    (void)dev; (void)stride; (void)pos; (void)data;
    assert(!s->buffer && size == 2 * 1024 * 1024);
    return -1;
}

static void wined3d_streaming_buffer_unmap(struct wined3d_streaming_buffer *s)
{
    (void)s;
    assert(0);
}

#define LAB_CACHE_TEST
#define LAB_BATCH
#include "submission.inc"

static void check(struct d3d_device *d, BYTE *v, UINT size, UINT stride, int hit)
{
    UINT pos, prior = lab.reuse;
    struct wined3d_buffer *buffer;
    assert(lab_upload(d, v, size, stride, &pos, &buffer) == D3D_OK);
    assert(lab.reuse == prior + hit);
    assert(pos % stride == 0 && !memcmp(buffer->data + pos, v, size));
}

int main(void)
{
    struct d3d_device device = {.hardware_device = 1};
    BYTE v[384] = {0};

    check(&device, v, 128, 32, 0);
    lab.mode = LAB_VERTICES;
    check(&device, v, 128, 32, 0);
    check(&device, v, 128, 32, 1);
    v[127] = 1; /* Same hash, different color or UV. */
    check(&device, v, 128, 32, 0);
    check(&device, v, 128, 16, 0);
    check(&device, v, 128, 16, 1);
    v[0] = 1;
    check(&device, v, 128, 16, 0);
    v[0] = 2;
    check(&device, v, 128, 16, 0);
    assert(lab.wraps == 2);
    v[0] = 0;
    check(&device, v, 128, 16, 0); /* Old entry after discard. */
    check(&device, v, 224, 32, 0);
    device.recording = 1;
    check(&device, v, 128, 16, 0);
    device.recording = 0;
    fail_once = 1;
    v[0] = 3;
    check(&device, v, 128, 16, 0);
    assert(!device.lab_cache);
    check(&device, v, 128, 16, 0);
    lab.batch = 4;
    check(&device, v, 384, 32, 0);
    check(&device, v, 384, 32, 1);
    assert(lab.large_hits == 1);
    v[383] = 1;
    check(&device, v, 384, 32, 0);
    check(&device, v, 384, 32, 1);
    lab.batch = 5;
    check(&device, v, 384, 32, 0);
    lab.batch = 4;
    check(&device, v, 384, 32, 0);
    check(&device, v, 384, 32, 1);
    device.lab_cache->epoch = UINT32_MAX;
    lab_discard(device.lab_cache);
    assert(device.lab_cache->epoch == 1);
    check(&device, v, 384, 32, 0);
    lab.batch = 7;
    check(&device, v, 384, 32, 0);
    check(&device, v, 384, 32, 1);
    assert(lab.reserve_fail == 1);
    lab.batch = 4;
    check(&device, v, 384, 32, 0);
    lab_free(&device);
    wined3d_streaming_buffer_cleanup(&device.vertex_buffer);
    return 0;
}
