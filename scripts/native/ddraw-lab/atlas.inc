/* Optional Wine 10.10 experiment. Only the fixed-function TL sprite path. */
#define PAGE_SIDE 2048
#define PAGE_COUNT 4
#define BATCH_LIMIT 384
#ifndef LAB_ATLAS_TEST
struct sprite_page
{
    struct wined3d_texture *texture;
    enum wined3d_format_id format;
    UINT next_y;
    struct { UINT x, y; } rows[16];
};
#endif

struct sprite_lab
{
#ifndef LAB_ATLAS_TEST
    struct sprite_page pages[PAGE_COUNT];
#endif
    struct wined3d_texture *binding;
    UINT count, stride, fvf;
    BYTE vertices[BATCH_LIMIT * 32];
};

static struct d3d_device *queued;
#ifndef LAB_ATLAS_TEST
static UINT atlas_serial;
static struct sprite_lab *active_atlas;

static void sprite_destroy(struct d3d_device *device)
{
    struct sprite_lab *b = device->sprites;
    UINT i;
    if (!b) return;
    if (queued == device) queued = NULL;
    if (active_atlas == b) active_atlas = NULL;
    if (b->binding) wined3d_texture_decref(b->binding);
    for (i = 0; i < PAGE_COUNT; ++i)
        if (b->pages[i].texture) wined3d_texture_decref(b->pages[i].texture);
    free(b);
    device->sprites = NULL;
}
#endif

static UINT pad_index(UINT i, UINT length, BOOL wrap)
{
    if (!i) return wrap ? length - 1 : 0;
    if (i > length) return wrap ? 0 : length - 1;
    return i - 1;
}

static void pad_image(BYTE *dst, const BYTE *src, UINT pitch, UINT w, UINT h, UINT pixel,
        BOOL wrap_u, BOOL wrap_v)
{
    UINT i;
    for (i = 0; i < h + 2; ++i)
    {
        const BYTE *line = src + pad_index(i, h, wrap_v) * pitch;
        memcpy(dst, line + pad_index(0, w, wrap_u) * pixel, pixel);
        memcpy(dst + pixel, line, w * pixel);
        memcpy(dst + (w + 1) * pixel, line + pad_index(w + 1, w, wrap_u) * pixel, pixel);
        dst += (w + 2) * pixel;
    }
}

#ifndef LAB_ATLAS_TEST
static struct sprite_page *sprite_place(struct d3d_device *d, struct wined3d_resource_desc desc,
        UINT *left, UINT *top)
{
    UINT i, row = (desc.height + 1) / 32;
    const UINT height = (row + 1) * 32, width = desc.width + 2;
    if (row >= 16 || width > PAGE_SIDE) return NULL;
    for (i = 0; i < PAGE_COUNT; ++i)
    {
        struct sprite_page *p = &d->sprites->pages[i];
        if (!p->texture)
        {
            desc.width = desc.height = PAGE_SIDE;
            desc.usage = desc.size = 0;
            desc.access = WINED3D_RESOURCE_ACCESS_GPU;
            desc.bind_flags = WINED3D_BIND_SHADER_RESOURCE;
            if (FAILED(wined3d_texture_create(d->wined3d_device, &desc, 1, 1, 0,
                    NULL, NULL, &ddraw_null_wined3d_parent_ops, &p->texture)))
                return NULL;
            p->format = desc.format;
            ++lab.pages;
        }
        if (p->format != desc.format) continue;
        if (!p->rows[row].x || p->rows[row].x + width > PAGE_SIDE)
        {
            if (p->next_y + height > PAGE_SIDE) continue;
            p->rows[row].y = p->next_y;
            p->rows[row].x = 0;
            p->next_y += height;
        }
        *left = p->rows[row].x;
        *top = p->rows[row].y;
        p->rows[row].x += width;
        return p;
    }
    return NULL;
}

