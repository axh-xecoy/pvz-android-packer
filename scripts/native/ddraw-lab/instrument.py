"""Instrument a disposable Wine 10.10 dlls/ddraw source directory for lab tests."""
from pathlib import Path
import argparse


def instrument(root, batch=False, profile=False, capture=False, resident=False, direct=False):
    if direct and not resident:
        raise ValueError("--direct requires --resident")
    if resident and not capture:
        raise ValueError("--resident requires --capture")
    if capture and not batch:
        raise ValueError("--capture requires --batch for the ordering barriers")
    edits = {}

    def replace(filename, old, new):
        p = root / filename
        if p not in edits:
            edits[p] = p.read_text(encoding="utf-8")
        if edits[p].count(old) != 1:
            raise ValueError(f"Expected one Wine 10.10 match in {filename}: {old!r}")
        edits[p] = edits[p].replace(old, new)

    replace("ddraw_private.h", "struct d3d_device\n{", """enum { LAB_GPU = 1, LAB_STATE = 2, LAB_VERTICES = 4, LAB_CONTROL = 9 };
extern struct lab_stats
{
    unsigned int mode, draws, reuse, wraps, stream, decl, primitive, rt, rs, tex, sampler;
} lab;
void lab_shutdown(void);

struct d3d_device
{
    struct lab_cache *lab_cache;""")
    replace("main.c", "    case DLL_PROCESS_DETACH:", """    case DLL_PROCESS_DETACH:
        lab_shutdown();""")
    replace("surface.c", "static BOOL ddraw_gdi_is_front(",
            '#include "readback.inc"\n\nstatic BOOL ddraw_gdi_is_front(')
    before = '    TRACE("surface %p, rect %s, read %#x, swap_interval %u.'
    replace("surface.c", before, '    if (!read) lab_frame();\n' + before)
    before = "        wined3d_flags = wined3dmapflags_from_ddrawmapflags(flags);"
    replace("surface.c", before, """        if (surface == pending)
        {
            wined3d_mutex_unlock();
            return DDERR_SURFACEBUSY;
        }
        if (lab_lock(surface, rect, flags))
        {
            BOOL control = lab.mode == LAB_CONTROL;
            DD_STRUCT_COPY_BYSIZE_(surface_desc, &surface->surface_desc, surface_desc_size, surface->surface_desc.dwSize);
            surface_desc->lpSurface = visible;
            wined3d_mutex_unlock();
            if (control) lab_control();
            return DD_OK;
        }
""" + before)
    before = ("    hr = wined3d_resource_unmap(wined3d_texture_get_resource\n"
              "            (ddraw_surface_get_default_texture(surface, 0)), surface->sub_resource_idx);")
    replace("surface.c", before, """    if (surface == pending)
    {
        lab_unlock();
        wined3d_mutex_unlock();
        return DD_OK;
    }
""" + before)
    before = "static void ddraw_surface_cleanup(struct ddraw_surface *surface)\n{"
    replace("surface.c", before, before + "\n    if (pending == surface) lab_unlock();")

    def device(old, new):
        replace("device.c", old, new)

    before = "static enum wined3d_stateblock_type wined3d_stateblock_type_from_ddraw("
    device(before, '#include "submission.inc"\n\n' + before)
    before = "        wined3d_streaming_buffer_cleanup(&This->index_buffer);"
    device(before, "        lab_free(This);\n" + before)
    before = "    wined3d_streaming_buffer_init(&device->vertex_buffer, WINED3D_BIND_VERTEX_BUFFER);"
    device(before, "    device->lab_cache = NULL;\n" + before)
    start = "    if (FAILED(hr = wined3d_streaming_buffer_upload(device->wined3d_device,\n            &device->vertex_buffer,"
    end = "    d3d_device_apply_state(device, FALSE);"
    src = edits[root / "device.c"]
    first = src.index(start)
    device(src[first:src.index(end, first)], """    if (FAILED(hr = lab_submit(device, primitive_type, fvf, vertices, size, stride, &vb_pos)))
        goto done;
""")
    before = "        if (FAILED(wined3d_device_context_set_rendertarget_views(device->immediate_context, 0, 1, &rtv, FALSE)))"
    device(before, """        if (lab_check_state(device) && wined3d_device_context_get_rendertarget_view(device->immediate_context, 0) == rtv)
            ++lab.rt;
        else """ + before.strip())
    before = "    if (FAILED(wined3d_device_context_set_depth_stencil_view(device->immediate_context, dsv)))"
    device(before, """    if (lab_check_state(device) && wined3d_device_context_get_depth_stencil_view(device->immediate_context) == dsv)
        ++lab.rt;
    else """ + before.strip())
    before = "            wined3d_stateblock_set_render_state(device->update_state, wined3d_render_state_from_ddraw(state), value);"
    device(before, """            if (lab_check_state(device) && (state == D3DRENDERSTATE_SRCBLEND || state == D3DRENDERSTATE_DESTBLEND
                    || state == D3DRENDERSTATE_ALPHABLENDENABLE || state == D3DRENDERSTATE_ZENABLE)
                    && device->stateblock_state->rs[wined3d_render_state_from_ddraw(state)] == value)
                ++lab.rs;
            else
    """ + before)
    before = "    wined3d_stateblock_set_texture(device->update_state, stage, wined3d_texture);"
    device(before, """    if (lab_check_state(device) && stage < WINED3D_MAX_FFP_TEXTURES &&
            device->stateblock_state->textures[stage] == wined3d_texture)
        ++lab.tex;
    else
    """ + before)
    before = "        wined3d_stateblock_set_sampler_state(device->state, stage, l->u.sampler_state, value);"
    device(before, """        if (lab_check_state(device) && stage < WINED3D_MAX_FFP_TEXTURES &&
                (state == D3DTSS_MAGFILTER || state == D3DTSS_MINFILTER) &&
                device->stateblock_state->sampler_states[stage][l->u.sampler_state] == value)
            ++lab.sampler;
        else
    """ + before)

    for filename in ("submission.inc", "readback.inc"):
        edits[root / filename] = Path(__file__).with_name(filename).read_text(encoding="utf-8")
    if batch:
        from batch import add_batch
        add_batch(root, edits, replace)
    if capture:
        for filename in ("capture.inc", "packet.h"):
            edits[root / filename] = Path(__file__).with_name(filename).read_text(encoding="utf-8")
        replace("ddraw_private.h", "void sprite_flush(void);",
                "void sprite_flush(void);\nextern BOOL capture_requested;\nvoid capture_flip(void);")
        device('#include "atlas.inc"', '#include "capture.inc"\n#include "atlas.inc"')
        device("    if (lab.batch && sprite_queue(",
               "    if (recording_frame) capture_draw(device, primitive_type, fvf, vertices, vertex_count, stride);\n"
               "    if (lab.batch && sprite_queue(")
        replace("atlas.inc", "    if (!queued) return;",
                "    if (recording_frame) ++packet.barrier;\n    if (!queued) return;")
        replace("readback.inc", "    lab.batch = mode",
                "    capture_requested = mode == 'k';\n    if (capture_requested) mode = '7';\n    lab.batch = mode")
        marker = "hr = ddraw_surface_update_frontbuffer(dst_impl, NULL, FALSE, ddraw_swap_interval_from_flags(flags));"
        replace("surface.c", marker, "{\n        " + marker + "\n        if (SUCCEEDED(hr)) capture_flip();\n    }")
    if resident:
        for filename in ("live.h", "producer.inc"):
            edits[root / filename] = Path(__file__).with_name(filename).read_text(encoding="utf-8")
        device('#include "capture.inc"', '#define TL_LIVE\n#include "capture.inc"')
        replace("ddraw_private.h", "    UINT sprite_stamp;", "    UINT sprite_stamp, live_stamp;")
        replace("ddraw_private.h", "extern BOOL capture_requested;", """extern BOOL capture_requested;
extern UINT live_mode;
void live_reference(struct ddraw_surface *s, const RECT *r, DWORD flags);
void live_close(void);""")
        for which in ("default", "draw"):
            head = f"static inline struct wined3d_texture *ddraw_surface_get_{which}_texture(struct ddraw_surface *surface, unsigned int flags)\n{{"
            replace("ddraw_private.h", head, head + "\n    if (flags & DDRAW_SURFACE_WRITE) surface->live_stamp = 0;")
        replace("atlas.inc", "    if (!s->sprite_stamp) return;",
                "    s->live_stamp = 0;\n    if (!s->sprite_stamp) return;")
        replace("readback.inc", "    capture_requested = mode == 'k';",
                "    live_mode = mode == 'l' ? 1 : mode == 'm' ? 2 : 0;\n"
                "    if (live_mode) mode = '7';\n    capture_requested = mode == 'k';")
        replace("surface.c", "        if (lab_lock(surface, rect, flags))",
                "        if (live_mode == 1) live_reference(surface, rect, flags);\n"
                "        if (lab_lock(surface, rect, flags))")
        replace("readback.inc", "    if (handler) RemoveVectoredExceptionHandler(handler);",
                "    live_close();\n    if (handler) RemoveVectoredExceptionHandler(handler);")
    if direct:
        from direct import add_direct
        add_direct(root, edits, replace)
    if profile:
        from frame_profile import add_profile
        add_profile(root, edits)
    for path, text in edits.items():
        path.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ddraw", type=Path)
    parser.add_argument("--batch", action="store_true")
    parser.add_argument("--profile", action="store_true", help="Measure time inside the D3D7/DirectDraw boundary")
    parser.add_argument("--capture", action="store_true", help="With --batch, k records three frames without texture data")
    parser.add_argument("--resident", action="store_true", help="With --batch --capture, enable private live texture tests")
    parser.add_argument("--direct", action="store_true", help="Diagnostic synchronous ARM64 scene return")
    args = parser.parse_args()
    instrument(args.ddraw, args.batch, args.profile, args.capture, args.resident, args.direct)
