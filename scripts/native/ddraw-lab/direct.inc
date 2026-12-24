/* Opt-in diagnostic only. One ordered D3D7 scene, one worker, private mapping.
 * Wine owns the first draw (also preserves the window orientation signal).
 * Keep a replayable prefix until the ARM64 renderer returns a complete frame. */
static struct d3d_device *direct_device;
static UINT held;
static UINT retry_delay, retry_skip;
#include "direct_cache.inc"

/* Replaying a long prefix costs more than the atlas control. Back off
 * for a few scenes if a persistent overlay keeps breaking the packet. */
static void direct_miss(void)
{
    if (live_mode < 4) return;
    if (retry_delay < 8) retry_delay = retry_delay ? retry_delay * 2 : 1;
    retry_skip = retry_delay;
}

/* Let Wine apply the setter as usual. Force the next captured draw to
 * read the new state, even on a texture cache hit. */
static BOOL direct_blend_boundary(struct d3d_device *d, D3DRENDERSTATETYPE state, DWORD value)
{
#ifdef PVZ_SCENE_H
    if (state == D3DRENDERSTATE_DESTBLEND && direct_device == d &&
            direct_owner == GetCurrentThreadId() && lab_check_state(d) &&
            (value == D3DBLEND_ONE || value == D3DBLEND_INVSRCALPHA))
    {
        const unsigned int *r = d->stateblock_state->rs;
        if (r[WINED3D_RS_ALPHABLENDENABLE] == 1 && r[WINED3D_RS_SRCBLEND] == D3DBLEND_SRCALPHA &&
                (r[WINED3D_RS_DESTBLEND] == D3DBLEND_ONE || r[WINED3D_RS_DESTBLEND] == D3DBLEND_INVSRCALPHA))
        {
            ++packet.barrier;
            return TRUE;
        }
    }
#endif
    return FALSE;
}

/* A rejected scene must replay each run with its own blend factor, then
 * restore the state in effect at the point of rejection. */
static void direct_replay_state(struct d3d_device *d, const struct tl_state *s)
{
#ifdef PVZ_SCENE_H
    if (d->stateblock_state->rs[WINED3D_RS_DESTBLEND] != s->dst)
        wined3d_stateblock_set_render_state(d->state, WINED3D_RS_DESTBLEND, s->dst);
#endif
    wined3d_stateblock_set_sampler_state(d->state, 0, WINED3D_SAMP_ADDRESS_U, s->addr_u);
    wined3d_stateblock_set_sampler_state(d->state, 0, WINED3D_SAMP_ADDRESS_V, s->addr_v);
    wined3d_stateblock_set_sampler_state(d->state, 0, WINED3D_SAMP_MAG_FILTER, s->mag);
    wined3d_stateblock_set_sampler_state(d->state, 0, WINED3D_SAMP_MIN_FILTER, s->minify);
    wined3d_stateblock_set_sampler_state(d->state, 0, WINED3D_SAMP_MIP_FILTER, s->mip);
}

static void direct_replay(struct d3d_device *d)
{
    const unsigned int *a = d->stateblock_state->sampler_states[0];
    struct tl_state saved = {.dst=d->stateblock_state->rs[WINED3D_RS_DESTBLEND],
            .addr_u=a[WINED3D_SAMP_ADDRESS_U], .addr_v=a[WINED3D_SAMP_ADDRESS_V],
            .mag=a[WINED3D_SAMP_MAG_FILTER], .minify=a[WINED3D_SAMP_MIN_FILTER], .mip=a[WINED3D_SAMP_MIP_FILTER]};
    struct wined3d_texture *old = d->stateblock_state->textures[0];
    UINT i, base = 0, state = UINT32_MAX;
    if (old) wined3d_texture_incref(old);
    for (i = 0; i < packet.head.draws; ++i)
    {
        const struct tl_draw *r = &packet.draws[i];
        if (i)
        {
            UINT pos;
            if (state != r->state)
            {
                state = r->state;
                direct_replay_state(d, &packet.states[state]);
            }
            wined3d_stateblock_set_texture(d->state, 0, packet.ids[r->texture-1]);
            if (SUCCEEDED(lab_submit(d, r->primitive, r->fvf, packet.vertices + base,
                    r->count * 32, 32, &pos)))
            {
                d3d_device_apply_state(d, FALSE);
                wined3d_device_context_draw(d->immediate_context, pos / 32, r->count, 0, 0);
            }
            else ++lab.errors;
        }
        base += r->count;
    }
    direct_replay_state(d, &saved);
    wined3d_stateblock_set_texture(d->state, 0, old);
    if (old) wined3d_texture_decref(old);
}

