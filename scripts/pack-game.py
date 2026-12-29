#!/usr/bin/env python3
"""Validate or build a game APK. Use 'init DIRECTORY' to create a pack. Never installs."""

import argparse
from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import unicodedata
import uuid
import xml.etree.ElementTree as ET
import zipfile
import zlib

import pe_icon
import pack_android
import pack_classic
import pack_dx11
import pack_panvk
import pack_output
import pack_runtime
import pack_signing


APP_ID = "com.winlator"
PROFILE = "wined3d-gladio"
DEFAULT_CONTROLS = {"fps": False, "wasd": False, "wasdSwitch": True, "input": True, "keyboard": True, "mouse": True}
PROJECT_ROOT = Path(__file__).resolve().parents[1]
PACK_NOTICES = {"LGPL-2.1.txt": PROJECT_ROOT / "LICENSE", "NOTICE.txt": PROJECT_ROOT / "NOTICE.txt"}
PACK_ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,95}")
SEMVER = re.compile(
    r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    r"(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
)
MAX_VERSION_CODE = 2_100_000_000
DOS_DEVICE = re.compile(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]")
WINDOWS_INVALID = set('<>:"/\\|?*')
LAUNCH_METACHARS = set("';&%!^$`()")
REPARSE_POINT = 0x400
MAX_ICON_BYTES = 16 * 1024 * 1024


class PackError(ValueError):
    pass


@dataclass
class Pack:
    metadata: dict
    icon: Path | None
    files: dict
    detected_exe_sha256: str | None = None
    control_icons: dict = field(default_factory=dict)
    tips: list[str] = field(default_factory=list)


def closed_object(value, location, required, optional=()):
    if not isinstance(value, dict):
        raise PackError(f"{location} must be an object")
    missing = set(required) - value.keys()
    unknown = value.keys() - set(required) - set(optional)
    if missing or unknown:
        raise PackError(f"{location}: missing {sorted(missing)}, unknown {sorted(unknown)}")
    return value


def strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise PackError(f"duplicate JSON field: {key!r}")
        result[key] = value
    return result


def reject_constant(value):
    raise PackError(f"invalid JSON constant: {value}")


def safe_text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise PackError(f"{field} must be a nonempty string")
    if any(unicodedata.category(ch) in {"Cc", "Cf", "Cs"} or ch in "\ufffe\uffff" for ch in value):
        raise PackError(f"{field} contains an invalid Unicode character")
    return value


def name_key(name):
    return unicodedata.normalize("NFC", unicodedata.normalize("NFC", name).upper().casefold())


def name_check(name, field):
    safe_text(name, field)
    if (any(ch in WINDOWS_INVALID for ch in name) or name.endswith((".", " "))
            or DOS_DEVICE.fullmatch(name.split(".", 1)[0].rstrip(" ").upper())
            or len(name.encode("utf-16-le")) > 510):
        raise PackError(f"{field} has an invalid Windows component: {name!r}")
    return name


def relative_parts(value, field):
    return tuple(name_check(part, field) for part in safe_text(value, field).replace("\\", "/").split("/"))


def drive_parts(value, field, directory=False):
    value = safe_text(value, field).replace("\\", "/")
    if not re.match(r"^[CcDd]:/", value):
        raise PackError(f"{field} must be an absolute C:/ or D:/ Windows path")
    rest = value[3:]
    if directory and rest.endswith("/"):
        rest = rest[:-1]
    if (not directory and not rest) or (not rest and value != value[:3]):
        raise PackError(f"invalid {field} path: {value!r}")
    if any(ch in LAUNCH_METACHARS for ch in rest):
        raise PackError(f"{field} contains a shell metacharacter not supported in Phase 1")
    return (value[0].upper(),) + (relative_parts(rest, field) if rest else ())


def windows_path(parts):
    return parts[0] + ":/" + "/".join(parts[1:])


def node_mode(path):
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & REPARSE_POINT:
        raise PackError(f"symbolic link or reparse point is not allowed: {path}")
    if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
        raise PackError(f"not a regular file or directory: {path}")
    return info.st_mode


def directory_path(path):
    for parent in reversed(path.parents):
        if not stat.S_ISDIR(node_mode(parent)):
            raise PackError(f"not a directory: {parent}")
    if not stat.S_ISDIR(node_mode(path)):
        raise PackError(f"not a directory: {path}")


def resolve_relative_file(root, parts, field):
    path = root
    for index, part in enumerate(parts):
        matches = [entry for entry in path.iterdir() if name_key(entry.name) == name_key(part)]
        if len(matches) != 1:
            raise PackError(f"{field} component {part!r} is missing or has a Windows name collision")
        path = matches[0]
        name_check(path.name, field)
        expected = stat.S_ISREG if index == len(parts) - 1 else stat.S_ISDIR
        if not expected(node_mode(path)):
            raise PackError(f"{field} has an unexpected file type: {path}")
    return path


def scan_drives(root, game_mount=None):
    files = {}
    dirs = {}
    overlays = set()
    targets = {}

    def scan(parent, parts):
        seen = set()
        contains_file = False
        for path in sorted(parent.iterdir()):
            # The two empty input folders must survive a fresh Git checkout.
            if (game_mount is not None and parent.parent == root and path.name == ".gitkeep"
                    and stat.S_ISREG(node_mode(path)) and path.stat().st_size == 0):
                continue
            name = name_check(path.name, str(path))
            key = name_key(name)
            if key in seen:
                raise PackError(f"Windows name/case collision in {parent}: {name!r}")
            seen.add(key)
            if drive == "C" and parts == ("C",) and key == "windows":
                raise PackError("C/windows is protected; use overlay/ for explicit C: overrides")
            child = parts + (name,)
            folded = tuple(map(name_key, child))
            is_dir = stat.S_ISDIR(node_mode(path))
            if folded in targets and (not is_dir or targets[folded] != (child, True)):
                raise PackError(f"C/ and overlay/ target collision: {windows_path(child)}")
            targets[folded] = (child, is_dir)
            if folded in {("c", "windows", "pack-launch.exe"), ("c", "windows", "pack-launch.dat")}:
                raise PackError("reserved pack launcher path")
            if is_dir:
                contains_file |= scan(path, child)
            else:
                files[child] = path
                if drive == "overlay":
                    overlays.add(child)
                contains_file = True
        if contains_file:
            dirs[tuple(map(name_key, parts))] = parts
        return contains_file

    mounts = {"C": ("C",), "D": ("D",), "overlay": ("C",)}
    if game_mount is not None:
        mounts = {"game": game_mount, "overlay": ("C",)}
    for drive, target in mounts.items():
        matches = [entry for entry in root.iterdir() if name_key(entry.name) == drive.lower()]
        if not matches:
            continue
        if len(matches) != 1 or matches[0].name != drive:
            raise PackError(f"the drive directory must be spelled exactly {drive}/ with no aliases")
        if not stat.S_ISDIR(node_mode(matches[0])):
            raise PackError(f"{drive}/ must be a directory")
        if scan(matches[0], target):
            for i in range(1, len(target)):
                dirs[tuple(map(name_key, target[:i]))] = target[:i]
    return files, dirs, overlays


def load_definition(root, name):
    path = resolve_relative_file(root, (name,), name)
    if path.name != name:
        raise PackError(f"expected exact spelling {name}")
    with path.open(encoding="utf-8-sig") as stream:
        try:
            return json.load(stream, object_pairs_hook=strict_object, parse_constant=reject_constant)
        except ValueError as exc:
            raise PackError(f"{name}: {exc}") from exc


def load_optional_array(root, name):
    if not any(name_key(p.name) == name for p in root.iterdir()):
        return []
    values = load_definition(root, name)
    if not isinstance(values, list):
        raise PackError(f"{name} must be an array")
    return values