static struct sprite_tile *sprite_lookup(struct d3d_device *d, struct wined3d_texture *tex)
{
    struct ddraw_surface *s = wined3d_texture_get_sub_resource_parent(tex, 0);
    const UINT *sampler = d->stateblock_state->sampler_states[0];
    UINT u = sampler[WINED3D_SAMP_ADDRESS_U], v = sampler[WINED3D_SAMP_ADDRESS_V];
    struct sprite_tile *tile;
    struct sprite_page *page;
    struct wined3d_resource_desc desc;
    struct wined3d_resource *src;
    struct wined3d_map_desc map;
    struct wined3d_box box;
    UINT x, y, pixel, pitch, bytes;
    BYTE *data;
    if (!s || s->dc || s->is_lost || s->palette || s->sub_resource_idx ||
            (s->surface_desc.dwFlags & (DDSD_LPSURFACE | DDSD_CKSRCBLT)) ||
            (s->surface_desc.ddsCaps.dwCaps & (DDSCAPS_3DDEVICE | DDSCAPS_MIPMAP | DDSCAPS_FLIP)) ||
            !(s->surface_desc.ddsCaps.dwCaps & DDSCAPS_TEXTURE) ||
            (u != WINED3D_TADDRESS_WRAP && u != WINED3D_TADDRESS_CLAMP) ||
            (v != WINED3D_TADDRESS_WRAP && v != WINED3D_TADDRESS_CLAMP) ||
            sampler[WINED3D_SAMP_MIN_FILTER] > WINED3D_TEXF_LINEAR ||
            sampler[WINED3D_SAMP_MAG_FILTER] > WINED3D_TEXF_LINEAR)
        return NULL;
    if (active_atlas != d->sprites)
    {
        active_atlas = d->sprites;
        ++atlas_serial;
    }
    tile = &s->sprite_tile;
    if (s->sprite_stamp == atlas_serial && tile->address == u * 16 + v)
        return tile->page ? tile : NULL;

    /* Negative entries avoid repeating failed reads. A write invalidates the stamp. */
    s->sprite_stamp = atlas_serial;
    tile->address = u * 16 + v;
    tile->page = NULL;
    src = wined3d_texture_get_resource(ddraw_surface_get_default_texture(s, DDRAW_SURFACE_READ));
    wined3d_resource_get_desc(src, &desc);
    if (!desc.width || !desc.height || desc.width > 512 || desc.height > 510 ||
            desc.depth != 1 || desc.multisample_type || wined3d_texture_get_level_count(tex) != 1)
        return NULL;
    switch (desc.format)
    {
        case WINED3DFMT_B8G8R8A8_UNORM:
        case WINED3DFMT_B8G8R8X8_UNORM: pixel = 4; break;
        case WINED3DFMT_B4G4R4A4_UNORM:
        case WINED3DFMT_B5G5R5A1_UNORM:
        case WINED3DFMT_B5G6R5_UNORM: pixel = 2; break;
        default: return NULL;
    }
    if (!(page = sprite_place(d, desc, &x, &y))) return NULL;
    pitch = (desc.width + 2) * pixel;
    bytes = pitch * (desc.height + 2);
    if (!(data = malloc(bytes))) return NULL;
    if (FAILED(wined3d_resource_map(src, 0, &map, NULL, WINED3D_MAP_READ)))
    {
        free(data);
        ++lab.map_fail;
        return NULL;
    }
    if (!map.data || map.row_pitch < desc.width * pixel)
    {
        wined3d_resource_unmap(src, 0);
        free(data);
        return NULL;
    }
    pad_image(data, map.data, map.row_pitch, desc.width, desc.height, pixel,
            u == WINED3D_TADDRESS_WRAP, v == WINED3D_TADDRESS_WRAP);
    wined3d_resource_unmap(src, 0);
    wined3d_box_set(&box, x, y, x + desc.width + 2, y + desc.height + 2, 0, 1);
    wined3d_device_context_update_sub_resource(d->immediate_context,
            wined3d_texture_get_resource(page->texture), 0, &box, data, pitch, bytes, 0);
    free(data);
    tile->x = x + 1;
    tile->y = y + 1;
    tile->w = desc.width;
    tile->h = desc.height;
    tile->page = page->texture;
    ++lab.copies;
    return tile;
}

