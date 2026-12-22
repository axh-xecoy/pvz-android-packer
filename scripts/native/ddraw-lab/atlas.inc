/* Optional Wine 10.10 experiment. Only the fixed-function TL sprite path. */
#define PAGE_SIDE 2048
#define WIDE_SIDE (PAGE_SIDE * 2)
#define PAGE_COUNT 4
#define BATCH_LIMIT 384
#define FREE_TILES 1024
#define TILE_BUCKETS 64
/* n: fit a single 32-byte TL batch in the native 4096-byte color path. */
#define STREAM_VERTICES 126
struct sprite_shelves
{
    UINT used, bottom;
    struct { UINT x, y, height; } row[128];
};

/* Leave room for the two border texels even on power-of-two textures.
 * Revisit earlier shelves, e.g. a small texture can use a 1024-wide row's tail. */
static BOOL sprite_pack(struct sprite_shelves *s, UINT width, UINT height, UINT *x, UINT *y)
{
    UINT i, best = s->used;
    if (!width || !height || width > WIDE_SIDE || height > WIDE_SIDE) return FALSE;
    for (i = 0; i < s->used; ++i)
    {
        if (s->row[i].height < height || s->row[i].x > WIDE_SIDE - width) continue;
        if (best == s->used || s->row[i].height < s->row[best].height ||
                (s->row[i].height == s->row[best].height && s->row[i].x > s->row[best].x))
            best = i;
    }
    if (best == s->used)
    {
        if (best == sizeof(s->row) / sizeof(s->row[0]) || s->bottom > WIDE_SIDE - height)
            return FALSE;
        s->row[best].y = s->bottom;
        s->row[best].height = height;
        s->bottom += height;
        ++s->used;
    }
    *x = s->row[best].x;
    *y = s->row[best].y;
    s->row[best].x += width;
    return TRUE;
}
#ifndef LAB_ATLAS_TEST
struct sprite_page
{
    struct wined3d_texture *texture;
    enum wined3d_format_id format;
    UINT next_y;
    struct { UINT x, y; } rows[33];
};
#endif

struct sprite_lab
{
#ifndef LAB_ATLAS_TEST
    struct sprite_page pages[PAGE_COUNT];
#endif
    /* Indices are one based. Holes are keyed by exact, unpadded dimensions.
     * A bounded pool avoids allocations in surface write/destruction paths. */
    struct sprite_hole {
        struct sprite_tile tile;
        UINT next;
    } holes[FREE_TILES];
    UINT buckets[TILE_BUCKETS], unused, allocated;
    struct wined3d_texture *binding;
    BOOL atlas_binding, wide, square, compact;
    struct sprite_shelves shelves;
    UINT lookups, misses, pressure, stable;
    BOOL full, cooling;
    UINT count, stride, fvf;
    BYTE vertices[BATCH_LIMIT * 32];
};

static struct d3d_device *queued;
static UINT atlas_serial;
static struct sprite_lab *active_atlas;

/* o: a menu can occupy most of the page before the next scene starts.
 * BeginScene has already drained the ordered queue under the Wine mutex.
 * Reuse the texture storage, but retire all old UVs, holes and negative hits.
 * A working set larger than the page must not trigger repeated rebuilds. */
static void sprite_begin(struct d3d_device *device)
{
    struct sprite_lab *b = device->sprites;
    UINT lookups, misses;
    if (!b || !b->compact) return;
    lookups = b->lookups;
    misses = b->misses;
    b->lookups = b->misses = 0;
    if (lab.batch != 15 || queued || b != active_atlas || lookups < 128)
    {
        b->pressure = b->stable = 0;
        return;
    }
    if (!b->full || misses < 32 || misses < lookups / 8)
    {
        b->pressure = 0;
        if (b->cooling && misses <= lookups / 64 && ++b->stable >= 60)
            b->cooling = FALSE;
        else if (misses > lookups / 64) b->stable = 0;
        return;
    }
    b->stable = 0;
    if (b->cooling || ++b->pressure < 3) return;
    b->cooling = TRUE;
    b->pressure = 0;
    b->full = FALSE;
    memset(&b->shelves, 0, sizeof(b->shelves));
    memset(b->buckets, 0, sizeof(b->buckets));
    b->unused = b->allocated = 0;
    if (!++atlas_serial) ++atlas_serial;
    ++lab.rebuilds;
}