def load_tips(root):
    tips = load_optional_array(root, "tips.json")
    for i, tip in enumerate(tips):
        safe_text(tip.replace("\n", " ") if isinstance(tip, str) else tip, f"tips.json[{i}]")
    # Each array position has one vote. Preserve duplicates and their order.
    return tips


BUTTON_BINDS = frozenset("""
    A B C D E F G H I J K L M N O P Q R S T U V W X Y Z
    0 1 2 3 4 5 6 7 8 9
    F1 F2 F3 F4 F5 F6 F7 F8 F9 F10 F11 F12 F13 F14 F15 F16 F17 F18 F19 F20 F21 F22 F23 F24
    ESC SPACE ENTER TAB BKSP DEL INSERT HOME END PRIOR NEXT LEFT RIGHT UP DOWN
    SHIFT_L SHIFT_R CTRL_L CTRL_R ALT_L ALT_R WIN_L WIN_R MENU
    CAPS_LOCK NUM_LOCK SCROLL_LOCK PRTSCN PAUSE
    GRAVE MINUS EQUAL BRACKET_LEFT BRACKET_RIGHT BACKSLASH SEMICOLON APOSTROPHE COMMA PERIOD SLASH ISO_102
    KP_0 KP_1 KP_2 KP_3 KP_4 KP_5 KP_6 KP_7 KP_8 KP_9
    KP_ADD KP_SUBTRACT KP_MULTIPLY KP_DIVIDE KP_DEL KP_ENTER
    VOL_MUTE VOL_DOWN VOL_UP MEDIA_NEXT MEDIA_PLAY_PAUSE MEDIA_PREV MEDIA_STOP
    BROWSER_BACK BROWSER_FORWARD BROWSER_HOME BROWSER_REFRESH BROWSER_STOP BROWSER_SEARCH BROWSER_FAVORITES
    MOUSE_LEFT MOUSE_MIDDLE MOUSE_RIGHT MOUSE_X1 MOUSE_X2
    WHEEL_UP WHEEL_DOWN WHEEL_LEFT WHEEL_RIGHT
    MOUSE_MOVE_LEFT MOUSE_MOVE_RIGHT MOUSE_MOVE_UP MOUSE_MOVE_DOWN
""".split())
BUTTON_SIDES = ("left", "left-top", "left-bottom", "right", "right-top", "right-bottom")


def render_control_icon(root, value, location, pixels, *, stacked=False):
    """Rasterize once on the build host. Only local, self-contained vectors are accepted."""
    parts = relative_parts(value, location)
    if len(parts) != 2 or parts[0] != "icons" or not parts[1].lower().endswith(".svg"):
        raise PackError(f"{location} must be icons/<name>.svg")
    path = resolve_relative_file(root, parts, location)
    if path.stat().st_size > 256 * 1024:
        raise PackError(f"{location} exceeds 256 KiB")
    try:
        import resvg_py
        from PIL import Image
        from io import BytesIO
    except ImportError as error:
        raise PackError(f"{location}: run python -m pip install resvg-py Pillow") from error
    try:
        text = path.read_text(encoding="utf-8-sig")
        if "<!DOCTYPE" in text or "<!ENTITY" in text:
            raise ValueError("DTD and entities are not supported")
        svg = ET.fromstring(text)
        if svg.tag != "{http://www.w3.org/2000/svg}svg":
            raise ValueError("expected an SVG document with the SVG namespace")
        for element in svg.iter():
            if element.tag.split("}")[-1] in ("image", "feImage", "script", "foreignObject"):
                raise ValueError("only self-contained vector graphics are supported")
            for key, ref in element.attrib.items():
                if key.split("}")[-1] == "href" and not ref.startswith("#"):
                    raise ValueError("external references are not supported")
        # Standalone icons occupy a square. Stacked icons keep their aspect ratio so a
        # short underline or meter does not reserve a full square next to the label.
        if "viewBox" not in svg.attrib:
            w, h = (float(svg.get(k, "").removesuffix("px")) for k in ("width", "height"))
            if not (0 < w < float("inf") and 0 < h < float("inf")):
                raise ValueError("invalid SVG dimensions")
            svg.set("viewBox", f"0 0 {w} {h}")
        width = height = pixels
        if stacked:
            _, _, w, h = map(float, svg.get("viewBox").replace(",", " ").split())
            if not (0 < w < float("inf") and 0 < h < float("inf")):
                raise ValueError("invalid SVG viewBox")
            width = max(1, round(pixels * (w / max(w, h))))
            height = max(1, round(pixels * (h / max(w, h))))
        svg.set("width", str(width))
        svg.set("height", str(height))
        image = resvg_py.svg_to_bytes(svg_string=ET.tostring(svg, encoding="unicode"),
                                      width=width, height=height, skip_system_fonts=True)
        with Image.open(BytesIO(image)) as bitmap:
            if not bitmap.convert("RGBA").getbbox():
                raise ValueError("empty icon (convert text to outlines)")
        return image
    except (ValueError, OSError, RuntimeError, ET.ParseError) as error:
        raise PackError(f"{location}: invalid SVG {value}: {error}") from error


def custom_button(row, index, root, icons):
    loc = f"controls.json.customs[{index}]"
    closed_object(row, loc, ("bind",), ("side", "x", "y", "label", "icon", "iconPosition", "shape",
                                        "size", "width", "height", "opacity"))
    out = dict(row)
    if safe_text(row["bind"], loc + ".bind") not in BUTTON_BINDS:
        raise PackError(f"{loc}.bind: unsupported key {row['bind']!r} (see docs/controls-bind.md)")
    position = row.get("iconPosition", "only")
    if "iconPosition" in row and ("icon" not in row or position not in ("only", "top", "bottom")):
        raise PackError(f"{loc}.iconPosition requires an icon and must be only, top or bottom")
    if "label" in row or "icon" not in row or position != "only":
        label = row.get("label")
        if not isinstance(label, str) or label.count("\n") > (0 if "icon" in row else 1):
            raise PackError(f"{loc}.label must be a string with one line, or two for text-only buttons")
        for line in label.split("\n"):
            safe_text(line, loc + ".label")
    if "side" in row:
        if row["side"] not in BUTTON_SIDES or "x" in row or "y" in row:
            raise PackError(f"{loc}.side must be one of {', '.join(BUTTON_SIDES)}, without x/y")
    else:
        for k in ("x", "y"):
            if type(row.get(k)) not in (int, float) or not 0 <= row[k] <= 1:
                raise PackError(f"{loc}.{k} must be between 0 and 1, or use side")
    if "opacity" in row and (type(row["opacity"]) not in (int, float) or not 0 < row["opacity"] <= 1):
        raise PackError(f"{loc}.opacity must be greater than 0 and at most 1")
    shape = row.get("shape", "circle")
    for k in ("size", "width", "height"):
        if k in row and (type(row[k]) is not int or not 24 <= row[k] <= 160):
            raise PackError(f"{loc}.{k} must be an integer from 24 to 160 dp")
    if shape == "circle" and not ({"width", "height"} & row.keys()):
        short = row.get("size", 40)
    elif shape == "rect" and "size" not in row:
        short = min(row.get("width", 76), row.get("height", 40))
    else:
        raise PackError(f"{loc}.shape: use circle with size, or rect with width/height")
    if "icon" in row:
        data = render_control_icon(root, row["icon"], loc + ".icon", round(short * 0.7 * 4),
                                   stacked=position != "only")
        digest = hashlib.sha256(data).hexdigest()
        icons[digest] = data
        out["icon"] = {"sha256": digest, "size": len(data)}
    return out


