"""Generate one fixed, renderer-only Wine profile from the guarded D3D7 edits."""
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent


def prepare(work, common):
    fade = HERE / "scene-fade.inc"
    (work / fade.name).write_bytes(fade.read_bytes())
    # Some legacy d3dim700 clients intercept this export to install their
    # texture renderer. Wine normally calls d3d_device_create internally.
    path = work / "ddraw.c"
    source = path.read_text()
    start = source.index("static HRESULT WINAPI d3d7_CreateDevice(")
    body = source.index("{", start)
    end = source.index("\n}", body) + 2
    signature = source[start:body]
    export = signature.replace("static HRESULT WINAPI d3d7_CreateDevice",
                               "__attribute__((noinline)) HRESULT WINAPI Direct3DCreateDevice")
    export = export.replace("**device)", "**device, IUnknown *outer)")
    path.write_text(source[:start] + export + source[body:end] + "\n\n" + signature +
                    "{\n    return Direct3DCreateDevice(iface, riid, surface, device, NULL);\n}" + source[end:])

    (work / "scene.h").write_bytes((common / "scene.h").read_bytes())
    (work / "scene-reclaim.inc").write_bytes((HERE / "scene-reclaim.inc").read_bytes())
    path = work / "producer.inc"
    producer = path.read_text()
    producer = (producer[:producer.index("static BOOL live_attach(")] +
                (HERE / "scene-producer.inc").read_text() + "\n" +
                producer[producer.index("static BOOL live_texture("):producer.index("void live_reference(")] +
                producer[producer.index("static void live_publish("):])
    producer = producer.replace('#include "live.h"', '#include "scene.h"').replace('UINT live_mode;', '')
    producer = producer.replace('if (live_mode >= 4) p->ref = live_mode == 4 ? 4 : 5; else if (p->ref != h->draws) p->ref = 0;', 'p->ref = 5;')
    path.write_text(producer)
    path = work / "direct.inc"
    direct = path.read_text()
    direct = direct[direct.index("static struct d3d_device"):direct.rindex("static void direct_end(")]
    direct = re.sub(r'(?m)^ +(?:lab\.(?:boundary|reason) = .*;|UINT done = lab.returned;|if \(lab.returned != done\) \+\+lab.partial;)$', '', direct)
    direct = direct.replace('if (live_mode < 3 || !s', '''if ((d->ddraw->cooperative_level & DDSCL_MULTITHREADED) ||
            d->version != 7 || d->recording || !d->hardware_device || !s''')
    path.write_text(direct + (HERE / "scene-end.inc").read_text())
    path = work / "capture.inc"
    text = path.read_text()
    path.write_text(text[:text.index("static BOOL capture_write(")].replace("BOOL capture_requested;", "")
                    .replace("static BOOL recording_frame;", ""))


def strip(name, text):
    def once(marker, replacement):
        if text.count(marker) != 1:
            raise ValueError(f"Unexpected Wine fade hook in {name}: {marker}")
        return text.replace(marker, replacement)

    if name == "ddraw_private.h":
        text = once("    BOOL have_draw_textures;", """    BOOL have_draw_textures;
    struct {
        struct ddraw_surface *target;
        DWORD start, last, color, presented;
        unsigned int tiles;
        BOOL started, expired, active, cleared;
    } fade;""")
        text = text[:text.index("extern BOOL capture_requested;")] + text[text.index("void live_close(void);"):]
        text = text.replace("void capture_flip(void);", "")
        text = once("void live_close(void);",
                    "void live_close(void);\nvoid scene_present(struct ddraw_surface *surface);")
    if name == "atlas.inc":
        start = text.index("void sprite_barrier(")
        text = text[:start] + """void sprite_barrier(void)
{
    if (direct_device && packet.head.draws) direct_abort();
    sprite_flush();
}

""" + text[text.index("void sprite_flush(void)"):].replace("else ++lab.errors;", "else batching_disabled = TRUE;")
    if name == "surface.c":
        text = once("    if (!read && TRACE_ON(fps))",
                    "    if (!read) scene_present(surface);\n    if (!read && TRACE_ON(fps))")
        text = re.sub(r"(?m)^ +if \(.*?\) (?:live_reference|capture_flip)\(.*?\);$", "", text)
    if name == "device.c":
        text = once('#include "atlas.inc"', '#include "atlas.inc"\n#include "scene-fade.inc"')
        text = once("if (hr == WINED3D_OK) direct_begin(device);",
                    "if (hr == WINED3D_OK) { fade_begin(device); direct_begin(device); }")
        text = once("direct_end(device);", "device->fade.active = FALSE; direct_end(device);")
        draw = "    if (direct_draw(device, primitive_type, fvf, vertices, vertex_count, stride))"
        text = once(draw, """    if (device->fade.active)
        fade_draw(device, primitive_type, fvf, vertices, vertex_count);
""" + draw)
        text = re.sub(r"(?m)^ +if \(recording_frame\) capture_draw\(.*?\);$", "", text)
    text = text.replace("void sprite_barrier(UINT *counter);", "void sprite_barrier(void);")
    text = re.sub(r"sprite_barrier\(&lab\.\w+\);", "sprite_barrier();", text)
    return text.replace("live_mode", "8")
