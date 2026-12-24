"""Isolated Wine test DLL. o atlas, q CPU return, r/s in-context GLES,
t cached capture, u single-thread state elision, v ordered prefix submission."""
from pathlib import Path


def add_direct(root, edits, replace):
    for name in ("direct.inc", "direct_cache.inc"):
        edits[root / name] = Path(__file__).with_name(name).read_text(encoding="utf-8")
    replace("readback.inc", "char mode = 0,", "char mode = 'o',")
    for suffix in ("mode", "log"):
        replace("readback.inc", "trial." + suffix, "atlas." + suffix)
    replace("ddraw_private.h", "    UINT batch, offered,",
            "    UINT returned, aborted, rejected, wait_ms, cached, noop, partial, reason, boundary;\n    UINT batch, offered,")
    replace("device.c", '#include "capture.inc"', '#include "capture.inc"\n#include "direct.inc"')
    replace("readback.inc", "    live_mode = mode == 'l' ? 1 : mode == 'm' ? 2 : 0;",
            "    live_mode = mode >= 'q' && mode <= 'v' ? mode - 'q' + 3 : 0;")
    replace("readback.inc", "    if (live_mode) mode = '7';", "    if (live_mode) mode = 'o';")
    replace("readback.inc", "rebuilds=%u\\n", "rebuilds=%u returned=%u aborted=%u rejected=%u waitms=%u"
            " cached=%u noop=%u partial=%u reason=%u boundary=%u live=%u\\n")
    replace("readback.inc", "lab.rebuilds);", "lab.rebuilds, lab.returned, lab.aborted, lab.rejected, lab.wait_ms,"
            " lab.cached, lab.noop, lab.partial, lab.reason, lab.boundary, live_mode);")
    replace("producer.inc", r'"C:\\tl-match.bin"', r'live_mode >= 4 ? "C:\\tl-gl.bin" : "C:\\tl-direct.bin"')
    replace("producer.inc", "    if (mailbox) return TRUE;", """    static BOOL in_context;
    if (mailbox && in_context != (live_mode >= 4)) live_close();
    in_context = live_mode >= 4;
    if (mailbox) return TRUE;""")
    replace("producer.inc", "        if (p->ref != h->draws) p->ref = 0;",
            "        if (live_mode >= 4) p->ref = live_mode == 4 ? 4 : 5; else if (p->ref != h->draws) p->ref = 0;")
    replace("ddraw_private.h", "void sprite_flush(void);",
            "void sprite_flush(void);\nvoid direct_surface_barrier(struct ddraw_surface *s);")
    surface = root / "surface.c"
    for name in ("surface_lock", "ddraw_surface1_Unlock"):
        pos = edits[surface].index(" " + name + "(")
        marker = "sprite_barrier(&lab.surface_break);"
        start = edits[surface].index(marker, pos)
        if "\n}" in edits[surface][pos:start]:
            raise ValueError("Unexpected surface barrier in " + name)
        edits[surface] = edits[surface][:start] + "direct_surface_barrier(surface);" + edits[surface][start+len(marker):]
    replace("capture.inc", "    if (writing || live_mode || mailbox) {",
            "    if (live_mode >= 3) return;\n    if (writing || live_mode || mailbox) {")
    begin = "    if (hr == WINED3D_OK && lab.batch == 15) sprite_begin(device);"
    replace("device.c", begin, begin + "\n    if (hr == WINED3D_OK) direct_begin(device);")
    barrier = "sprite_barrier(&lab.device_break);"
    end = "\n    hr = wined3d_device_end_scene(device->wined3d_device);"
    replace("device.c", barrier + end, "direct_end(device); " + barrier + end)
    # Keep pending commands only across the sampler changes that replay can restore.
    stage = "    l = &tss_lookup[state];\n\n    wined3d_mutex_lock(); " + barrier
    tail = "\n\n    if (l->sampler_state)"
    replace("device.c", stage + tail, stage[:-len(barrier)].rstrip() + """
    if (direct_device == device && !stage && (state == D3DTSS_MAGFILTER ||
            state == D3DTSS_MINFILTER || state == D3DTSS_MIPFILTER ||
            state == D3DTSS_ADDRESS || state == D3DTSS_ADDRESSU || state == D3DTSS_ADDRESSV))
        ++packet.barrier;
    else """ + barrier + tail)
    replace("atlas.inc", "    if (recording_frame) ++packet.barrier;",
            "    if (direct_device && packet.head.draws) direct_boundary(counter == &lab.surface_break ? 1 : 2);\n"
            "    if (recording_frame) ++packet.barrier;")
    replace("device.c", "    if (stage || queued != device || lab.batch == 1) {",
            "    if (stage || (direct_device && direct_device != device)) direct_boundary(3);\n"
            "    if (stage || queued != device || lab.batch == 1) {")
    replace("device.c", "    if (queued && (queued != device ||",
            "    if ((queued || (direct_device && packet.head.draws)) && ((queued ? queued : direct_device) != device ||")
    replace("device.c", "        ++lab.state_break;", """        if (queued || !direct_blend_boundary(device, state, value))
            direct_boundary(4);
        ++lab.state_break;""")
    anchor = "    wined3d_mutex_lock();\n    if ((queued || (direct_device && packet.head.draws))"
    replace("device.c", anchor, """    if (direct_unchanged(device, state, value)) return D3D_OK;
""" + anchor)
    replace("device.c", "    if (lab.batch && sprite_queue(",
            """    if (direct_draw(device, primitive_type, fvf, vertices, vertex_count, stride))
    {
        wined3d_mutex_unlock();
        return D3D_OK;
    }
    if (!direct_device && lab.batch && sprite_queue(""")