def controls_config(values, root=None, icons=None):
    closed_object(values, "controls.json", (), (*DEFAULT_CONTROLS, "customs"))
    for key in DEFAULT_CONTROLS:
        if key in values and type(values[key]) is not bool:
            raise PackError(f"controls.json: {key} must be a boolean")
    # Missing controls are off. The pad and its toggle are independent.
    config = {key: values.get(key, False) for key in DEFAULT_CONTROLS}
    if "customs" in values:
        rows = values["customs"]
        if not isinstance(rows, list) or len(rows) > 32:
            raise PackError("controls.json.customs must be an array of at most 32 buttons")
        config["customs"] = [custom_button(row, i, root, icons) for i, row in enumerate(rows)]
    return config


def registry_entries(rows):
    if not isinstance(rows, list) or len(rows) > 256:
        raise PackError("registry must be an array with at most 256 values")
    result, seen = [], set()
    for i, row in enumerate(rows):
        field = f"registry[{i}]"
        closed_object(row, field, ("key", "name", "type", "value"))
        key = safe_text(row["key"], field + ".key")
        hive, _, subkey = key.partition("\\")
        hive = {"HKEY_CURRENT_USER": "HKCU", "HKEY_LOCAL_MACHINE": "HKLM"}.get(hive.upper(), hive.upper())
        if (hive not in ("HKCU", "HKLM") or "/" in key or len(subkey.encode("utf-16le")) > 510
                or any(not part.strip() for part in subkey.split("\\"))):
            raise PackError(f"{field}.key must be HKCU or HKLM followed by a Windows subkey")
        name, kind, value = row["name"], row["type"], row["value"]
        if name != "":
            safe_text(name, field + ".name")
        identity = (hive, name_key(subkey), name_key(name))
        if identity in seen or len(name.encode("utf-16le")) > 510:
            raise PackError(f"{field} duplicate or oversized registry value name")
        seen.add(identity)
        if kind == "REG_DWORD":
            if type(value) is not int or not 0 <= value <= 0xffffffff:
                raise PackError(f"{field}.value must be an unsigned 32-bit integer")
        elif kind == "REG_BINARY":
            if not isinstance(value, str) or not re.fullmatch(r"(?:[0-9a-fA-F]{2}){1,2048}", value):
                raise PackError(f"{field}.value must be 1 to 2048 bytes encoded as hexadecimal pairs")
            row = {**row, "value": value.lower()}
        elif kind in ("REG_SZ", "REG_EXPAND_SZ"):
            if not isinstance(value, str) or "\0" in value or len(value.encode("utf-16le")) > 8192:
                raise PackError(f"{field}.value must be a string of up to 4096 UTF-16 units without NUL")
        else:
            raise PackError(f"{field}.type must be REG_SZ, REG_EXPAND_SZ, REG_BINARY or REG_DWORD")
        result.append({**row, "key": hive + "\\" + subkey})
    return result


def validate_pe(path):
    with path.open("rb") as stream:
        header = stream.read(64)
        if len(header) != 64 or header[:2] != b"MZ":
            raise PackError(f"launch.exe is not a Windows PE executable: {path}")
        offset = struct.unpack_from("<I", header, 60)[0]
        size = os.fstat(stream.fileno()).st_size
        if not 64 <= offset <= size - 26:
            raise PackError(f"launch.exe has an invalid PE header offset: {path}")
        stream.seek(offset)
        pe = stream.read(26)
    machine, sections = struct.unpack_from("<HH", pe, 4)
    opt_size, flags, magic = struct.unpack_from("<HHH", pe, 20)
    min_optional = {(0x14c, 0x10b): 96, (0x8664, 0x20b): 112}.get((machine, magic))
    if (pe[:4] != b"PE\0\0" or not min_optional or opt_size < min_optional
            or not 1 <= sections <= 96 or not flags & 2 or flags & 0x2000
            or offset + 24 + opt_size + sections * 40 > size):
        raise PackError(f"launch.exe must be a valid x86/x64 executable PE (not a DLL): {path}")
    return machine


def read_icon(path):
    """Convert a local ICO when needed, then verify the PNG handed to Android."""
    with path.open("rb") as stream:
        data = stream.read(MAX_ICON_BYTES + 1)
    if path.suffix.lower() == ".ico":
        if len(data) > MAX_ICON_BYTES:
            raise PackError(f"{path.name} must be no larger than 16 MiB")
        try:
            return validate_icon_png(pe_icon.read_ico(data))
        except ValueError as exc:
            raise PackError(f"Invalid {path.name}: {exc}") from exc
    return validate_icon_png(data)


def game_icon(exe):
    try:
        icon = pe_icon.extract_icon(exe)
        if icon is not None:
            return validate_icon_png(icon), "@exe"
    except ValueError as exc:
        raise PackError(f"Cannot extract EXE icon: {exc}. Supply icon.ico to override.") from exc
    return pe_icon.default_icon(), "@default"


def validate_icon_png(data):
    if len(data) > MAX_ICON_BYTES or not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise PackError("app.icon must be a PNG no larger than 16 MiB")
    pos = 8
    has_image = False
    while pos + 12 <= len(data):
        length, kind = struct.unpack_from(">I4s", data, pos)
        end = pos + 12 + length
        if end > len(data) or zlib.crc32(data[pos + 4:end - 4]) != struct.unpack_from(">I", data, end - 4)[0]:
            break
        if pos == 8:
            if kind != b"IHDR" or length != 13:
                break
            width, height, depth, color, compression, filters, interlace = struct.unpack_from(">IIBBBBB", data, pos + 8)
            valid_depths = {0: (1, 2, 4, 8, 16), 2: (8, 16), 3: (1, 2, 4, 8), 4: (8, 16), 6: (8, 16)}
            if (not (1 <= width <= 4096 and 1 <= height <= 4096)
                    or depth not in valid_depths.get(color, ()) or compression or filters or interlace > 1):
                break
        if kind == b"IDAT" and length:
            has_image = True
        if kind == b"IEND":
            if has_image and not length and end == len(data):
                return data
            break
        pos = end
    raise PackError("app.icon is not a structurally valid PNG (maximum dimensions 4096x4096)")


def checked_version_code(code):
    if type(code) is not int or not 1 <= code <= MAX_VERSION_CODE:
        raise PackError(f"versionCode must be an integer from 1 to {MAX_VERSION_CODE}")
    return code


def resolve_version(app, version, version_code):
    # Keep legacy name/code pairs intact. A CLI version replaces the pair so
    # a stale code in pack.json cannot silently follow a new release.
    if version is None:
        if "versionName" not in app:
            raise PackError("provide --version MAJOR.MINOR.PATCH or set version in pack.json")
        version = safe_text(app["versionName"], "app.versionName")
        if version_code is not None or "versionCode" in app:
            return version, checked_version_code(version_code if version_code is not None else app["versionCode"])

    match = SEMVER.fullmatch(version)
    if not match or any(part.isdigit() and len(part) > 1 and part.startswith("0")
                        for part in (match[4] or "").split(".")):
        raise PackError("expected SemVer MAJOR.MINOR.PATCH, e.g. 1.2.3 or 1.2.3-rc.1+build.5")
    if version_code is not None:
        return version, checked_version_code(version_code)

    major, minor, patch, prerelease = match.groups()
    if len(major) > 4 or int(major) > 1049 or len(minor) > 3 or len(patch) > 3:
        raise PackError("automatic versionCode supports up to 1049.999.999; pass --version-code")
    # Two positive codes per core version, prerelease before stable.
    core = int(major) * 1_000_000 + int(minor) * 1_000 + int(patch)
    return version, 2 * core + (1 if prerelease else 2)


def game_exe_name(value, field="exe"):
    name = safe_text(value, field)
    if (name != name.strip() or len(name) <= 4 or not name.lower().endswith(".exe")
            or any(ch in WINDOWS_INVALID for ch in name)):
        raise PackError(f"{field} 只能填写 EXE 文件名（如 Game.exe），路径和参数请写入 exec")
    return name_check(name, field)