static UINT sprite_bucket(UINT w, UINT h, UINT format)
{
    return (w * 31u + h * 17u + format) % TILE_BUCKETS;
}

/* A stale owner must never dereference or recycle a page from another device. */
void sprite_invalidate(struct ddraw_surface *s)
{
    struct sprite_lab *b = active_atlas;
    struct sprite_tile *t = &s->sprite_tile;
    UINT index, bucket;
    if (!s->sprite_stamp) return;
    if (b && s->sprite_stamp == atlas_serial && t->page &&
            (b->unused || b->allocated < FREE_TILES))
    {
        if ((index = b->unused)) b->unused = b->holes[index - 1].next;
        else index = ++b->allocated;
        bucket = sprite_bucket(t->w, t->h, t->format);
        b->holes[index - 1].tile = *t;
        b->holes[index - 1].next = b->buckets[bucket];
        b->buckets[bucket] = index;
    }
    s->sprite_stamp = 0;
    t->page = NULL;
}

static struct wined3d_texture *sprite_reclaim(struct sprite_lab *b, UINT w, UINT h, UINT format,
        UINT *left, UINT *top)
{
    UINT *link = &b->buckets[sprite_bucket(w, h, format)];
    while (*link)
    {
        UINT index = *link;
        struct sprite_hole *hole = &b->holes[index - 1];
        struct sprite_tile *t = &hole->tile;
        if (t->format == format && t->w == w && t->h == h)
        {
            *link = hole->next;
            hole->next = b->unused;
            b->unused = index;
            *left = t->x - 1;
            *top = t->y - 1;
            ++lab.reclaimed;
            return t->page;
        }
        link = &hole->next;
    }
    return NULL;
}

#ifndef LAB_ATLAS_TEST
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

/* Expand the already padded rows backwards, so the source and destination
 * share one allocation. Only the experimental wide layout changes format. */
static void sprite_bgra(BYTE *data, UINT count, UINT format)
{
    if (format == WINED3DFMT_B8G8R8A8_UNORM) return;
    while (count)
    {
        UINT v, b, g, r, a = 255;
        BYTE *dst = data + --count * 4;
        if (format == WINED3DFMT_B8G8R8X8_UNORM)
        {
            dst[3] = 255;
            continue;
        }
        v = data[count * 2] | ((UINT)data[count * 2 + 1] << 8);
        if (format == WINED3DFMT_B4G4R4A4_UNORM || format == WINED3DFMT_B4G4R4X4_UNORM)
        {
            b = (v & 15) * 17;
            g = ((v >> 4) & 15) * 17;
            r = ((v >> 8) & 15) * 17;
            if (format == WINED3DFMT_B4G4R4A4_UNORM) a = (v >> 12) * 17;
        }
        else
        {
            UINT green = format == WINED3DFMT_B5G6R5_UNORM ? 63 : 31;
            b = ((v & 31) * 255 + 15) / 31;
            g = (((v >> 5) & green) * 255 + green / 2) / green;
            r = (((v >> (green == 63 ? 11 : 10)) & 31) * 255 + 15) / 31;
            if (format == WINED3DFMT_B5G5R5A1_UNORM && !(v & 0x8000)) a = 0;
        }
        dst[0] = b;
        dst[1] = g;
        dst[2] = r;
        dst[3] = a;
    }
}

