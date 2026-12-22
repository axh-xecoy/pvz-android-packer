"""Time intact calls on the presenting thread. No skipping, replay or framebuffer access."""
from pathlib import Path
import re


def wrap(source, name, group, gaps=False):
    pattern = (r"^(static HRESULT (?:WINAPI )?(?:DECLSPEC_HOTPATCH )?)"
               + name + r"\(([^()]+)\)\n\{")
    matches = list(re.finditer(pattern, source, re.MULTILINE))
    if len(matches) != 1:
        raise ValueError(f"Expected a single Wine 10.10 definition of {name}")
    match = matches[0]
    prefix, params = match.groups()
    args = ", ".join(re.search(r"\w+$", arg.strip())[0] for arg in params.split(","))
    body = f"{prefix}profile_impl_{name}({params})"
    call = f"profile_impl_{name}({args})"
    finish = "    if (SUCCEEDED(result)) profile_present();\n" if group == "FLIP" else ""
    mark = ""
    if gaps and name in ("d3d_device7_DrawPrimitive", "d3d_device7_BeginScene", "d3d_device7_EndScene"):
        event = {"DrawPrimitive": 0, "BeginScene": 1, "EndScene": 2}[name.split("_")[-1]]
        mark = f"    if (frame_clock.sparse) profile_mark({event});\n"
        if event == 1:
            mark += "    if (start) frame_clock.begin_call = TRUE;\n"
    replacement = f"""{body};
{match[0]}
    HRESULT result;
    LONGLONG start = profile_enter();
{mark}    result = {call};
    if (start) profile_leave(PROFILE_{group}, start);
{finish}    return result;
}}

{body}
{{"""
    return source[:match.start()] + replacement + source[match.end():]


def add_profile(root, edits):
    here = Path(__file__).parent
    edits[root / "frame.inc"] = (here / "frame.inc").read_text(encoding="utf-8")
    edits[root / "ddraw_private.h"] += '\n#include "frame.inc"\n'
    if root / "atlas.inc" in edits:
        edits[root / "surface.c"] += "\n#define FRAME_BATCH\n"
    if root / "direct.inc" in edits:
        edits[root / "intervals.inc"] = (here / "intervals.inc").read_text(encoding="utf-8")
        edits[root / "surface.c"] += "\n#define FRAME_DIRECT\n"
        edits[root / "ddraw_private.h"] = '#define FRAME_GAPS\n' + edits[root / "ddraw_private.h"]
    edits[root / "surface.c"] += '\n#define FRAME_IMPLEMENTATION\n#include "frame.inc"\n'
    methods = {
        "DRAW": ("DrawPrimitive", "DrawIndexedPrimitive", "DrawPrimitiveVB", "DrawIndexedPrimitiveVB",
                 "DrawPrimitiveStrided", "DrawIndexedPrimitiveStrided"),
        "TEXTURE": ("SetTexture", "GetTexture"),
        "STATE": ("SetRenderState", "GetRenderState", "SetTextureStageState", "GetTextureStageState",
                  "SetTransform", "SetViewport", "SetRenderTarget"),
        "SCENE": ("BeginScene", "EndScene", "Clear"),
    }
    for group, names in methods.items():
        for name in names:
            edits[root / "device.c"] = wrap(edits[root / "device.c"], "d3d_device7_" + name, group,
                    root / "direct.inc" in edits)
    for name, group in (("surface_lock", "LOCK"), ("ddraw_surface1_Unlock", "LOCK"),
                        ("ddraw_surface1_Blt", "BLIT"), ("ddraw_surface1_BltFast", "BLIT"),
                        ("ddraw_surface1_Flip", "FLIP")):
        edits[root / "surface.c"] = wrap(edits[root / "surface.c"], name, group)