def game_path(value, cwd, field):
    value = safe_text(value, field).replace("\\", "/")
    if re.match(r"^[a-zA-Z]:", value):
        return drive_parts(value, field)
    return drive_parts(cwd.rstrip("/\\") + "/" + value.removeprefix("./"), field)


def compact_launch(config):
    """Keep the game identity separate from the optional Windows command line."""
    cwd = windows_path(drive_parts(config.get("cwd", "D:/PvZ"), "cwd", directory=True))
    launch = {"cwd": cwd}
    target = game_exe_name(config["exe"])
    target_path = game_path(target, cwd, "exe")
    if "exec" in config:
        command = safe_text(config["exec"], "exec").strip()
        if len(command.encode("utf-16-le")) >= 4096 * 2:
            raise PackError("exec must be shorter than 4096 UTF-16 units")
        if name_key(command) != name_key(target):
            launch["exec"] = command
            # A direct command can locate the declared game in a subdirectory.
            # Never take the target filename from a launcher or its arguments.
            match = re.match(r'^(?:"([^"]+)"|([^\s"]+))(?=\s|$)', command)
            if match:
                program = (match[1] or match[2]).replace("\\", "/")
                directory, _, filename = program.rpartition("/")
                if directory and name_key(filename) == name_key(target):
                    target_path = game_path(directory + "/" + target, cwd, "exec")
    launch["exe"] = windows_path(target_path)
    return launch


def export_directories(values, cwd):
    """Keep display order even though the internal manifest sorts object keys."""
    if len(values) > 32:
        raise PackError("exports.json supports at most 32 named directories")
    game = tuple(map(name_key, cwd))
    result, names, paths = [], set(), []
    for i, entry in enumerate(values):
        loc = f"exports.json[{i}]"
        closed_object(entry, loc, ("name", "path"), ("info",))
        label, value = entry["name"], entry["path"]
        if safe_text(label, f"{loc}.name") != label.strip() or len(label) > 32 or name_key(label) in names:
            raise PackError(f"{loc}: invalid or duplicate name: {label!r}")
        names.add(name_key(label))
        path = safe_text(value, f"{loc}.path").replace("\\", "/")
        if not re.match("^[CcDd]:/.", path):
            raise PackError(f"{loc}.path requires a directory below C:/ or D:/")
        parts = (path[0].upper(), *relative_parts(path[3:].removesuffix("/"), f"{loc}.path"))
        key = tuple(map(name_key, parts))
        if (key[:2] == ("c", "windows") or (key[0] == "d" and key[:len(game)] != game)
                or len(parts) > 65 or any(key[:len(p)] == p or p[:len(key)] == key for p in paths)):
            raise PackError(f"{loc}.path: system, overlapping or out-of-game directory")
        paths.append(key)
        directory = {"name": label, "path": "/".join(parts)}
        info = entry.get("info", "")
        if not isinstance(info, str) or info.strip():
            directory["info"] = safe_text(info, f"{loc}.info").strip()
        result.append(directory)
    return result


def project_config(root, control_icons):
    """Expand the editable app definition into the internal APK manifest fields."""
    config = load_definition(root, "pack.json")
    if isinstance(config, dict) and "app" in config:
        closed_object(config, "pack.json", ("schemaVersion", "app", "launch"), ("packId", "runtime", "registry"))
        if type(config["schemaVersion"]) is not int or config["schemaVersion"] != 1:
            raise PackError("schemaVersion must be 1")
        return config

    if isinstance(config, dict) and "exports" in config:
        raise PackError("Move the exports array from pack.json to exports.json and remove the exports key from pack.json")
    closed_object(config, "pack.json", ("id", "name", "exe"),
                  ("exec", "shortName", "packId", "version", "versionCode", "icon", "cwd", "preset", "box64", "screenSize", "presentFlipInvert"))
    package = safe_text(config["id"], "id")
    app = {key: config[key] for key in ("id", "name", "shortName", "icon", "versionCode") if key in config}
    if "version" in config:
        app["versionName"] = config["version"]
    runtime = {}
    if "preset" in config:
        if config["preset"] not in ("pvz-classic", pack_classic.PRESET, pack_classic.RENDERER, pack_classic.GLES):
            raise PackError("unknown preset (expected pvz-classic, pvz-classic-optimized, pvz-classic-renderer or pvz-classic-gles)")
        runtime.update(tuning=config["preset"], presentFlipInvert="auto")
    for key in ("screenSize", "presentFlipInvert", "box64"):
        if key in config:
            runtime[key] = config[key]
    return {
        "layout": "payload",  # Internal deployment policy, independent of host directory names.
        "packId": config.get("packId", "default"),
        "app": app,
        "launch": compact_launch(config),
        "runtime": runtime,
        "registry": load_definition(root, "registry.json"),
        "controls": controls_config(load_definition(root, "controls.json"), root, control_icons),
        "exports": load_optional_array(root, "exports.json"),
    }


