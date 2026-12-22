static DWORD direct_owner;
static struct ddraw_surface *bound_surface[MAX_TEXTURES];
static UINT first_use[MAX_TEXTURES];

/* The four states below have no extra setter side effects in Wine 10.10.
 * Leave shared, recording, foreign-thread and changed-state calls alone. */
static BOOL direct_unchanged(struct d3d_device *d, D3DRENDERSTATETYPE state, DWORD value)
{
    if (live_mode < 7 || direct_owner != GetCurrentThreadId() || direct_device != d ||
            (d->ddraw->cooperative_level & DDSCL_MULTITHREADED) || !lab_check_state(d) ||
            (state != D3DRENDERSTATE_SRCBLEND && state != D3DRENDERSTATE_DESTBLEND &&
             state != D3DRENDERSTATE_ALPHABLENDENABLE && state != D3DRENDERSTATE_ZENABLE) ||
            d->stateblock_state->rs[wined3d_render_state_from_ddraw(state)] != value) return FALSE;
    ++lab.noop;
    return TRUE;
}

/* A held texture cannot be recycled. All nontrivial state setters either
 * terminate direct capture or increment packet.barrier. Reuse the last
 * state only within one barrier, and dimensions only for the same surface
 * generation. Layout and vertex validation still run on the ARM64 side. */
static BOOL direct_cached(struct d3d_device *d, UINT type, const BYTE *src, UINT count)
{
    struct tl_header *h = &packet.head;
    struct wined3d_texture *tex = d->stateblock_state->textures[0];
    UINT id = packet.hint[((UINT_PTR)tex >> 5) & 2047];
    const struct tl_draw *first, *last;
    struct ddraw_surface *s;
    if (!h->draws || !count || !src || h->draws >= MAX_DRAWS || count > MAX_VERTICES - h->vertices ||
            packet.target != d->target || id >= held || packet.ids[id] != tex) return FALSE;
    last = &packet.draws[h->draws-1];
    if (last->barrier != packet.barrier) return FALSE;
    s = bound_surface[id];
    if (!s || !s->live_stamp || s->live_stamp != mailbox->entries[id+1].stamp ||
            s->dc || s->is_lost || s->palette || s->draw_texture || s->wined3d_texture != tex)
        return FALSE;
    first = &packet.draws[first_use[id]];
    packet.draws[h->draws++] = (struct tl_draw){type, 0x1c4, count, id+1, first->width,
            first->height, last->state, packet.barrier};
    memcpy(packet.vertices+h->vertices, src, count*sizeof(*packet.vertices));
    h->vertices += count;
    ++lab.cached;
    return TRUE;
}