void sprite_flush(void)
{
    struct d3d_device *d = queued;
    struct sprite_lab *b;
    struct wined3d_texture *old, *binding;
    UINT pos, count;
    if (!d) return;
    queued = NULL;
    b = d->sprites;
    binding = b->binding;
    count = b->count;
    b->count = 0;
    b->binding = NULL;
    old = d->stateblock_state->textures[0];
    if (old != binding)
    {
        if (old) wined3d_texture_incref(old);
        wined3d_stateblock_set_texture(d->state, 0, binding);
    }
    if (SUCCEEDED(lab_submit(d, D3DPT_TRIANGLELIST, b->fvf, b->vertices,
            count * b->stride, b->stride, &pos)))
    {
        d3d_device_apply_state(d, FALSE);
        wined3d_device_context_draw(d->immediate_context, pos / b->stride, count, 0, 0);
        ++lab.batches;
    }
    else ++lab.errors;
    if (old != binding)
    {
        wined3d_stateblock_set_texture(d->state, 0, old);
        if (old) wined3d_texture_decref(old);
    }
    wined3d_texture_decref(binding);
}
#endif

static BOOL sprite_queue(struct d3d_device *d, D3DPRIMITIVETYPE type, DWORD fvf, const BYTE *vertices,
        UINT count, UINT stride)
{
    const struct wined3d_stateblock_state *state = d->stateblock_state;
    struct wined3d_texture *tex = state->textures[0];
    struct sprite_tile *tile = NULL;
    struct sprite_lab *b;
    UINT i, n = type == D3DPT_TRIANGLELIST ? count : 6;
    static const UINT strip[] = {0, 1, 2, 2, 1, 3}, fan[] = {0, 1, 2, 0, 2, 3};

    ++lab.offered;
    lab.fvf = fvf;
    lab.type = type;
    if (d->version != 7 || !lab_check_state(d) || !tex || !vertices ||
            state->textures[1] || state->texture_states[0][WINED3D_TSS_TEXCOORD_INDEX] ||
            state->texture_states[0][WINED3D_TSS_TEXTURE_TRANSFORM_FLAGS] ||
            state->rs[WINED3D_RS_WRAP0] ||
            (fvf != 0x144 && fvf != 0x1c4 && fvf != 0x104) ||
            stride < 24 || stride > 32 ||
            !(type == D3DPT_TRIANGLELIST ? (count == 3 || count == 6) :
            ((type == D3DPT_TRIANGLESTRIP || type == D3DPT_TRIANGLEFAN) && count == 4)))
        return FALSE;
    /* Keep tinted vertices on Wine's original submission path. The large
     * batches can otherwise change the BGRA conversion of vertex colors. */
    for (i = 0; i < count; ++i)
    {
        const BYTE *v = vertices + i * stride;
        if ((fvf & 0x40) && v[16] != v[18]) return FALSE;
        if ((fvf & 0x80) && v[20] != v[22]) return FALSE;
    }
    if (!d->sprites && !(d->sprites = calloc(1, sizeof(*d->sprites)))) return FALSE;
    b = d->sprites;
    if (lab.batch >= 2)
    {
        for (i = 0; i < count; ++i)
        {
            float uv[2];
            memcpy(uv, vertices + (i + 1) * stride - 8, 8);
            if (!(uv[0] >= 0 && uv[0] <= 1 && uv[1] >= 0 && uv[1] <= 1)) break;
        }
        if (i == count && (tile = sprite_lookup(d, tex)))
        {
            tex = tile->page;
            ++lab.atlas;
        }
    }
    if (queued && (queued != d || b->binding != tex || b->fvf != fvf ||
            b->count + n > BATCH_LIMIT)) sprite_flush();
    if (!queued)
    {
        queued = d;
        wined3d_texture_incref(tex);
        b->binding = tex;
        b->fvf = fvf;
        b->stride = stride;
    }
    for (i = 0; i < n; ++i)
    {
        UINT idx = type == D3DPT_TRIANGLESTRIP ? strip[i] : type == D3DPT_TRIANGLEFAN ? fan[i] : i;
        BYTE *out = b->vertices + b->count++ * stride;
        memcpy(out, vertices + idx * stride, stride);
        if (tile)
        {
            float uv[2];
            memcpy(uv, out + stride - 8, 8);
            uv[0] = (uv[0] * tile->w + tile->x) / PAGE_SIDE;
            uv[1] = (uv[1] * tile->h + tile->y) / PAGE_SIDE;
            memcpy(out + stride - 8, uv, 8);
        }
    }
    ++lab.accepted;
    if (lab.batch == 3) sprite_flush();
    return TRUE;
}