def validate_pack(root, expected_app_id=APP_ID, *, version=None, version_code=None):
    directory_path(root)
    control_icons = {}
    raw = project_config(root, control_icons)
    app = closed_object(raw["app"], "app", ("id", "name"), ("shortName", "icon", "versionCode", "versionName"))
    if app["id"] != APP_ID:
        pack_runtime.alias_for(app["id"])
    if expected_app_id is not None and app["id"] != expected_app_id:
        raise PackError(f"app.id must be {expected_app_id} for the selected runtime")
    safe_text(app["name"], "app.name")
    if "shortName" in app:
        safe_text(app["shortName"], "app.shortName")
    app["versionName"], app["versionCode"] = resolve_version(app, version, version_code)
    icon = None
    if "icon" not in app and any(name_key(p.name) == "icon.ico" for p in root.iterdir()):
        app["icon"] = "icon.ico"
    if "icon" in app:
        icon = resolve_relative_file(root, relative_parts(app["icon"], "app.icon"), "app.icon")
        if icon.suffix.lower() not in (".png", ".ico"):
            raise PackError("app.icon must be a project-relative PNG or ICO path")
        read_icon(icon)

    payload = raw.get("layout") == "payload"
    optional_launch = ("cwd", "exec") if payload else ("cwd", "args")
    launch = closed_object(raw["launch"], "launch", ("exe",), optional_launch)
    if launch.get("args", []) != []:
        raise PackError("launch.args must be omitted or [] until runtime quoting is supported")
    exe_request = drive_parts(launch["exe"], "launch.exe")
    mount = None
    if payload:
        mount = drive_parts(launch["cwd"], "launch.cwd", directory=True)
        if mount[0] != "D" or tuple(map(name_key, exe_request[:len(mount)])) != tuple(map(name_key, mount)):
            raise PackError("exe must be inside the D: game directory (cwd)")
    files, dirs, overlays = scan_drives(root, mount)
    file_index = {tuple(map(name_key, path)): path for path in files}
    exe = file_index.get(tuple(map(name_key, exe_request)))
    if not exe or Path(exe[-1]).suffix.lower() != ".exe":
        raise PackError("launch.exe must point to a packaged .exe file")
    # Check canonical disk spelling too, so case-insensitive lookup cannot change quoting semantics.
    drive_parts(windows_path(exe), "launch.exe")
    machine = validate_pe(files[exe])
    icon_source = icon.relative_to(root).as_posix() if icon is not None else game_icon(files[exe])[1]
    cwd = exe[:-1]
    if "cwd" in launch:
        cwd_request = drive_parts(launch["cwd"], "launch.cwd", directory=True)
        cwd = dirs.get(tuple(map(name_key, cwd_request)))
        if not cwd:
            raise PackError("launch.cwd must be a packaged directory containing a file (possibly nested)")
        drive_parts(windows_path(cwd), "launch.cwd", directory=True)

    if "packId" in raw:
        pack_id = raw["packId"]
        if not isinstance(pack_id, str) or not PACK_ID.fullmatch(pack_id):
            raise PackError("packId must match [a-z0-9][a-z0-9._-]{0,95}")
    else:
        identity = json.dumps([app["id"], app["name"], name_key(windows_path(exe))], ensure_ascii=False, separators=(",", ":"))
        pack_id = hashlib.sha256(identity.encode("utf-8")).hexdigest()
    metadata = {
        "schemaVersion": 1,
        "packId": pack_id,
        "app": {**app, "icon": icon_source},
        "launch": {"exe": windows_path(exe), "cwd": windows_path(cwd), "args": []},
    }
    if "exec" in launch:
        command = launch["exec"]
        # Resolve a single packaged filename before deciding whether cmd.exe is needed.
        simple = re.fullmatch(r'(?:"([^"]+)"|([^\s"]+))', command)
        entry = None
        if simple and (simple[1] or simple[2]).lower().endswith((".exe", ".bat", ".cmd")):
            path = game_path(simple[1] or simple[2], windows_path(cwd), "exec")
            entry = file_index.get(tuple(map(name_key, path)))
            if not entry or entry[:len(cwd)] != cwd:
                raise PackError("exec must point to a packaged file inside game/")
        if entry != exe:
            metadata["launch"]["exec"] = command
    if "registry" in raw:
        metadata["registry"] = registry_entries(raw["registry"])
    if mount is not None:
        metadata["layout"] = "payload"
        metadata["controls"] = raw["controls"]
        exports = export_directories(raw["exports"], cwd)
        for entry in exports:
            path = tuple(map(name_key, entry["path"].split("/")))
            if any(path[:i] in file_index for i in range(2, len(path) + 1)):
                raise PackError(f"exports.json must point to directories: {entry['path']}")
        if exports:
            metadata["exports"] = exports
    if overlays:
        metadata["overlays"] = ["/".join(parts) for parts in sorted(overlays)]
    detected_exe_sha256 = None
    if "runtime" in raw:
        runtime = closed_object(raw["runtime"], "runtime", (), ("profile", "screenSize", "presentFlipInvert", "tuning", "box64"))
        # Never override an author's wrapper or use the version-specific EXE patch here.
        if mount is not None and machine == 0x14c and "tuning" not in runtime:
            profile = pack_classic.detect_renderer(files[exe])
            if profile:
                detected_exe_sha256 = profile.sha256
                if profile.screen_size and "screenSize" not in runtime:
                    runtime = {**runtime, "screenSize": profile.screen_size}
                if profile.native_fullscreen and profile.screen_size and runtime.get("screenSize") == profile.screen_size:
                    runtime = {**runtime, "nativeFullscreen": True}
                if exe[:-1] == cwd and not any(name_key(p.name) in ("ddraw.dll", "d3dim700.dll")
                                              for p in files[exe].parent.iterdir()):
                    runtime = {"tuning": pack_classic.GLES, "box64": "scan", "presentFlipInvert": "auto", **runtime}
        if runtime.get("profile", PROFILE) != PROFILE:
            raise PackError(f"runtime.profile must be {PROFILE}")
        metadata["runtime"] = {"profile": PROFILE}
        if (mount is not None and machine == 0x14c and exe[:-1] == cwd
                and "tuning" not in raw["runtime"]):
            local = {name_key(k[-1]): v for k, v in files.items() if k[:-1] == cwd}
            dx11 = pack_dx11.detect(files[exe], local, detected_exe_sha256 is not None)
            if dx11 is not None:
                metadata["runtime"]["dx11"] = dx11
        if runtime.get("nativeFullscreen"):
            metadata["runtime"]["nativeFullscreen"] = True
        if "box64" in runtime:
            if runtime["box64"] not in pack_runtime.BOX64_VARIANTS or machine != 0x14c:
                raise PackError('box64 must be "cmp" or "scan" with a 32-bit x86 executable')
            pack_runtime.cmp_runtime(app["id"], runtime["box64"])
            metadata["runtime"]["box64"] = runtime["box64"]
        if "tuning" in runtime:
            if runtime["tuning"] not in ("default", "pvz-classic", pack_classic.PRESET, pack_classic.RENDERER, pack_classic.GLES):
                raise PackError("unknown runtime.tuning")
            metadata["runtime"]["tuning"] = runtime["tuning"]
        if 'presentFlipInvert' in runtime:
            if type(runtime['presentFlipInvert']) is not bool and runtime['presentFlipInvert'] != 'auto':
                raise PackError('runtime.presentFlipInvert must be a boolean or "auto"')
            metadata['runtime']['presentFlipInvert'] = runtime['presentFlipInvert']
        if "screenSize" in runtime:
            screen = runtime["screenSize"]
            match = re.fullmatch(r"([1-9][0-9]{0,3})x([1-9][0-9]{0,3})", screen) if isinstance(screen, str) else None
            if not match or max(map(int, match.groups())) > 8192:
                raise PackError("runtime.screenSize must be WIDTHxHEIGHT with each dimension in 1..8192")
            metadata["runtime"]["screenSize"] = screen
    tuning = metadata.get('runtime', {}).get('tuning')
    if tuning in (pack_classic.PRESET, pack_classic.RENDERER, pack_classic.GLES):
        dll = exe[:-1] + ('ddraw.dll',)
        key = tuple(map(name_key, dll))
        if (mount is None or exe[:-1] != cwd or key in file_index or key in dirs
                or any(name_key(p.name) == 'ddraw.dll' for p in files[exe].parent.iterdir())):
            raise PackError(f"{tuning} requires a dedicated game directory without ddraw.dll")
        if tuning in (pack_classic.RENDERER, pack_classic.GLES):
            if machine != 0x14c:
                raise PackError(f"{tuning} requires a 32-bit x86 executable")
            client = next((p for k, p in files.items() if k[:-1] == exe[:-1] and name_key(k[-1]) == "gdi42.dll"), None)
            if tuning == pack_classic.GLES and client and pack_classic.legacy_d3d7(client):
                if any(name_key(p.name) == "d3dim700.dll" for p in files[exe].parent.iterdir()):
                    raise PackError("Legacy D3D7 support conflicts with an existing d3dim700.dll")
                # This client also loads absolute system paths. Two ddraw instances
                # split the device state, so deploy this pair only via Wine setup.
                metadata["runtime"]["legacyD3D7"] = pack_classic.legacy_modules()
                metadata["runtime"].pop("dx11", None)
            else:
                files[dll] = pack_classic.renderer_module(tuning)
        else:
            pack_classic.verify(file_sha256(files[exe]), pack_classic.ORIGINAL, 'game EXE')
            files[dll] = pack_classic.modules()[1]
    # Only ship PanVK when a real classic renderer and a DX11 switch are both present.
    if tuning == pack_classic.GLES and metadata["runtime"].get("dx11", {}).get("config"):
        pack_panvk.runtime_bytes()
        metadata["runtime"]["dx11"]["panvk"] = True
    return Pack(metadata, icon, files, detected_exe_sha256, control_icons, load_tips(root) if payload else [])


def android_string(text):
    # AAPT's double-quoted literal preserves whitespace and treats @/? as text.
    text = text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return '"' + text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;") + '"'


