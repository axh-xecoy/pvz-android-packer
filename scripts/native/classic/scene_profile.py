"""Generate one fixed, renderer-only Wine profile from the guarded D3D7 edits."""
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent


def prepare(work, common):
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
    if name == "ddraw_private.h":
        text = text[:text.index("extern BOOL capture_requested;")] + text[text.index("void live_close(void);"):]
        text = text.replace("void capture_flip(void);", "")
    if name == "atlas.inc":
        start = text.index("void sprite_barrier(")
        text = text[:start] + """void sprite_barrier(void)
{
    if (direct_device && packet.head.draws) direct_abort();
    sprite_flush();
}

""" + text[text.index("void sprite_flush(void)"):].replace("else ++lab.errors;", "else batching_disabled = TRUE;")
    if name == "surface.c":
        text = re.sub(r"(?m)^ +if \(.*?\) (?:live_reference|capture_flip)\(.*?\);$", "", text)
    if name == "device.c":
        text = re.sub(r"(?m)^ +if \(recording_frame\) capture_draw\(.*?\);$", "", text)
    text = text.replace("void sprite_barrier(UINT *counter);", "void sprite_barrier(void);")
    text = re.sub(r"sprite_barrier\(&lab\.\w+\);", "sprite_barrier();", text)
    return text.replace("live_mode", "8")