static void direct_release(BOOL replay)
{
    struct d3d_device *d = direct_device;
    direct_device = NULL;
    if (replay && packet.head.draws > 1) direct_replay(d);
    while (held) wined3d_texture_decref(packet.ids[--held]);
}

static void direct_abort(void)
{
    if (!direct_device) return;
    if (packet.head.draws) { ++lab.aborted; direct_miss(); }
    writing = FALSE;
    InterlockedExchange((LONG *)&mailbox->status, REQUEST);
    direct_release(TRUE);
}

static void direct_end(struct d3d_device *d);

/* Only a same-device untextured draw may split the supported prefix.
 * Other barriers still replay the prefix before the triggering call.
 * Never submit failed captures or restart capture mid-scene. */
static void direct_boundary(UINT reason)
{
    if (!direct_device) return;
    lab.reason = reason;
    lab.boundary = packet.head.draws;
    if (reason == 5 && live_mode == 8 && writing && packet.head.draws > 1 && !packet.head.errors &&
            packet.target == direct_device->target && direct_owner == GetCurrentThreadId() &&
            !direct_device->recording && direct_device->state == direct_device->update_state)
    {
        UINT done = lab.returned;
        direct_end(direct_device);
        if (lab.returned != done) ++lab.partial;
    }
    else direct_abort();
}

/* A write to a different, unreferenced texture cannot affect the prefix.
 * The normal write path still invalidates its residency generation. */
void direct_surface_barrier(struct ddraw_surface *s)
{
    UINT i;
    if (direct_device && s && s != direct_device->target && !s->draw_texture &&
            !s->sub_resource_idx && (s->surface_desc.ddsCaps.dwCaps & DDSCAPS_TEXTURE) &&
            !(s->surface_desc.ddsCaps.dwCaps & (DDSCAPS_3DDEVICE | DDSCAPS_FLIP | DDSCAPS_MIPMAP)))
    {
        for (i = 0; i < held && packet.ids[i] != s->wined3d_texture; ++i) {}
        if (i == held) return;
    }
    sprite_barrier(&lab.surface_break);
}

static void direct_begin(struct d3d_device *d)
{
    struct ddraw_surface *s = d->target;
    if (live_mode < 4) retry_delay = retry_skip = 0;
    if (retry_skip) { --retry_skip; return; }
    if (live_mode < 3 || !s || s->draw_texture || s->sub_resource_idx || s->dc ||
#ifdef PVZ_SCENE_H
            !scene_canvas(s->surface_desc.dwWidth, s->surface_desc.dwHeight) ||
#else
            s->surface_desc.dwWidth != 1080 || s->surface_desc.dwHeight != 600 ||
#endif
            s->surface_desc.ddpfPixelFormat.dwRGBBitCount != 32 ||
            s->surface_desc.ddpfPixelFormat.dwRBitMask != 0xff0000 ||
            s->surface_desc.ddpfPixelFormat.dwGBitMask != 0xff00 ||
            s->surface_desc.ddpfPixelFormat.dwBBitMask != 0xff) return;
    live_flip();
    if (!writing) return;
    packet.head = (struct tl_header){.magic = TL_MAGIC};
    packet.barrier = 0;
    packet.target = NULL;
    direct_owner = GetCurrentThreadId();
    direct_device = d;
}

