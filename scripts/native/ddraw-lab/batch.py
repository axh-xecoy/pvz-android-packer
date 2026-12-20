"""Extend the lab source edits with the optional ordered sprite batcher."""
from pathlib import Path


def add_batch(root, edits, replace):
    def sub(file, old, new):
        replace(file, old, new)

    def before(file, marker, text):
        sub(file, marker, text + marker)

    before("ddraw_private.h", "struct ddraw_surface\n{", """struct sprite_tile
{
    struct wined3d_texture *page;
    UINT x, y, w, h, address;
};
void sprite_flush(void);
""")
    before("ddraw_private.h", "    HDC dc;\n};", """    struct sprite_tile sprite_tile;
    UINT sprite_stamp;
""")
    before("ddraw_private.h", "    struct lab_cache *lab_cache;", "    struct sprite_lab *sprites;\n")
    before("ddraw_private.h", "    unsigned int mode, draws,", """    UINT batch, offered, accepted, atlas, copies, pages, batches, map_fail, errors, fvf, type;
""")
    for which in ("default", "draw"):
        head = f"static inline struct wined3d_texture *ddraw_surface_get_{which}_texture(struct ddraw_surface *surface, unsigned int flags)\n{{"
        sub("ddraw_private.h", head, head + "\n    if (flags & DDRAW_SURFACE_WRITE) surface->sprite_stamp = 0;")

    for name in ("device.c", "surface.c"):
        p = root / name
        edits[p] = edits[p].replace("wined3d_mutex_lock();", "wined3d_mutex_lock(); sprite_flush();")
    sub("device.c", '#include "submission.inc"', '#include "submission.inc"\n#include "atlas.inc"')
    before("device.c", "        lab_free(This);", "        sprite_destroy(This);\n")
    before("device.c", "    device->lab_cache = NULL;", "    device->sprites = NULL;\n")
    marker = "    wined3d_mutex_lock(); sprite_flush();\n\n    if (FAILED(hr = lab_submit("
    sub("device.c", marker, """    wined3d_mutex_lock();
    if (lab.batch && sprite_queue(device, primitive_type, fvf, vertices, vertex_count, stride))
    {
        wined3d_mutex_unlock();
        return D3D_OK;
    }
    sprite_flush();

    if (FAILED(hr = lab_submit(""")
    marker = "    wined3d_mutex_lock(); sprite_flush();\n    if (lab_check_state(device) && stage < WINED3D_MAX_FFP_TEXTURES"
    sub("device.c", marker, """    wined3d_mutex_lock();
    if (stage || queued != device || lab.batch == 1) {
        if (stage || queued != device || device->stateblock_state->textures[0] != wined3d_texture)
            sprite_flush();
    }
    if (lab_check_state(device) && stage < WINED3D_MAX_FFP_TEXTURES""")
    marker = "    wined3d_mutex_lock(); sprite_flush();\n    /* Some render states need special care */"
    sub("device.c", marker, """    wined3d_mutex_lock();
    if (queued && (queued != device ||
            (state != D3DRENDERSTATE_SRCBLEND && state != D3DRENDERSTATE_DESTBLEND &&
             state != D3DRENDERSTATE_ALPHABLENDENABLE && state != D3DRENDERSTATE_ZENABLE) ||
            device->stateblock_state->rs[wined3d_render_state_from_ddraw(state)] != value))
        sprite_flush();
    /* Some render states need special care */""")

    sub("readback.inc", "    lab.mode = (mode", """    lab.batch = mode >= 'a' && mode <= 'c' ? mode - 'a' + 1 : 0;
    lab.mode = lab.batch ? 7 : (mode""")
    sub("readback.inc", "sampler=%u\\n", "sampler=%u batch=%u offered=%u accepted=%u atlas=%u copies=%u pages=%u batches=%u mapfail=%u errors=%u fvf=%x type=%u\\n")
    sub("readback.inc", "lab.tex, lab.sampler);", """lab.tex, lab.sampler, lab.batch, lab.offered, lab.accepted, lab.atlas, lab.copies, lab.pages,
            lab.batches, lab.map_fail, lab.errors, lab.fvf, lab.type);""")
    edits[root / "atlas.inc"] = Path(__file__).with_name("atlas.inc").read_text(encoding="utf-8")