def stage_pack(pack, generated):
    assets = generated / "assets" / "packaged"
    blobs = assets / "blobs"
    blobs.mkdir(parents=True)
    for name, source in PACK_NOTICES.items():
        shutil.copyfile(source, assets / name)
    manifest = []
    app = dict(pack.metadata["app"])
    tuning = pack.metadata.get('runtime', {}).get('tuning')
    optimized = tuning == pack_classic.PRESET
    renderer = tuning in (pack_classic.RENDERER, pack_classic.GLES)
    box64_variant = pack.metadata.get("runtime", {}).get("box64")
    icon_data = None
    for parts, source in sorted(pack.files.items(), key=lambda item: "/".join(item[0])):
        # Keep Windows names in JSON. AGP's ZIP writer can omit the UTF-8 flag
        # for non-ASCII asset names; hex blob names also avoid asset ignore rules.
        dest = generated / "staged-file"
        digest = hashlib.sha256()
        size = 0
        if not stat.S_ISREG(node_mode(source)):
            raise PackError(f"input changed while staging: {source}")
        with source.open("rb") as reader, dest.open("xb") as writer:
            for data in iter(lambda: reader.read(1024 * 1024), b""):
                writer.write(data)
                digest.update(data)
                size += len(data)
        if windows_path(parts) == pack.metadata["launch"]["exe"]:
            machine = validate_pe(dest)
            if pack.detected_exe_sha256 and digest.hexdigest() != pack.detected_exe_sha256:
                raise PackError("auto-detected EXE changed while staging")
            if box64_variant and machine != 0x14c:
                raise PackError(f'Box64 {box64_variant} requires a 32-bit x86 executable')
            if renderer and machine != 0x14c:
                raise PackError(f"{tuning} requires a 32-bit x86 executable")
            if pack.icon is None:
                icon_data, app["icon"] = game_icon(dest)
            if optimized:
                data = pack_classic.optimize(dest.read_bytes())
                dest.write_bytes(data)
                size, digest = len(data), hashlib.sha256(data)
        elif optimized and source == pack_classic.MODULES / 'ddraw.dll':
            pack_classic.verify(digest.hexdigest(), pack_classic.DLL, 'ddraw.dll')
        elif renderer and source == pack_classic.renderer_spec(tuning)[0]:
            if digest.hexdigest() != pack_classic.renderer_spec(tuning)[1]:
                raise PackError(f"{tuning}: renderer DLL changed while staging")
        sha256 = digest.hexdigest()
        blob = blobs / sha256
        if blob.exists():
            if blob.stat().st_size != size:
                raise PackError("payload SHA-256 collision with unequal sizes")
            dest.unlink()
        else:
            dest.rename(blob)
        manifest.append({"path": "/".join(parts), "sha256": sha256, "size": size})
    document = {**pack.metadata, "app": app, "files": manifest}
    if document.get("runtime", {}).get("dx11", {}).get("panvk"):
        pack_panvk.stage(assets / "panvk")
    for digest, image in pack.control_icons.items():
        (assets / "controls").mkdir(exist_ok=True)
        (assets / "controls" / (digest + ".png")).write_bytes(image)
    if "legacyD3D7" in document.get("runtime", {}):
        if pack_classic.legacy_modules(blobs) != document["runtime"]["legacyD3D7"]:
            raise PackError("Legacy D3D7 modules changed while staging")
    if box64_variant:
        image, notice = pack_runtime.cmp_runtime(app["id"], box64_variant)
        digest = hashlib.sha256(image).hexdigest()
        (blobs / digest).write_bytes(image)
        (assets / "BOX64-LICENSE.txt").write_bytes(notice)
        document["runtime"] = {**pack.metadata["runtime"],
                               "box64Binary": {"size": len(image), "sha256": digest}}
    (assets / "pack.json").write_bytes((json.dumps(document, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    values = generated / "res" / "values"
    icons = generated / "res" / "drawable-nodpi"
    values.mkdir(parents=True)
    icons.mkdir(parents=True)
    label = android_string(app["name"])
    launcher = android_string(app.get("shortName", app["name"]))
    tips = "".join(f"        <item>{android_string(tip)}</item>\n" for tip in pack.tips)
    has_exports = "true" if document.get("exports") else "false"
    branding = (f'<resources>\n'
                f'    <string name="pack_app_name" translatable="false">{label}</string>\n'
                f'    <string name="pack_launcher_name" translatable="false">{launcher}</string>\n'
                f'    <string-array name="pack_loading_tips" translatable="false">\n'
                f'{tips}    </string-array>\n'
                f'    <bool name="pack_has_exports">{has_exports}</bool>\n'
                f'</resources>\n')
    (values / "pack_branding.xml").write_bytes(branding.encode("utf-8"))
    if pack.icon is not None:
        if not stat.S_ISREG(node_mode(pack.icon)):
            raise PackError("app.icon changed while staging")
        icon_data = read_icon(pack.icon)
    if icon_data is None:
        raise PackError("launch.exe was not staged for icon extraction")
    (icons / "pack_app_icon.png").write_bytes(icon_data)
    return document


def verify_apk(apk, generated, document, runtime_hashes=None):
    pack_asset = "assets/packaged/pack.json"
    expected = {"assets/packaged/blobs/" + item["sha256"]: item for item in document["files"]}
    if document.get("runtime", {}).get("dx11", {}).get("panvk"):
        for name in pack_panvk.FILES:
            source = generated / "assets/packaged/panvk" / name
            expected["assets/packaged/panvk/" + name] = {"size": source.stat().st_size, "sha256": file_sha256(source)}
    for button in document.get("controls", {}).get("customs", []):
        if "icon" in button:
            item = button["icon"]
            expected["assets/packaged/controls/" + item["sha256"] + ".png"] = item
    for item in document.get("runtime", {}).get("legacyD3D7", {}).values():
        expected["assets/packaged/blobs/" + item["sha256"]] = item
    for name, source in PACK_NOTICES.items():
        expected["assets/packaged/" + name] = {"sha256": file_sha256(source), "size": source.stat().st_size}
    if document.get("runtime", {}).get("box64") in pack_runtime.BOX64_VARIANTS:
        binary = document["runtime"]["box64Binary"]
        expected["assets/packaged/blobs/" + binary["sha256"]] = binary
        expected["assets/packaged/BOX64-LICENSE.txt"] = {
            "sha256": pack_runtime.CMP_LICENSE, "size": (generated / "assets/packaged/BOX64-LICENSE.txt").stat().st_size}
    with zipfile.ZipFile(apk) as archive:
        if (archive.namelist().count(pack_asset) != 1
                or archive.read(pack_asset) != (generated / pack_asset).read_bytes()):
            raise PackError("APK contains stale or incorrect packaged/pack.json")
        launcher = 'assets/packaged/pack-launch.exe'
        if (generated / launcher).is_file():
            data = (generated / launcher).read_bytes()
            expected[launcher] = {'sha256': hashlib.sha256(data).hexdigest(), 'size': len(data)}
        experiment = 'assets/packaged/runtime-experiment.json'
        if runtime_hashes is not None:
            if (archive.namelist().count(experiment) != 1
                    or archive.read(experiment) != (generated / experiment).read_bytes()):
                raise PackError('APK does not contain the expected experimental marker')
            for name, checksum in runtime_hashes.items():
                entry = 'assets/' + name
                if archive.namelist().count(entry) != 1:
                    raise PackError(f'APK must contain exactly one relocated runtime archive: {entry}')
                with archive.open(entry) as stream:
                    sha = hashlib.sha256()
                    for chunk in iter(lambda: stream.read(1 << 20), b''):
                        sha.update(chunk)
                if sha.hexdigest() != checksum:
                    raise PackError(f'APK runtime archive mismatch: {entry}')
        seen = set()
        for member in archive.infolist():
            name = member.filename
            if (member.is_dir() or not name.startswith("assets/packaged/") or name == pack_asset
                    or (runtime_hashes is not None and name == experiment)):
                continue
            spec = expected.get(name)
            if not spec or name in seen or member.file_size != spec["size"]:
                raise PackError(f"APK contains an unexpected, duplicate, or incorrect pack asset: {name}")
            with archive.open(member) as stream:
                digest = hashlib.sha256()
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            if digest.hexdigest() != spec["sha256"]:
                raise PackError(f"APK asset bytes do not match pack manifest: {name}")
            seen.add(name)
        if seen != expected.keys():
            raise PackError(f"APK is missing pack assets: {', '.join(sorted(expected.keys() - seen)[:5])}")


def assembled_apk(gradle_root, variant, app):
    artifacts = gradle_root / "app" / "build" / "outputs" / "apk" / variant
    info = json.loads((artifacts / "output-metadata.json").read_text(encoding="utf-8"))
    elements = info.get("elements", [])
    element = elements[0] if len(elements) == 1 else {}
    apk_name = element.get("outputFile", "")
    if (info.get("applicationId") != app["id"] or info.get("variantName") != variant
            or element.get("versionCode") != app["versionCode"] or element.get("versionName") != app["versionName"]
            or not isinstance(apk_name, str) or not apk_name.endswith(".apk")
            or "/" in apk_name or "\\" in apk_name):
        raise PackError("expected one APK matching the staged pack's variant and version")
    apk = artifacts / apk_name
    if not stat.S_ISREG(node_mode(apk)):
        raise PackError("Gradle APK output is not a regular file")
    return apk


def experimental_runtime_profile(candidate):
    directory_path(candidate)
    profile = json.loads(resolve_relative_file(candidate, ('relocation.json',), 'relocation report').read_text(encoding='utf-8'))
    package = profile.get('applicationId') if isinstance(profile, dict) else None
    alias = pack_runtime.alias_for(package)
    if (profile.get('schemaVersion') != 1 or profile.get('status') != 'unverified-runtime-candidate'
            or profile.get('expectedRuntimeAlias') != alias
            or profile.get('aliasTargetRelative') != 'files/rootfs'):
        raise PackError('unsupported experimental runtime report')
    return profile


def stage_experimental_runtime(candidate, generated, repo, allowed_id):
    # Verify the compiled package ID and never mix default and candidate assets.
    if candidate is None:
        candidate = generated / 'auto-candidate'
        subprocess.run([sys.executable, str(repo / 'scripts/stage-runtime-relocation.py'),
                        str(repo / 'winlator/app/src/main/assets'), str(candidate),
                        '--application-id', allowed_id], check=True)
    profile = experimental_runtime_profile(candidate)
    if profile['applicationId'] != allowed_id:
        raise PackError('runtime candidate app ID differs from the game manifest')
    source = candidate / 'assets'
    directory_path(source)
    expected = {}
    if not isinstance(profile.get('archives'), list):
        raise PackError('invalid relocation archive list')
    for row in profile['archives']:
        if not isinstance(row, dict):
            raise PackError('invalid relocation archive entry')
        path = row['asset']
        parts = relative_parts(path, 'experimental runtime archive path')
        original = resolve_relative_file(repo / 'winlator/app/src/main/assets', parts, 'original runtime archive')
        relocated = resolve_relative_file(source, parts, 'relocated runtime archive')
        signature = row['outputSha256']
        if path in expected or file_sha256(original) != row['sourceSha256'] or file_sha256(relocated) != signature:
            raise PackError(f'experimental runtime archive mismatch: {path}')
        expected[path] = signature
    if expected.keys() != pack_runtime.PINNED.keys() or (source / 'packaged').exists():
        raise PackError('experimental runtime archive set is incomplete or conflicts with the game payload')
    snapshot = generated / 'runtime-input'
    shutil.copytree(source, snapshot / 'assets', symlinks=True)
    subprocess.run([sys.executable, str(repo / 'scripts/stage-runtime-relocation.py'),
                    str(repo / 'winlator/app/src/main/assets'), str(snapshot),
                    '--application-id', allowed_id, '--verify-existing'], check=True)
    subprocess.run([sys.executable, str(repo / 'scripts/audit-runtime-paths.py'), str(snapshot / 'assets'),
                    '--fail-on-foreign', '--allow-package', allowed_id, '--allow-package', 'com.termux', '--json'],
                   check=True, stdout=subprocess.DEVNULL)
    (snapshot / 'assets').rename(generated / 'runtime-assets')
    marker = {'schemaVersion': 1, 'applicationId': allowed_id, 'expectedRuntimeAlias': profile['expectedRuntimeAlias']}
    (generated / 'assets/packaged/runtime-experiment.json').write_text(json.dumps(marker), encoding='utf-8')
    return expected


def file_sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def build_pack(repo, pack, variant, output, runtime_candidate=None, signing_file=None, previous=None):
    app = pack.metadata['app']
    custom = app['id'] != APP_ID
    tools = pack_android.discover(repo, custom)
    gradle_options = {}
    certificate = history = None
    if variant == 'release':
        env = pack_signing.release_env(repo, signing_file)
        certificate = pack_android.signing_certificate(tools, env)
        history = release_history(repo, app)
        pack_output.check_history(history, app, certificate)
        gradle_options['env'] = env
    if previous:
        pack_output.check_upgrade(previous, app, certificate)
    gradle_root = repo / "winlator"
    staging_root = gradle_root / "app" / "build" / "generated" / "pack-game"
    staging_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="input-", dir=staging_root) as temp:
        generated = Path(temp)
        metadata = stage_pack(pack, generated)
        launch_helper = repo / 'scripts/pack-smoke/pack-launch.exe'
        validate_pe(launch_helper)
        shutil.copyfile(launch_helper, generated / 'assets/packaged/pack-launch.exe')
        runtime_hashes = None
        if custom:
            runtime_hashes = stage_experimental_runtime(runtime_candidate, generated, repo, metadata['app']['id'])
        wrapper = gradle_root / ("gradlew.bat" if os.name == "nt" else "gradlew")
        subprocess.run([str(wrapper), ":app:assemble" + variant.capitalize(),
                        "-PgamePackDir=" + generated.relative_to(gradle_root).as_posix(),
                        "-PgamePackVariant=" + variant], cwd=gradle_root, check=True, **gradle_options)
        apk = assembled_apk(gradle_root, variant, metadata["app"])
        # Verify the exact snapshot that will be published, not a shared Gradle
        # output that another build may replace between verification and copy.
        snapshot = generated / "assembled.apk"
        shutil.copyfile(apk, snapshot)
        verify_apk(snapshot, generated, metadata, runtime_hashes)
        identity = pack_android.inspect_apk(tools, snapshot)
        pack_android.check_identity(identity, app, certificate)
        libraries = pack_android.verify_alignment(tools, snapshot)
        pack_output.publish(repo, snapshot, output, identity, variant, metadata["packId"],
                            file_sha256(snapshot), libraries, history)
        print("Verified 16 KB alignment: ARM64 ELF LOAD/RELRO and APK ZIP")
        print(f"Verified signer SHA-256: {identity['certificateSha256']}")


def release_history(repo, app):
    return repo / '.packager/releases' / (app['id'] + '.json')


def init_pack(argv):
    parser = argparse.ArgumentParser(prog="pack-game.py init", description="Create pack.json without overwriting files")
    parser.add_argument("project", type=Path)
    parser.add_argument("--app-id", help="stable Android application ID (default: new isolated ID)")
    parser.add_argument("--name", help="display name (default: project directory name)")
    parser.add_argument("--exe", help="game filename, e.g. PlantsVsZombies.exe (absolute path only with --layout drives)")
    parser.add_argument("--layout", choices=("app", "drives"), default="app",
                        help="app creates game/ and overlay/ beside pack.json; drives creates a C:/D: project")
    args = parser.parse_args(argv)
    root = Path(os.path.abspath(args.project))
    pack_id = uuid.uuid4().hex
    package = args.app_id if args.app_id is not None else "game.p" + pack_id[:16]
    if package != APP_ID:
        pack_runtime.alias_for(package)
    name = safe_text(args.name if args.name is not None else root.name, "app.name")
    root.mkdir(parents=True, exist_ok=True)
    directory_path(root)
    if any(name_key(p.name) == "pack.json" for p in root.iterdir()):
        raise PackError("pack.json already exists")
    compact = args.layout == "app"
    if compact and any(name_key(p.name) in {"registry.json", "controls.json", "exports.json", "tips.json", "game", "overlay", "c", "d"}
                       for p in root.iterdir()):
        raise PackError("app inputs already exist, refusing to replace them")
    files = {} if compact else scan_drives(root)[0]
    entries = [windows_path(parts) for parts in files if parts[-1].lower().endswith(".exe")]
    if not args.exe and len(entries) > 1:
        raise PackError("multiple executables, select one with --exe D:/Game/Game.exe")
    default_exe = "Game.exe" if compact else "D:/Game.exe"
    exe = args.exe or (entries[0] if entries else default_exe)
    parts = ("D", "PvZ", game_exe_name(exe, "--exe")) if compact else drive_parts(exe, "--exe")
    if not parts[-1].lower().endswith(".exe"):
        raise PackError("--exe must end with .exe")
    if compact:
        config = {"name": name, "id": package, "version": "1.0.0", "exe": exe}
        (root / "game").mkdir()
        (root / "overlay").mkdir()
        for filename in ("registry.json", "exports.json", "tips.json"):
            (root / filename).write_text("[]\n", encoding="utf-8")
        (root / "controls.json").write_text(json.dumps(DEFAULT_CONTROLS, indent=2) + "\n", encoding="utf-8")
    else:
        config = {"schemaVersion": 1, "packId": pack_id,
                  "app": {"id": package, "name": name, "versionName": "1.0.0"},
                  "launch": {"exe": windows_path(parts)}}
        (root / parts[0]).mkdir(exist_ok=True)
        (root / "overlay").mkdir(exist_ok=True)
    with (root / "pack.json").open("x", encoding="utf-8") as stream:
        json.dump(config, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(f"Created {root / 'pack.json'} (app.id={package}). Entry: {windows_path(parts)}")
    if not entries:
        print("Copy the game into game/." if compact else
              "Copy the game into the drive directory and confirm launch.exe before building.")
    return 0


def output_path(repo, root, requested, app, variant):
    if requested:
        output = Path(os.path.abspath(requested))
    else:
        version = name_check(app['versionName'], "versionName for automatic output (or pass --output)")
        filename = name_check(f"{app['id']}-{version}-{variant}.apk", "output filename")
        output = repo / 'output' / app['id'] / version / filename
    if (output.suffix.lower() != ".apk" or output.is_relative_to(root)
            or output.is_relative_to(repo / "winlator/app/src")
            or any(p.exists() or p.is_symlink() for p in pack_output.paths(output))):
        raise PackError("--output must be a new .apk file outside the input and Android source trees; "
                        "APK and report files cannot already exist")
    if not requested:
        for parent in (repo / 'output', output.parent.parent, output.parent):
            parent.mkdir(exist_ok=True)
            directory_path(parent)
    directory_path(output.parent)
    return output


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["init"]:
        try:
            return init_pack(argv[1:])
        except (ValueError, OSError) as exc:
            print(f"pack-game init: {exc}", file=sys.stderr)
            return 1
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path, nargs="?", default=Path(__file__).resolve().parent.parent / "app",
                        help="directory containing pack.json (default: repository app/)")
    parser.add_argument("--version", metavar="SEMVER", help="replace pack.json versions with this versionName and an automatic versionCode (e.g. 1.2.3)")
    parser.add_argument("--version-code", type=int, help="override Android versionCode (1..2100000000); use increasing codes for repeated prereleases or builds")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--validate-only", action="store_true", help="validate input, without staging or running Gradle")
    mode.add_argument("--output", type=Path, help="new .apk path (default: output/ID/VERSION/ID-VERSION-VARIANT.apk)")
    parser.add_argument("--previous-apk", type=Path, help="verify upgrade from an existing signed release APK")
    parser.add_argument("--variant", choices=("debug", "release"), default="debug", help="Gradle build variant (default: debug; release needs Android signing variables)")
    parser.add_argument('--runtime-candidate', type=Path, help='reuse a locally relocated runtime (default: automatically relocate for custom app.id)')
    parser.add_argument('--signing-env', type=Path, help='optional dotenv file for release (default: repository .env)')
    args = parser.parse_args(argv)
    try:
        root = Path(os.path.abspath(args.project))
        repo = Path(__file__).resolve().parent.parent
        if root == repo:
            root = repo / "app"
        if args.signing_env and (args.validate_only or args.variant != 'release'):
            raise PackError('--signing-env is only used to build release APKs')
        if args.previous_apk and args.variant != "release":
            raise PackError("--previous-apk requires --variant release")
        expected_id = experimental_runtime_profile(args.runtime_candidate)['applicationId'] if args.runtime_candidate else None
        pack = validate_pack(root, expected_id, version=args.version, version_code=args.version_code)
        app = pack.metadata["app"]
        runtime = pack.metadata.get("runtime", {})
        if pack.detected_exe_sha256:
            print(f"Detected PvZ DirectDraw. Desktop={runtime.get('screenSize', '1080x600')} "
                  f"preset={runtime.get('tuning', 'default')} box64={runtime.get('box64', 'builtin')}")
        if "legacyD3D7" in runtime:
            print("Detected legacy D3D7 font renderer. Using the Wine SysWOW64 compatibility pair.")
        if runtime.get("dx11", {}).get("panvk"):
            print("Bundled PanVK for Mali-G925 (4 KiB pages), without automatic renderer fallback.")
        if "dx11" in runtime:
            print("Detected D3D11 device creation. Turnip + DXVK on compatible Adreno GPUs. "
                  f"Switch: {runtime['dx11'].get('config', 'direct import')}")
        previous = None
        if args.variant == "release":
            pack_output.check_history(release_history(repo, app), app)
            if args.previous_apk:
                previous = pack_android.inspect_apk(pack_android.discover(repo), args.previous_apk)
                pack_output.check_upgrade(previous, app)
        version_info = f"versionName={app['versionName']} versionCode={app['versionCode']}"
        if args.version and args.version_code is None and ("-" in args.version or "+" in args.version):
            print("Note: automatic codes do not distinguish prerelease labels or build metadata. "
                  "Use --version-code for successive builds of the same core version.", file=sys.stderr)
        if args.validate_only:
            if args.runtime_candidate:
                with tempfile.TemporaryDirectory() as tmp:
                    generated = Path(tmp)
                    (generated / 'assets/packaged').mkdir(parents=True)
                    stage_experimental_runtime(args.runtime_candidate, generated, repo, app["id"])
            elif app["id"] != APP_ID:
                for path, expected in pack_runtime.PINNED.items():
                    if file_sha256(repo / "winlator/app/src/main/assets" / path) != expected:
                        raise PackError(f"unsupported runtime input at {path}")
                print("Custom ID: pinned inputs verified. Relocation runs at build time (zstd, primary user only).")
            print(f"Valid pack {pack.metadata['packId']} ({len(pack.files)} files) app.id={app['id']} {version_info} icon={app['icon']}")
        else:
            output = output_path(repo, root, args.output, app, args.variant)
            build_pack(repo, pack, args.variant, output, args.runtime_candidate, args.signing_env, previous)
            if app['id'] != APP_ID:
                print('WARNING: isolated experimental runtime APK; primary user only, device boot is not verified')
            print(f"APK: {output} ({version_info})")
    except (ValueError, OSError, zipfile.BadZipFile, KeyError, RecursionError, subprocess.CalledProcessError) as exc:
        print(f"pack-game: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