static BOOL direct_draw(struct d3d_device *d, UINT type, DWORD fvf, const BYTE *src,
        UINT count, UINT stride)
{
    if (!direct_device) return FALSE;
    if (d != direct_device || fvf != 0x1c4 || stride != 32 || !d->stateblock_state->textures[0] ||
            d->recording || !d->hardware_device || d->state != d->update_state ||
            d->stateblock_state->rs[WINED3D_RS_WRAP0] ||
            d->stateblock_state->texture_states[0][WINED3D_TSS_TEXCOORD_INDEX])
    {
        direct_boundary(d == direct_device && !d->stateblock_state->textures[0] ? 5 : 6);
        return FALSE;
    }
    if (live_mode >= 6 && direct_cached(d, type, src, count)) return TRUE;
    capture_draw(d, type, fvf, src, count, stride);
    if (packet.head.errors)
    {
        lab.reason = 10 + mailbox->error;
        lab.boundary = packet.head.draws;
        direct_abort();
        return FALSE;
    }
    while (held < packet.head.textures)
    {
        if (live_mode >= 6)
        {
            first_use[held] = packet.head.draws - 1;
            bound_surface[held] = wined3d_texture_get_sub_resource_parent(packet.ids[held], 0);
        }
        wined3d_texture_incref(packet.ids[held++]);
    }
    return packet.head.draws > 1;
}

/* Ordered, zero-area draw on Wine's actual target. Gladio consumes the scene
 * only at this marker and only if its sequence matches the published slot. */
static void direct_marker(struct d3d_device *d)
{
    struct tl_vertex vertices[9];
    UINT i, pos;
    for (i = 0; i < 9; ++i)
        vertices[i] = (struct tl_vertex){1,1,0,1,0x7da3b517,sequence,0.375f,0.625f};
    if (SUCCEEDED(lab_submit(d, D3DPT_TRIANGLELIST, 0x1c4, vertices, sizeof(vertices), 32, &pos)))
    {
        d3d_device_apply_state(d, FALSE);
        wined3d_device_context_draw(d->immediate_context, pos / 32, 9, 0, 0);
        wined3d_device_context_flush(d->immediate_context);
    }
}

static void direct_end(struct d3d_device *d)
{
    LONG status;
    DWORD start;
    if (!direct_device) return;
    if (d != direct_device || packet.head.draws < 2 || packet.target != d->target)
    {
        direct_abort();
        return;
    }
    start = GetTickCount();
    live_publish();
    if (live_mode >= 4) direct_marker(d);
    do
    {
        status = InterlockedCompareExchange((LONG *)&mailbox->status, PUBLISHED, PUBLISHED);
        if (status != PUBLISHED && status != RENDERING) break;
        Sleep(1);
    } while (GetTickCount() - start < 250);
    if (live_mode >= 4 && (status == PUBLISHED || status == RENDERING))
        status = InterlockedCompareExchange((LONG *)&mailbox->status, REJECTED, PUBLISHED);
    lab.wait_ms += GetTickCount() - start;
    if (live_mode >= 4 && status == RETURNED && mailbox->seq == sequence)
    {
        retry_delay = retry_skip = 0;
        ++lab.returned;
        direct_release(FALSE);
    }
    else if (live_mode == 3 && status == RETURNED && mailbox->seq == sequence)
    {
        struct wined3d_resource *dst = wined3d_texture_get_resource(
                ddraw_surface_get_draw_texture(d->target, DDRAW_SURFACE_WRITE));
        wined3d_device_context_update_sub_resource(d->immediate_context, dst, 0, NULL,
                mailbox->bgra, 1080*4, 1080*600*4, 0);
        ++lab.returned;
        direct_release(FALSE);
    }
    else
    {
        ++lab.rejected;
        direct_miss();
        direct_release(TRUE);
    }
    if (status == RETURNED || status == REJECTED)
        InterlockedExchange((LONG *)&mailbox->status, live_mode >= 4 ? REQUEST : IDLE);
    else
    {
        /* Never recycle storage which a timed-out worker may still own. */
        live_close();
    }
}