#ifndef LAB_ATLAS_TEST
static struct wined3d_texture *sprite_place(struct d3d_device *d, struct wined3d_resource_desc desc,
        UINT *left, UINT *top)
{
    UINT i, row = (desc.height + 1) / 32;
    const UINT padded_height = desc.height + 2, height = (row + 1) * 32, width = desc.width + 2;
    struct wined3d_texture *reused;
    const UINT side = d->sprites->wide ? WIDE_SIDE : PAGE_SIDE;
    const UINT rows = d->sprites->square ? WIDE_SIDE : PAGE_SIDE;
    const UINT pages = d->sprites->square ? 1 : d->sprites->wide ? PAGE_COUNT / 2 : PAGE_COUNT;
    if (row >= ARRAY_SIZE(d->sprites->pages[0].rows) || width > side) return NULL;
    if ((reused = sprite_reclaim(d->sprites, desc.width, desc.height, desc.format, left, top)))
    {
        /* A sampler change can recycle the previous draw's tile. Queue the
         * draw before submitting the texture update to the same context. */
        if (queued && queued->sprites->binding == reused) sprite_flush();
        return reused;
    }
    for (i = 0; i < pages; ++i)
    {
        struct sprite_page *p = &d->sprites->pages[i];
        if (!p->texture)
        {
            desc.width = side;
            desc.height = rows;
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
        if (d->sprites->compact)
        {
            if (sprite_pack(&d->sprites->shelves, width, padded_height, left, top)) return p->texture;
            d->sprites->full = TRUE;
            ++d->sprites->misses;
            return NULL;
        }
        if (!p->rows[row].x || p->rows[row].x + width > side)
        {
            if (p->next_y + height > rows) continue;
            p->rows[row].y = p->next_y;
            p->rows[row].x = 0;
            p->next_y += height;
        }
        *left = p->rows[row].x;
        *top = p->rows[row].y;
        p->rows[row].x += width;
        return p->texture;
    }
    return NULL;
}

static struct sprite_tile *sprite_lookup(struct d3d_device *d, struct wined3d_texture *tex)
{
    struct ddraw_surface *s = wined3d_texture_get_sub_resource_parent(tex, 0);
    const UINT *sampler = d->stateblock_state->sampler_states[0];
    UINT u = sampler[WINED3D_SAMP_ADDRESS_U], v = sampler[WINED3D_SAMP_ADDRESS_V];
    struct sprite_tile *tile;
    struct wined3d_texture *page;
    struct wined3d_resource_desc desc;
    struct wined3d_resource *src;
    struct wined3d_map_desc map;
    struct wined3d_box box;
    UINT x, y, pixel, pitch, bytes;
    BYTE *data;
    if (!s || s->dc || s->is_lost || s->palette || s->sub_resource_idx ||
            (s->surface_desc.dwFlags & (DDSD_LPSURFACE | DDSD_CKSRCBLT)) ||
            (s->surface_desc.ddsCaps.dwCaps & (DDSCAPS_3DDEVICE | DDSCAPS_MIPMAP | DDSCAPS_FLIP)) ||
            !(s->surface_desc.ddsCaps.dwCaps & DDSCAPS_TEXTURE))
    {
        ++lab.unsupported_surface;
        return NULL;
    }
    if ((u != WINED3D_TADDRESS_WRAP && u != WINED3D_TADDRESS_CLAMP) ||
            (v != WINED3D_TADDRESS_WRAP && v != WINED3D_TADDRESS_CLAMP) ||
            sampler[WINED3D_SAMP_MIN_FILTER] > WINED3D_TEXF_LINEAR ||
            sampler[WINED3D_SAMP_MAG_FILTER] > WINED3D_TEXF_LINEAR)
    {
        ++lab.unsupported_sampler;
        return NULL;
    }
    if (active_atlas != d->sprites)
    {
        active_atlas = d->sprites;
        if (!++atlas_serial) ++atlas_serial;
    }
    if (d->sprites->compact) ++d->sprites->lookups;
    tile = &s->sprite_tile;
    if (s->sprite_stamp == atlas_serial && tile->address == u * 16 + v)
    {
        if (!tile->page) ++lab.miss[tile->reason];
        if (!tile->page && tile->reason == 2 && d->sprites->full) ++d->sprites->misses;
        return tile->page ? tile : NULL;
    }

    /* Negative entries avoid repeating failed reads. A write invalidates the stamp. */
    sprite_invalidate(s);
    s->sprite_stamp = atlas_serial;
    tile->address = u * 16 + v;
    tile->page = NULL;
    tile->reason = 0;
    src = wined3d_texture_get_resource(ddraw_surface_get_default_texture(s, DDRAW_SURFACE_READ));
    wined3d_resource_get_desc(src, &desc);
    if (!desc.width || !desc.height || desc.width > (d->sprites->square ? 2048u : 512u) ||
            desc.height > (d->sprites->square ? 1024u : d->sprites->wide ? 512u : 510u) ||
            desc.width * desc.height > 1024u * 1024u ||
            desc.depth != 1 || desc.multisample_type || wined3d_texture_get_level_count(tex) != 1)
    {
        ++lab.miss[0];
        return NULL;
    }
    tile->reason = 1;
    switch (desc.format)
    {
        case WINED3DFMT_B8G8R8A8_UNORM:
        case WINED3DFMT_B8G8R8X8_UNORM: pixel = 4; break;
        case WINED3DFMT_B4G4R4X4_UNORM:
        case WINED3DFMT_B5G5R5X1_UNORM:
            if (!d->sprites->wide) { ++lab.miss[1]; return NULL; }
            pixel = 2;
            break;
        case WINED3DFMT_B4G4R4A4_UNORM:
        case WINED3DFMT_B5G5R5A1_UNORM:
        case WINED3DFMT_B5G6R5_UNORM: pixel = 2; break;
        default: ++lab.miss[1]; return NULL;
    }
    tile->reason = 2;
    pitch = (desc.width + 2) * (d->sprites->wide ? 4 : pixel);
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
    if (d->sprites->wide)
    {
        sprite_bgra(data, bytes / 4, desc.format);
        desc.format = WINED3DFMT_B8G8R8A8_UNORM;
    }
    if (!(page = sprite_place(d, desc, &x, &y)))
    {
        free(data);
        return NULL;
    }
    wined3d_box_set(&box, x, y, x + desc.width + 2, y + desc.height + 2, 0, 1);
    wined3d_device_context_update_sub_resource(d->immediate_context,
            wined3d_texture_get_resource(page), 0, &box, data, pitch, bytes, 0);
    free(data);
    tile->x = x + 1;
    tile->y = y + 1;
    tile->w = desc.width;
    tile->h = desc.height;
    tile->format = desc.format;
    tile->page = page;
    ++lab.copies;
    return tile;
}

void sprite_barrier(UINT *counter)
{
    if (!queued) return;
    ++*counter;
    sprite_flush();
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
    BOOL compact = lab.batch == 14 || lab.batch == 15;
    BOOL square = compact || lab.batch == 9 || lab.batch == 10;
    BOOL wide = square || lab.batch == 6 || lab.batch == 7;
    if (d->sprites && (d->sprites->wide != wide || d->sprites->square != square ||
            d->sprites->compact != compact))
    {
        sprite_flush();
        sprite_destroy(d);
    }
    if (!d->sprites && !(d->sprites = calloc(1, sizeof(*d->sprites)))) return FALSE;
    b = d->sprites;
    b->wide = wide;
    b->square = square;
    b->compact = compact;
    if (lab.batch >= 2)
    {
        for (i = 0; i < count; ++i)
        {
            float uv[2];
            memcpy(uv, vertices + (i + 1) * stride - 8, 8);
            if (!(uv[0] >= 0 && uv[0] <= 1 && uv[1] >= 0 && uv[1] <= 1)) break;
        }
        if (i != count) ++lab.outside;
        else if ((tile = sprite_lookup(d, tex)))
        {
            tex = tile->page;
            ++lab.atlas;
        }
    }
    if (queued && (queued != d || b->binding != tex || b->fvf != fvf ||
            b->stride != stride || b->count + n > (compact ? STREAM_VERTICES : BATCH_LIMIT) ||
            (compact && fvf == 0x1c4 && memcmp(b->vertices + 16, vertices + 16, 8))))
    {
        if (queued == d && b->binding != tex)
        {
            if (b->atlas_binding && tile) ++lab.page_change;
            else ++lab.raw_change;
        }
        else ++lab.layout_change;
        sprite_flush();
    }
    if (!queued)
    {
        queued = d;
        wined3d_texture_incref(tex);
        b->binding = tex;
        b->atlas_binding = !!tile;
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
            uv[0] = (uv[0] * tile->w + tile->x) / (b->wide ? WIDE_SIDE : PAGE_SIDE);
            uv[1] = (uv[1] * tile->h + tile->y) / (b->square ? WIDE_SIDE : PAGE_SIDE);
            memcpy(out + stride - 8, uv, 8);
        }
    }
    ++lab.accepted;
    if (lab.batch == 3) sprite_flush();
    return TRUE;
}
