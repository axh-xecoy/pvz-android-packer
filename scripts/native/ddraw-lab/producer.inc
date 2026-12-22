/* Wine 10.10 companion. Called under wined3d_mutex. The original frame still
 * renders. Never wait for the observer or pass guest pointers across processes. */
#include "live.h"
static void pad_image(BYTE *, const BYTE *, UINT, UINT, UINT, UINT, BOOL, BOOL);
static void sprite_bgra(BYTE *, UINT, UINT);
UINT live_mode;
static struct live_slot *mailbox;
static BOOL writing;
static UINT serial, last_stamp[MAX_TEXTURES+1], skipped, sequence;

void live_close(void)
{
    if (mailbox) UnmapViewOfFile(mailbox);
    mailbox = NULL;
    writing = FALSE;
}

static BOOL live_attach(void)
{
    HANDLE file, section;
    if (mailbox) return TRUE;
    file = CreateFileA("C:\\tl-match.bin", GENERIC_WRITE | GENERIC_READ,
            FILE_SHARE_WRITE | FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, NULL);
    if (file == INVALID_HANDLE_VALUE) return FALSE;
    section = GetFileSize(file, NULL) == sizeof(*mailbox)
            ? CreateFileMappingA(file, NULL, PAGE_READWRITE, 0, sizeof(*mailbox), NULL) : NULL;
    CloseHandle(file);
    if (!section) return FALSE;
    mailbox = MapViewOfFile(section, FILE_MAP_WRITE, 0, 0, sizeof(*mailbox));
    CloseHandle(section);
    if (mailbox && mailbox->magic != LIVE_MAGIC) live_close();
    memset(last_stamp, 0, sizeof(last_stamp));
    return !!mailbox;
}

static BOOL live_texture(struct wined3d_texture *tex, UINT id,
        const struct wined3d_resource_desc *desc, const unsigned int *a)
{
    struct ddraw_surface *s = wined3d_texture_get_sub_resource_parent(tex, 0);
    struct live_entry *e = &mailbox->entries[id];
    struct wined3d_resource *res;
    struct wined3d_map_desc map;
    UINT pixel, bytes, w = desc->width, h = desc->height;
    BYTE *dest;
    BOOL valid;
    if (!s || s->dc || s->is_lost || s->palette || s->sub_resource_idx || s->draw_texture ||
            (s->surface_desc.dwFlags & (DDSD_LPSURFACE | DDSD_CKSRCBLT)) ||
            !(s->surface_desc.ddsCaps.dwCaps & DDSCAPS_TEXTURE) || !w || !h ||
            w > 2046 || h > 2046 || desc->depth != 1 || desc->multisample_type ||
            wined3d_texture_get_level_count(tex) != 1) {
        mailbox->error = 2;
        return FALSE;
    }
    if (!s->live_stamp) {
        if (serial == UINT32_MAX) return FALSE;
        s->live_stamp = ++serial;
    }
    /* Never render two generations of one local ID from one version. */
    if (e->stamp) return e->stamp == s->live_stamp;
    e->stamp = s->live_stamp;
    if (!mailbox->reset) {
        UINT prev;
        if (last_stamp[id] == e->stamp) return TRUE;
        for (prev = 1; prev <= MAX_TEXTURES; ++prev)
            if (last_stamp[prev] == e->stamp) return TRUE;
    }
    switch (desc->format) {
        case WINED3DFMT_B8G8R8A8_UNORM:
        case WINED3DFMT_B8G8R8X8_UNORM: pixel = 4; break;
        case WINED3DFMT_B4G4R4X4_UNORM:
        case WINED3DFMT_B5G5R5X1_UNORM:
        case WINED3DFMT_B4G4R4A4_UNORM:
        case WINED3DFMT_B5G5R5A1_UNORM:
        case WINED3DFMT_B5G6R5_UNORM: pixel = 2; break;
        default: mailbox->error = 3; return FALSE;
    }
    bytes = (w+2)*(h+2)*4;
    if (bytes > LIVE_TEXTURE_BYTES - mailbox->used) return FALSE;
    dest = mailbox->updates + mailbox->used;
    res = wined3d_texture_get_resource(ddraw_surface_get_default_texture(s, DDRAW_SURFACE_READ));
    if (FAILED(wined3d_resource_map(res, 0, &map, NULL, WINED3D_MAP_READ))) {
        mailbox->error = 4;
        return FALSE;
    }
    valid = map.data && map.row_pitch >= w*pixel;
    if (valid) pad_image(dest, map.data, map.row_pitch, w, h, pixel,
            a[WINED3D_SAMP_ADDRESS_U] == WINED3D_TADDRESS_WRAP,
            a[WINED3D_SAMP_ADDRESS_V] == WINED3D_TADDRESS_WRAP);
    if (FAILED(wined3d_resource_unmap(res, 0)) || !valid) return FALSE;
    sprite_bgra(dest, bytes/4, desc->format);
    e->bytes = bytes;
    mailbox->used += bytes;
    return TRUE;
}

void live_reference(struct ddraw_surface *s, const RECT *r, DWORD flags)
{
    struct wined3d_resource *res;
    struct wined3d_map_desc map;
    UINT y;
    if (!writing || packet.target != s || r || !(flags & DDLOCK_READONLY) ||
            packet.head.width != 1080 || packet.head.height != 600 ||
            s->surface_desc.ddpfPixelFormat.dwRGBBitCount != 32 || s->sub_resource_idx) return;
    res = wined3d_texture_get_resource(ddraw_surface_get_default_texture(s, DDRAW_SURFACE_READ));
    if (FAILED(wined3d_resource_map(res, 0, &map, NULL, WINED3D_MAP_READ))) return;
    if (map.data && map.row_pitch >= 1080*4) {
        for (y = 0; y < 600; ++y)
            memcpy(mailbox->bgra + y*1080*4, (BYTE *)map.data + y*map.row_pitch, 1080*4);
        mailbox->ref = packet.head.draws;
    }
    if (FAILED(wined3d_resource_unmap(res, 0))) mailbox->ref = 0;
}

static void live_publish(void)
{
    struct live_slot *p = mailbox;
    if (writing) {
        struct tl_header *h = &packet.head;
        BYTE *out = p->commands;
        UINT i;
        if (!p->error && (h->errors || !h->draws)) p->error = 1;
        if (p->ref != h->draws) p->ref = 0;
        memcpy(out, h, sizeof(*h)); out += sizeof(*h);
        memcpy(out, packet.states, h->states*sizeof(*packet.states)); out += h->states*sizeof(*packet.states);
        memcpy(out, packet.draws, h->draws*sizeof(*packet.draws)); out += h->draws*sizeof(*packet.draws);
        memcpy(out, packet.vertices, h->vertices*sizeof(*packet.vertices)); out += h->vertices*sizeof(*packet.vertices);
        p->length = out - p->commands;
        for (i = 1; i <= MAX_TEXTURES; ++i)
            last_stamp[i] = p->error ? 0 : p->entries[i].stamp;
        writing = FALSE;
        InterlockedExchange((LONG *)&p->status, PUBLISHED);
    }
}

static void live_flip(void)
{
    struct live_slot *p;
    live_publish();
    if (!live_mode) { live_close(); return; }
    if (!live_attach()) return;
    p = mailbox;
    if (InterlockedCompareExchange((LONG *)&p->status, WRITING, REQUEST) != REQUEST) {
        ++skipped;
        return;
    }
    p->seq = ++sequence;
    p->skipped = skipped;
    p->used = p->error = p->ref = p->length = skipped = 0;
    memset(p->entries, 0, sizeof(p->entries));
    writing = TRUE;
}
