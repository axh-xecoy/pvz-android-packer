"""Instrument a disposable Wine 10.10 dlls/ddraw source directory for lab tests."""
from pathlib import Path
import argparse


def instrument(root, batch=False):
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
    for path, text in edits.items():
        path.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ddraw", type=Path)
    parser.add_argument("--batch", action="store_true")
    args = parser.parse_args()
    instrument(args.ddraw, args.batch)
