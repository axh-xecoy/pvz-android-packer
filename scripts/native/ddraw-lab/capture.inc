/* A bounded side recording on the existing Wine mutex. No rendering changes.
 * Only the public, explicitly listed packet fields are serialized. */
#include "packet.h"
BOOL capture_requested;
static BOOL recording_frame;
static struct {
    struct tl_header head;
    struct tl_state states[MAX_STATES];
    struct tl_draw draws[MAX_DRAWS];
    struct tl_vertex vertices[MAX_VERTICES];
    struct wined3d_texture *ids[MAX_TEXTURES];
    UINT hint[2048];
    struct ddraw_surface *target;
    UINT barrier;
} packet;

#ifdef TL_LIVE
#include "producer.inc"
#endif

static void capture_draw(struct d3d_device *dev, UINT primitive, DWORD fvf, const BYTE *src,
        UINT count, UINT stride)
{
    struct tl_header *h = &packet.head;
    const struct wined3d_stateblock_state *s = dev->stateblock_state;
    struct wined3d_texture *tex = s->textures[0];
    const unsigned int *r = s->rs, *a = s->sampler_states[0], *t = s->texture_states[0];
    struct tl_state state = {
        r[WINED3D_RS_ALPHABLENDENABLE], r[WINED3D_RS_SRCBLEND], r[WINED3D_RS_DESTBLEND],
        r[WINED3D_RS_BLENDOP], r[WINED3D_RS_ZENABLE], r[WINED3D_RS_ZWRITEENABLE],
        r[WINED3D_RS_ZFUNC], r[WINED3D_RS_CULLMODE], r[WINED3D_RS_ALPHATESTENABLE],
        r[WINED3D_RS_ALPHAFUNC], r[WINED3D_RS_ALPHAREF], r[WINED3D_RS_SPECULARENABLE],
        r[WINED3D_RS_FOGENABLE], r[WINED3D_RS_COLORKEYENABLE], r[WINED3D_RS_SCISSORTESTENABLE],
        !!s->textures[1], a[WINED3D_SAMP_ADDRESS_U], a[WINED3D_SAMP_ADDRESS_V],
        a[WINED3D_SAMP_MAG_FILTER], a[WINED3D_SAMP_MIN_FILTER], a[WINED3D_SAMP_MIP_FILTER],
        t[WINED3D_TSS_TEXTURE_TRANSFORM_FLAGS], t[WINED3D_TSS_COLOR_OP], t[WINED3D_TSS_COLOR_ARG1],
        t[WINED3D_TSS_COLOR_ARG2], t[WINED3D_TSS_ALPHA_OP], t[WINED3D_TSS_ALPHA_ARG1], t[WINED3D_TSS_ALPHA_ARG2]
    };
    UINT i, id, k, w = 1, height = 1;
    if (h->errors) return;
    if (!dev->target || !src || dev->version != 7 || h->draws == MAX_DRAWS ||
            count > MAX_VERTICES - h->vertices || !count ||
            !((fvf == 0x1c4 && stride == 32) || (fvf == 0x144 && stride == 28)
            || (fvf == 0x104 && stride == 24))) goto fail;
    if (!packet.target) {
        packet.target = dev->target;
        h->width = dev->target->surface_desc.dwWidth;
        h->height = dev->target->surface_desc.dwHeight;
    }
    if (packet.target != dev->target) goto fail;
    if (tex) {
        struct wined3d_resource_desc desc;
        wined3d_resource_get_desc(wined3d_texture_get_resource(tex), &desc);
        w = desc.width;
        height = desc.height;
        UINT slot = ((UINT_PTR)tex >> 5) & 2047;
        id = packet.hint[slot];
        if (id >= h->textures || packet.ids[id] != tex)
        {
            for (id = 0; id < h->textures && packet.ids[id] != tex; ++id) {}
            packet.hint[slot] = id;
        }
        if (id == MAX_TEXTURES) goto fail;
        if (id == h->textures) packet.ids[h->textures++] = tex;
        ++id;
#ifdef TL_LIVE
        if (writing && !live_texture(tex, id, &desc, a)) goto fail;
#endif
    } else id = 0;
    for (k = 0; k < h->states && memcmp(&state, &packet.states[k], sizeof(state)); ++k) {}
    if (k == MAX_STATES) goto fail;
    if (k == h->states) packet.states[h->states++] = state;
    packet.draws[h->draws++] = (struct tl_draw){primitive, fvf, count, id, w, height, k, packet.barrier};
    if (stride == sizeof(struct tl_vertex))
    {
        memcpy(packet.vertices + h->vertices, src, count * stride);
        h->vertices += count;
        return;
    }
    for (i = 0; i < count; ++i, src += stride) {
        struct tl_vertex *v = &packet.vertices[h->vertices++];
        memcpy(v, src, 16);
        v->diffuse = 0xffffffffu;
        v->specular = 0;
        if (stride > 24) memcpy(&v->diffuse, src + 16, stride - 24);
        memcpy(&v->u, src + stride - 8, 8);
    }
    return;
fail:
    ++h->errors;
}

static BOOL capture_write(HANDLE f, const void *data, DWORD size)
{
    DWORD written;
    return WriteFile(f, data, size, &written, NULL) && written == size;
}

void capture_flip(void)
{
    static UINT index;
    struct tl_header *h = &packet.head;
#ifdef TL_LIVE
    if (writing || live_mode || mailbox) {
        live_flip();
        index = 0;
        recording_frame = writing;
        if (!recording_frame) return;
        *h = (struct tl_header){.magic = TL_MAGIC};
        packet.barrier = 0;
        packet.target = NULL;
        return;
    }
#endif
    if (recording_frame) {
        char path[] = "C:\\draw0.tl";
        HANDLE f;
        path[7] += index++;
        f = CreateFileA(path, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, 0, NULL);
        if (f != INVALID_HANDLE_VALUE) {
            BOOL ok = capture_write(f, h, sizeof(*h))
                    && capture_write(f, packet.states, h->states * sizeof(*packet.states))
                    && capture_write(f, packet.draws, h->draws * sizeof(*packet.draws))
                    && capture_write(f, packet.vertices, h->vertices * sizeof(*packet.vertices));
            CloseHandle(f);
            if (!ok) DeleteFileA(path);
        }
    }
    if (!capture_requested) index = 0;
    recording_frame = capture_requested && index < 3;
    if (recording_frame) {
        *h = (struct tl_header){.magic = TL_MAGIC};
        packet.barrier = 0;
        packet.target = NULL;
    }
}
