"""Host-only tests: python -B -m unittest discover -s scripts -p test_pack_game.py -v"""

import hashlib
import importlib.util
import io
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET
import zipfile
import zlib


SCRIPT = Path(__file__).with_name("pack-game.py")
SPEC = importlib.util.spec_from_file_location("pack_game", SCRIPT)
packer = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = packer
SPEC.loader.exec_module(packer)


def png_chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def png_bytes():
    return (b"\x89PNG\r\n\x1a\n" + png_chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0))
            + png_chunk(b"IDAT", zlib.compress(b"\0\xff\0\0\xff")) + png_chunk(b"IEND", b""))


def executable_bytes():
    data = bytearray(64 + 24 + 224 + 40)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 60, 64)
    struct.pack_into("<4sHHIIIHHH", data, 64, b"PE\0\0", 0x14c, 1, 0, 0, 0, 224, 2, 0x10b)
    return data


def canvas_bytes(w, h):
    pushes = struct.pack("<BIBI", 0x68, h, 0x68, w) * 6
    stores = (b"\xc7\x44\x24\x30" + struct.pack("<I", w)
              + b"\xc7\x44\x24\x34" + struct.pack("<I", h)) * 3
    return pushes, stores


def linked_image(dll, symbol):
    """One section with a PE32 import descriptor, lookup table and named import."""
    data = executable_bytes() + bytearray(512)
    base = len(data) - 512
    struct.pack_into('<III', data, base - 40 + 12, 0x1000, 512, base)
    struct.pack_into('<5I', data, 88 + 92, 16, 0, 0, 0x1000, 40)
    struct.pack_into('<I8xII', data, base, 0x1040, 0x1080, 0x1040)
    struct.pack_into('<I', data, base + 64, 0x10c0)
    data[base+128:base+128+len(dll)] = dll
    data[base+194:base+194+len(symbol)] = symbol
    return data


class PackGameTest(unittest.TestCase):
    def test_panvk_bundle_matches_device_runtime(self):
        source = SCRIPT.parents[1] / "winlator/app/src/main/java/com/pvzhe/hybrid/PanVkRuntime.java"
        fields = source.read_text(encoding="utf-8").split("String[] FILES = {", 1)[1].split("};", 1)[0]
        expected = set(re.findall(r'"([^"]+)"', fields))
        with zipfile.ZipFile(io.BytesIO(packer.pack_panvk.runtime_bytes())) as archive:
            self.assertEqual(set(archive.namelist()), expected | {"NOTICE.txt"})
            for name in expected:
                elf = archive.read(name)
                self.assertEqual(elf[:6], b"\x7fELF\x02\x01")
                self.assertEqual(struct.unpack_from("<H", elf, 18)[0], 183)  # EM_AARCH64

    def test_panvk_offline_checksum(self):
        module = packer.pack_panvk
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "panvk"
            module.stage(target)
            self.assertEqual(set(p.name for p in target.iterdir()), set(module.FILES))
            probe = (target / "probe").read_bytes()
            self.assertTrue(probe.startswith(b"\x7fELF"))
            # A cached fill-only executable would pass the ELF checks above.
            for symbol in (b"vkCmdDraw", b"vkCmdCopyImageToBuffer", b"vkGetMemoryFdKHR"):
                self.assertIn(symbol + b"\0", probe)
            self.assertGreaterEqual(probe.count(struct.pack("<I", 0x07230203)), 2)  # SPIR-V
            with patch.object(module, "ARCHIVE", target / "NOTICE.txt"):
                with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                    module.runtime_bytes()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.root = self.temp / "Input Game"
        self.game = self.root / "D" / "游戏 Files"
        self.game.mkdir(parents=True)
        self.exe = self.game / "Game.EXE"
        self.exe.write_bytes(executable_bytes())
        (self.game / ".game-data").write_bytes(b"Game data\0")
        (self.root / "C").mkdir()
        (self.root / "C" / "override.ini").write_bytes(b"overlay")
        (self.root / "icon.png").write_bytes(png_bytes())
        self.config = {
            "schemaVersion": 1,
            "app": {"id": "com.winlator", "name": ' @游戏 <& "test" \\ it\'s ', "icon": "ICON.PNG",
                    "versionCode": 1, "versionName": "1.0"},
            "launch": {"exe": r"d:\游戏 Files\game.exe"},
            "runtime": {"profile": "wined3d-gladio", "screenSize": "1024x768"},
        }
        self.write_config()

    def write_config(self):
        (self.root / "pack.json").write_text(json.dumps(self.config), encoding="utf-8")

    def test_optional_box64_cmp_is_pinned_and_separate_from_the_game(self):
        self.check_optional_box64("cmp", "CMP_ARCHIVE", "CMP_ELF")

    def test_optional_box64_scan_is_pinned_and_separate_from_the_game(self):
        self.check_optional_box64("scan", "SCAN_ARCHIVE", "SCAN_ELF")

    def check_optional_box64(self, variant, archive_attr, elf_attr):
        stock = self.temp / "stock"
        stock_doc = packer.stage_pack(packer.validate_pack(self.root), stock)
        self.assertNotIn("box64Binary", stock_doc["runtime"])
        self.assertFalse((stock / "assets/packaged/BOX64-LICENSE.txt").exists())
        self.config["runtime"]["box64"] = variant
        self.write_config()
        out = self.temp / variant
        pack = packer.validate_pack(self.root)
        doc = packer.stage_pack(pack, out)
        self.assertEqual(doc["files"], stock_doc["files"])
        self.assertNotIn("box64Binary", pack.metadata["runtime"])
        spec = doc["runtime"]["box64Binary"]
        self.assertEqual(doc["runtime"]["box64"], variant)
        self.assertEqual(spec["sha256"], getattr(packer.pack_runtime, elf_attr))
        image = out / "assets/packaged/blobs" / spec["sha256"]
        self.assertEqual(spec["size"], image.stat().st_size)
        self.assertEqual(image.read_bytes()[:4], b"\x7fELF")
        apk = self.temp / (variant + ".apk")
        def assemble():
            with zipfile.ZipFile(apk, "w") as z:
                for f in (out / "assets").rglob("*"):
                    if f.is_file():
                        z.write(f, f.relative_to(out).as_posix())
        assemble()
        packer.verify_apk(apk, out, doc)
        with image.open("r+b") as stream:
            stream.write(b"X")
        assemble()
        with self.assertRaisesRegex(ValueError, "asset bytes"):
            packer.verify_apk(apk, out, doc)
        image.unlink()
        assemble()
        with self.assertRaises(ValueError):
            packer.verify_apk(apk, out, doc)
        with patch.object(packer.pack_runtime, archive_attr, "0" * 64):
            with self.assertRaisesRegex(ValueError, "archive"):
                packer.validate_pack(self.root)
        with patch.object(packer.pack_runtime, elf_attr, "0" * 64):
            with self.assertRaisesRegex(ValueError, "executable"):
                packer.validate_pack(self.root)

    def test_cmp_custom_id_and_input_guards(self):
        runtime = packer.pack_runtime
        package = "org.example.test"
        image, _ = runtime.cmp_runtime(package)
        alias = runtime.alias_for(package).encode()
        self.assertEqual(image.count(alias + b"/lib/ld-linux-aarch64.so.1\0"), 1)
        self.assertNotIn(runtime.OLD.encode(), image)
        self.assertEqual(hashlib.sha256(image.replace(alias, runtime.OLD.encode())).hexdigest(), runtime.CMP_ELF)
        with self.assertRaisesRegex(ValueError, "variant"):
            runtime.cmp_runtime(package, "../scan")
        for invalid in ("custom", "../scan", "", None, True):
            self.config["runtime"]["box64"] = invalid
            self.write_config()
            with self.assertRaisesRegex(ValueError, "box64"):
                packer.validate_pack(self.root)
        self.config["runtime"]["box64"] = "cmp"
        self.write_config()
        pack = packer.validate_pack(self.root)
        self.config["runtime"]["box64"] = "scan"
        self.write_config()
        scan = packer.validate_pack(self.root)
        x64 = bytearray(self.exe.read_bytes())
        struct.pack_into("<H", x64, 68, 0x8664)
        struct.pack_into("<H", x64, 88, 0x20b)
        self.exe.write_bytes(x64)
        with self.assertRaisesRegex(ValueError, "32-bit"):
            packer.stage_pack(pack, self.temp / "changed")
        with self.assertRaisesRegex(ValueError, "32-bit"):
            packer.stage_pack(scan, self.temp / "changed-scan")
        with self.assertRaisesRegex(ValueError, "32-bit"):
            packer.validate_pack(self.root)

    def test_deterministic_stage_and_manifest(self):
        first, second = self.temp / "first", self.temp / "second"
        pack = packer.validate_pack(self.root)
        one = packer.stage_pack(pack, first)
        two = packer.stage_pack(pack, second)
        self.assertEqual(one, two)
        self.assertEqual(one["launch"], {"exe": "D:/游戏 Files/Game.EXE", "cwd": "D:/游戏 Files", "args": []})
        paths = [str(p.relative_to(first)) for p in first.rglob("*") if p.is_file()]
        for path in paths:
            self.assertEqual((first / path).read_bytes(), (second / path).read_bytes(), path)
        self.assertEqual([item["path"] for item in one["files"]],
                         ["C/override.ini", "D/游戏 Files/.game-data", "D/游戏 Files/Game.EXE"])
        for item in one["files"]:
            payload = (first / "assets" / "packaged" / "blobs" / item["sha256"]).read_bytes()
            self.assertEqual(payload, (self.root / item["path"]).read_bytes())
            self.assertEqual(item["size"], len(payload))
            self.assertEqual(item["sha256"], hashlib.sha256(payload).hexdigest())
        labels = ET.parse(first / "res" / "values" / "pack_branding.xml").getroot()
        label = labels.find("string[@name='pack_app_name']")
        self.assertEqual(labels.find("string[@name='pack_launcher_name']").text, label.text)
        self.assertEqual(label.text, '" @游戏 <& \\"test\\" \\\\ it\'s "')
        self.assertEqual((first / "res" / "drawable-nodpi" / "pack_app_icon.png").read_bytes(), png_bytes())

    def test_identity_stable_across_version_and_content(self):
        pack_id = packer.validate_pack(self.root).metadata["packId"]
        self.config["app"].update(versionCode=7, versionName="7")
        self.config["launch"]["exe"] = "D:/游戏 Files/Game.EXE"
        self.write_config()
        self.exe.write_bytes(executable_bytes() + b"trailing data")
        self.assertEqual(packer.validate_pack(self.root).metadata["packId"], pack_id)
        self.config["packId"] = "example.release-1"
        self.write_config()
        self.assertEqual(packer.validate_pack(self.root).metadata["packId"], "example.release-1")

    def test_semver_overrides_both_fields_and_preserves_identity(self):
        before = packer.validate_pack(self.root).metadata
        original = (self.root / "pack.json").read_bytes()
        version = "3.20.1-rc.1+build.005"
        output = self.temp / "demo.apk"
        with patch.object(packer, "build_pack") as build, patch("sys.stdout", new_callable=io.StringIO) as stdout:
            self.assertEqual(packer.main([str(self.root), "--version", version, "--output", str(output)]), 0)
            self.assertIn(f"versionName={version} versionCode=6040003", stdout.getvalue())
        staged = packer.stage_pack(build.call_args.args[1], self.temp / "staged")
        self.assertEqual(staged["app"], {**before["app"], "versionName": version, "versionCode": 6040003})
        self.assertEqual(staged["packId"], before["packId"])
        self.assertEqual((self.root / "pack.json").read_bytes(), original)

    def test_versions_can_come_entirely_from_cli(self):
        app = self.config["app"]
        del app["versionName"], app["versionCode"]
        self.write_config()
        with self.assertRaisesRegex(packer.PackError, "--version"):
            packer.validate_pack(self.root)
        with patch("sys.stdout", new_callable=io.StringIO) as stdout:
            self.assertEqual(packer.main([str(self.root), "--validate-only", "--version", "1.2.3",
                                          "--version-code", "42"]), 0)
            self.assertIn("versionName=1.2.3 versionCode=42", stdout.getvalue())
        app["versionName"] = "1.2.3"
        self.write_config()
        self.assertEqual(packer.validate_pack(self.root).metadata["app"]["versionCode"], 2004008)

    def test_version_code_order_and_limits(self):
        for version, code in [("0.0.0-alpha", 1), ("0.0.0", 2), ("0.0.1-0", 3), ("0.0.1+001", 4),
                              ("1.999.999", 4000000), ("2.0.0-01a", 4000001), ("1049.999.999", 2100000000)]:
            self.assertEqual(packer.resolve_version({}, version, None), (version, code))
        for version in ("1050.0.0", "1.1000.0", "1.0.1000"):
            with self.assertRaisesRegex(packer.PackError, "--version-code"):
                packer.resolve_version({}, version, None)
            self.assertEqual(packer.resolve_version({}, version, 10), (version, 10))
        for code in (0, -1, 2100000001):
            with self.assertRaisesRegex(packer.PackError, "versionCode"):
                packer.resolve_version({}, "1.2.3", code)
        self.assertEqual(packer.resolve_version(self.config["app"], None, 7), ("1.0", 7))

    def test_invalid_semver_rejected_even_with_explicit_code(self):
        for value in ("", "1.0", "v1.2.3", "1.02.3", "1.2.3-01", "1.2.3-rc.01", "1.2.3-",
                      "1.2.3-rc..1", "1.2.3+", "1.2.3+build.", "1.2.3+foo_bar", "1.2.３", "1.2.3\n"):
            with self.subTest(value=value), self.assertRaisesRegex(packer.PackError, "SemVer"):
                packer.resolve_version(self.config["app"], value, 7)

    def test_icon_is_optional_and_neutral_fallback_is_staged(self):
        del self.config['app']['icon']
        self.write_config()
        pack = packer.validate_pack(self.root)
        self.assertIsNone(pack.icon)
        generated = self.temp / 'auto-icon'
        manifest = packer.stage_pack(pack, generated)
        self.assertEqual(manifest['app']['icon'], '@default')
        self.assertEqual((generated / 'res/drawable-nodpi/pack_app_icon.png').read_bytes(), packer.pe_icon.default_icon())

    def test_icon_ico_overrides_exe_and_removal_restores_exe(self):
        from test_pe_icon import icon_pe
        del self.config["app"]["icon"]
        self.write_config()
        exe_png = packer.pe_icon.default_icon()
        self.exe.write_bytes(icon_pe(exe_png))
        ico = self.root / "icon.ico"
        png = png_bytes()
        ico.write_bytes(struct.pack("<HHHBBBBHHII", 0, 1, 1, 1, 1, 0, 0, 1, 32, len(png), 22) + png)
        for folder, expected, source in [("with-ico", png, "icon.ico"), ("without-ico", exe_png, "@exe")]:
            dest = self.temp / folder
            manifest = packer.stage_pack(packer.validate_pack(self.root), dest)
            self.assertEqual(manifest["app"]["icon"], source)
            self.assertEqual((dest / "res/drawable-nodpi/pack_app_icon.png").read_bytes(), expected)
            ico.unlink(missing_ok=True)
        ico.write_bytes(b"not an icon")
        with self.assertRaisesRegex(packer.PackError, "icon.ico"):
            packer.validate_pack(self.root)

    def test_presentation_flip_accepts_boolean_or_auto(self):
        for value in (True, False, "auto"):
            self.config['runtime']['presentFlipInvert'] = value
            self.write_config()
            self.assertEqual(packer.validate_pack(self.root).metadata['runtime']['presentFlipInvert'], value)
        for invalid in (1, 'true', None):
            self.config['runtime']['presentFlipInvert'] = invalid
            self.write_config()
            with self.assertRaisesRegex(packer.PackError, 'presentFlipInvert'):
                packer.validate_pack(self.root)

    def test_classic_preset_uses_auto_flip_and_one_time_registry_defaults(self):
        self.config = {"name": "Classic", "id": "com.xecoy.pvzhe", "packId": "pvzhe-classic",
                       "version": "1.0.0", "exe": "PlantsVsZombies.exe", "preset": "pvz-classic"}
        self.write_config()
        registry = [{"key": r"HKCU\Software\PopCap\PlantsVsZombies\Test3D", "name": "FailureReason",
                     "type": "REG_SZ", "value": ""}]
        (self.root / "registry.json").write_text(json.dumps(registry), encoding="utf-8")
        (self.root / "controls.json").write_text(json.dumps(packer.DEFAULT_CONTROLS), encoding="utf-8")
        game = self.root / "game"
        game.mkdir()
        (game / "PlantsVsZombies.exe").write_bytes(executable_bytes())
        metadata = packer.validate_pack(self.root, "com.xecoy.pvzhe").metadata
        self.assertEqual(metadata["packId"], "pvzhe-classic")
        self.assertEqual(metadata["launch"]["cwd"], "D:/PvZ")
        self.assertEqual(metadata["runtime"]["tuning"], "pvz-classic")
        self.assertEqual(metadata["runtime"]["presentFlipInvert"], "auto")
        self.assertTrue(all("mode" not in item for item in metadata["registry"]))
        defaults = {item["name"]: item["value"] for item in metadata["registry"]}
        self.assertEqual(defaults["FailureReason"], "")

    def test_optimized_preset_requires_exact_exe_and_no_ddraw(self):
        self.config = {"name": "Classic", "id": "com.winlator", "version": "1.0.0",
                       "exe": "Game.exe", "preset": "pvz-classic-optimized"}
        self.write_config()
        (self.root / "registry.json").write_text("[]")
        (self.root / "controls.json").write_text(json.dumps(packer.DEFAULT_CONTROLS))
        game = self.root / "game"
        game.mkdir()
        source = game / "Game.exe"
        source.write_bytes(executable_bytes())
        with self.assertRaisesRegex(ValueError, 'unsupported game EXE'):
            packer.validate_pack(self.root)
        collision = game / "DDRAW.DLL"
        collision.write_bytes(b'custom')
        with self.assertRaisesRegex(ValueError, 'without ddraw.dll'):
            packer.validate_pack(self.root)
        self.assertEqual(collision.read_bytes(), b'custom')
        collision.unlink()
        with patch.object(packer.pack_classic, 'ORIGINAL', packer.file_sha256(source)):
            pack = packer.validate_pack(self.root)
            self.assertIn(('D', 'PvZ', 'ddraw.dll'), pack.files)
            source.write_bytes(executable_bytes() + b'changed')
            with self.assertRaisesRegex(ValueError, 'unsupported game EXE'):
                packer.stage_pack(pack, self.temp / 'changed')

    def test_renderer_preset_preserves_exe_and_rejects_incompatible_inputs(self):
        self.check_renderer("pvz-classic-renderer", packer.pack_classic.RENDERER_DLL)

    def test_scene_preset_preserves_exe_and_rejects_incompatible_inputs(self):
        self.check_renderer("pvz-classic-gles", packer.pack_classic.GLES_DLL)

    def check_renderer(self, preset, expected):
        self.config = {"name": "Classic", "id": "com.winlator", "version": "1.0.0",
                       "exe": "Game.exe", "preset": preset, "icon": "icon.png"}
        self.write_config()
        (self.root / "registry.json").write_text("[]")
        (self.root / "controls.json").write_text(json.dumps(packer.DEFAULT_CONTROLS))
        game = self.root / "game"
        game.mkdir()
        source = game / "Game.exe"
        original = executable_bytes() + b"unmodified"
        source.write_bytes(original)
        target = self.temp / "renderer"
        with patch.object(packer.pack_classic, "optimize", side_effect=AssertionError):
            pack = packer.validate_pack(self.root)
            doc = packer.stage_pack(pack, target)
        self.assertEqual(doc["runtime"]["tuning"], preset)
        blobs = {f["path"]: f["sha256"] for f in doc["files"]}
        self.assertEqual(blobs["D/PvZ/ddraw.dll"], expected)
        self.assertEqual((target / "assets/packaged/blobs" / blobs["D/PvZ/Game.exe"]).read_bytes(), original)
        self.assertEqual(source.read_bytes(), original)
        self.assertFalse((game / "ddraw.dll").exists())
        x64 = bytearray(original)
        struct.pack_into("<H", x64, 68, 0x8664)
        struct.pack_into("<H", x64, 88, 0x20b)
        source.write_bytes(x64)
        with self.assertRaisesRegex(ValueError, "32-bit"):
            packer.stage_pack(pack, self.temp / "changed")
        with self.assertRaisesRegex(ValueError, "32-bit"):
            packer.validate_pack(self.root)
        source.write_bytes(original)
        (game / "DDRAW.DLL").write_bytes(b"custom")
        with self.assertRaisesRegex(ValueError, "without ddraw.dll"):
            packer.validate_pack(self.root)

    def test_optimized_patch_only_changes_the_staged_copy(self):
        classic = packer.pack_classic
        code, dll = classic.modules()
        self.assertEqual(packer.file_sha256(dll), classic.DLL)
        original = bytes(0x47a000)
        with patch.object(classic, 'ORIGINAL', hashlib.sha256(original).hexdigest()):
            modified = classic.optimize(original)
            self.assertEqual(len(modified), len(original) + 4096)
            self.assertEqual(modified[-4096:][:code.stat().st_size], code.read_bytes())
            self.assertEqual(struct.unpack_from('<I', modified, 696 + 36)[0], 0x60000020)
            for pos, address, target in ((0x479000, 0x930000, 0xf4d000), (0x112c8d, 0x512c8d, 0xf4d100)):
                op, delta = struct.unpack_from('<Bi', modified, pos)
                self.assertEqual((op, address+5+delta), (0xe9, target))
            with patch.object(classic, 'CODE', '0'*64):
                with self.assertRaisesRegex(ValueError, 'unsupported classic.bin'):
                    classic.optimize(original)
        self.assertFalse(any(original))

    def test_global_overlay_maps_to_c_root_independent_of_exe(self):
        overlay = self.root / "overlay"
        for path in ("a.txt", "aaa/a.txt", "Users/xuser/AppData/Roaming/Game/config.ini", "Windows/game.ini"):
            target = overlay / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"content")
        pack = packer.validate_pack(self.root)
        manifest = packer.stage_pack(pack, self.temp / "staged")
        self.assertEqual(set(manifest["overlays"]), {
            "C/a.txt", "C/aaa/a.txt", "C/Users/xuser/AppData/Roaming/Game/config.ini", "C/Windows/game.ini"})
        self.assertNotIn("C/override.ini", manifest["overlays"])
        self.assertTrue(set(manifest["overlays"]) <= {f["path"] for f in manifest["files"]})
        self.assertEqual(manifest["launch"]["exe"], "D:/游戏 Files/Game.EXE")

    def test_overlay_conflicts_and_launcher_paths_rejected(self):
        overlay = self.root / "overlay"
        overlay.mkdir()
        conflict = overlay / "OVERRIDE.ini"
        conflict.write_bytes(b"duplicate")
        with self.assertRaisesRegex(packer.PackError, "collision"):
            packer.validate_pack(self.root)
        conflict.unlink()
        (overlay / "windows").mkdir()
        (overlay / "windows/PACK-launch.DAT").touch()
        with self.assertRaisesRegex(packer.PackError, "reserved"):
            packer.validate_pack(self.root)

    def test_registry_types_round_trip(self):
        self.config["registry"] = [
            dict(key=r"HKEY_CURRENT_USER\Software\游戏", name="Path", type="REG_SZ", value='D:\\游戏\\"x"'),
            dict(key=r"hkcu\Software\游戏", name="", type="REG_DWORD", value=0xffffffff),
            dict(key=r"HKLM\Software\Game", name="Dir", type="REG_EXPAND_SZ", value="%APPDATA%"),
            dict(key=r"HKCU\Software\Game", name="DisplayGUID", type="REG_BINARY", value="00aBff00")]
        self.write_config()
        result = packer.stage_pack(packer.validate_pack(self.root), self.temp / "staged")["registry"]
        self.assertEqual(result[0]["key"], r"HKCU\Software\游戏")
        self.assertNotIn("mode", result[0])
        self.assertEqual(result[0]["value"], self.config["registry"][0]["value"])
        self.assertEqual(result[1]["value"], 0xffffffff)
        self.assertEqual(result[2], self.config["registry"][2])
        self.assertEqual(result[3]["value"], "00abff00")

    def test_registry_binary_uses_bounded_hex_byte_pairs(self):
        item = dict(key=r"HKCU\Software\Game", name="Guid", type="REG_BINARY")
        for value in ("", "a", "0A 00", "GG", "0x01", "01" * 2049, None, 123, [1, 2]):
            with self.subTest(value=value), self.assertRaises(packer.PackError):
                packer.registry_entries([{**item, "value": value}])
        self.assertEqual(packer.registry_entries([{**item, "value": "ab"*2048}])[0]["value"], "ab"*2048)

    def test_registry_rejects_invalid_or_ambiguous_entries(self):
        item = dict(key=r"HKCU\Software\Game", name="x", type="REG_DWORD", value=0)
        for change in (dict(key="HKCU"), dict(key=r"HKCR\Software"), dict(key="HKLM\\a\\\\b"),
                       dict(name=None), dict(type="REG_BINARY"), dict(mode="always"), dict(mode="missing"), dict(value=True),
                       dict(value=-1), dict(value=2**32), dict(type="REG_SZ", value="a\0b"),
                       dict(type="REG_SZ", value="a"*4097), dict(unexpected=True)):
            with self.subTest(change=change), self.assertRaises(packer.PackError):
                packer.registry_entries([{**item, **change}])
        with self.assertRaisesRegex(packer.PackError, "duplicate"):
            packer.registry_entries([item, {**item, "name": "X", "key": r"hkey_current_user\software\game"}])
        for invalid in (None, {}, [item]*257):
            with self.assertRaises(packer.PackError):
                packer.registry_entries(invalid)

    def test_bad_launch_paths(self):
        for value in ("D:/../Game.exe", "D:/a/../Game.exe", "D:/./Game.exe", "D://Game.exe",
                      "D:Game.exe", "E:/Game.exe", "'D:/Game.exe'", "D:/a&b/Game.exe", "D:/x\u202e/Game.exe",
                      "D:/x\n/Game.exe", "D:/Game.exe:alternate", "D:/missing.exe", "D:/游戏 Files/.game-data"):
            with self.subTest(value=value):
                self.config["launch"]["exe"] = value
                self.write_config()
                with self.assertRaises(packer.PackError):
                    packer.validate_pack(self.root)

    def test_args_id_and_versions_fail_closed(self):
        for obj, key, value in (("launch", "args", ["foo"]), ("launch", "args", ""), ("launch", "args", None),
                                ("app", "id", "org.example.game"), ("app", "versionCode", True),
                                ("app", "versionCode", 2100000001), ("app", "versionCode", None),
                                ("runtime", "screenSize", "9999x2"),
                                ("runtime", "screenSize", "0x12"), ("runtime", "profile", "other")):
            with self.subTest(value=value):
                old = self.config[obj].get(key)
                self.config[obj][key] = value
                self.write_config()
                with self.assertRaises(packer.PackError):
                    packer.validate_pack(self.root)
                if old is None:
                    del self.config[obj][key]
                else:
                    self.config[obj][key] = old
        self.config["packId"] = "../nope"
        self.write_config()
        with self.assertRaisesRegex(packer.PackError, "packId"):
            packer.validate_pack(self.root)

    def test_cwd_and_c_windows_overlay(self):
        self.config["launch"]["cwd"] = "c:\\"
        self.write_config()
        self.assertEqual(packer.validate_pack(self.root).metadata["launch"]["cwd"], "C:/")
        (self.root / "D" / "empty").mkdir()
        self.config["launch"]["cwd"] = "D:/empty"
        self.write_config()
        with self.assertRaisesRegex(packer.PackError, "launch.cwd"):
            packer.validate_pack(self.root)
        (self.root / "C" / "WiNdOwS").mkdir()
        with self.assertRaisesRegex(packer.PackError, "C/windows"):
            packer.validate_pack(self.root)

    def test_windows_names_and_case_collisions(self):
        for name in ("NUL.txt", "COM¹", "AUX .ini", "bad?", "bad.", "bad ", "..", "foo:" + "bar", "foo\r"):
            with self.subTest(name=name), self.assertRaises(packer.PackError):
                packer.name_check(name, "test")
        (self.game / "Straße.txt").touch()
        (self.game / "STRASSE.txt").touch()
        if len(list(self.game.glob("*.txt"))) != 2:
            self.skipTest("filesystem aliases the two candidate paths")
        with self.assertRaisesRegex(packer.PackError, "collision"):
            packer.validate_pack(self.root)

    def test_symlink_rejected(self):
        try:
            (self.game / "link.txt").symlink_to(self.temp / "outside.txt")
        except OSError as exc:
            self.skipTest(f"cannot create symlink: {exc}")
        with self.assertRaisesRegex(packer.PackError, "symbolic link"):
            packer.validate_pack(self.root)

    def test_pe_must_be_an_executable_and_icon_a_png(self):
        self.exe.write_bytes(b"MZ" + b"\0" * 128)
        with self.assertRaisesRegex(packer.PackError, "invalid PE header"):
            packer.validate_pack(self.root)
        dll = executable_bytes()
        struct.pack_into("<H", dll, 64 + 22, 0x2002)
        self.exe.write_bytes(dll)
        with self.assertRaisesRegex(packer.PackError, "not a DLL"):
            packer.validate_pack(self.root)
        self.exe.write_bytes(executable_bytes())
        (self.root / "icon.png").write_bytes(png_bytes()[:-1])
        with self.assertRaisesRegex(packer.PackError, "valid PNG"):
            packer.validate_pack(self.root)

    def test_validate_mode_never_runs_gradle_or_writes(self):
        run = subprocess.run([sys.executable, str(SCRIPT), str(self.root), "--validate-only"],
                             cwd=self.temp, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("Valid pack", run.stdout)
        self.assertEqual(list(self.temp.iterdir()), [self.root])
        output = self.temp / "existing.apk"
        output.write_bytes(b"keep")
        with patch.object(packer, "build_pack") as build:
            self.assertEqual(packer.main([str(self.root), "--output", str(output)]), 1)
            build.assert_not_called()
        self.assertEqual(output.read_bytes(), b"keep")

    def test_init_selects_only_exe_and_never_replaces_config(self):
        (self.root / "pack.json").unlink()
        command = ["init", str(self.root), "--layout", "drives", "--app-id", "game.test"]
        self.assertEqual(packer.main(command), 0)
        config = json.loads((self.root / "pack.json").read_text(encoding="utf-8"))
        self.assertEqual(config["launch"]["exe"], "D:/游戏 Files/Game.EXE")
        self.assertEqual(packer.main(command), 1)
        self.assertEqual(packer.validate_pack(self.root, "game.test").metadata["packId"], config["packId"])

    def test_app_layout_round_trip_with_controls_and_registry(self):
        project = self.temp / "Compact"
        command = ["init", str(project), "--app-id", "game.test",
                   "--exe", "Game.exe"]
        self.assertEqual(packer.main(command), 0)
        source = project
        self.assertEqual({p.name for p in source.iterdir()},
                         {"game", "overlay", "registry.json", "controls.json", "exports.json", "tips.json", "pack.json"})
        config = json.loads((project / "pack.json").read_text(encoding="utf-8"))
        self.assertEqual(set(config), {"id", "name", "version", "exe"})
        config["shortName"] = "经典 & <短名>"
        (project / "pack.json").write_text(json.dumps(config), encoding="utf-8")
        (source / "game/.gitkeep").touch()
        (source / "overlay/.gitkeep").touch()
        (source / "game/Game.exe").write_bytes(executable_bytes())
        (source / "game/fonts").mkdir()
        (source / "game/fonts/x.ttf").write_bytes(b"font")
        (source / "overlay/a.txt").write_bytes(b"root")
        controls = {"fps": False, "wasd": True, "wasdSwitch": False, "input": False, "keyboard": True, "mouse": True}
        (source / "controls.json").write_text(json.dumps(controls), encoding="utf-8-sig")
        rows = [dict(key=r"HKCU\Software\Game", name="test", type="REG_DWORD", value=1)]
        (source / "registry.json").write_text(json.dumps(rows), encoding="utf-8")
        pack = packer.validate_pack(project, "game.test")
        doc = packer.stage_pack(pack, self.temp / "compact-staged")
        labels = ET.parse(self.temp / "compact-staged/res/values/pack_branding.xml").getroot()
        self.assertEqual(labels.find("string[@name='pack_app_name']").text, '"Compact"')
        self.assertEqual(labels.find("string[@name='pack_launcher_name']").text, '"经典 & <短名>"')
        self.assertEqual(doc["controls"], controls)
        self.assertEqual(doc["layout"], "payload")
        self.assertEqual(doc["packId"], "default")
        self.assertEqual(doc["app"]["versionCode"], 2000002)
        updated = packer.validate_pack(project, "game.test", version="1.1.0")
        self.assertEqual(updated.metadata["app"]["versionCode"], 2002002)
        self.assertEqual(doc["registry"], rows)
        self.assertEqual(doc["overlays"], ["C/a.txt"])
        self.assertEqual([f["path"] for f in doc["files"]], ["C/a.txt", "D/PvZ/Game.exe", "D/PvZ/fonts/x.ttf"])
        self.assertEqual(doc["launch"]["cwd"], "D:/PvZ")
        with self.assertRaises(packer.PackError):
            packer.output_path(project, source, source / "game/foo.apk", doc["app"], "debug")
        (project / "pack.json").unlink()
        self.assertEqual(packer.main(command), 1)
        self.assertEqual(json.loads((source / "controls.json").read_text(encoding="utf-8-sig")), controls)

    def test_loading_tips_keep_duplicates_in_android_resources_only(self):
        project = self.temp / "Tips"
        self.assertEqual(packer.main(["init", str(project), "--app-id", "game.test"]), 0)
        (project / "game/Game.exe").write_bytes(executable_bytes())
        source = project / "tips.json"
        self.assertEqual(json.loads(source.read_text()), [])
        self.assertEqual(packer.validate_pack(project, "game.test").tips, [])
        source.unlink()
        self.assertEqual(packer.validate_pack(project, "game.test").tips, [])
        tips = ["中文提示 & <图鉴>", "中文提示 & <图鉴>", '@按 "W" 100%\nD:\\Game']
        source.write_text(json.dumps(tips, ensure_ascii=False), encoding="utf-8-sig")
        pack = packer.validate_pack(project, "game.test")
        self.assertEqual(pack.tips, tips)
        generated = self.temp / "tips-stage"
        doc = packer.stage_pack(pack, generated)
        self.assertNotIn("tips", doc)
        self.assertEqual([f["path"] for f in doc["files"]], ["D/PvZ/Game.exe"])
        xml = ET.parse(generated / "res/values/pack_branding.xml")
        items = xml.findall("string-array[@name='pack_loading_tips']/item")
        self.assertEqual([row.text for row in items],
                         ['"中文提示 & <图鉴>"', '"中文提示 & <图鉴>"', r'"@按 \"W\" 100%\nD:\\Game"'])

    def test_loading_tips_validation_and_init_preserve_existing_file(self):
        source = self.root / "tips.json"
        for data in (None, {}, "tip", [" "], ["ok", 3], [True], [None], ["\u0000"]):
            source.write_text(json.dumps(data), encoding="utf-8")
            with self.subTest(data=data), self.assertRaisesRegex(packer.PackError, "tips.json"):
                packer.load_tips(self.root)
        project = self.temp / "ExistingTips"
        project.mkdir()
        (project / "tips.json").write_text('["saved"]')
        self.assertEqual(packer.main(["init", str(project), "--app-id", "game.test"]), 1)
        self.assertEqual(packer.load_tips(project), ["saved"])

    def test_export_folders(self):
        project = self.temp / "WithFolders"
        self.assertEqual(packer.main(["init", str(project), "--app-id", "game.test", "--exe", "Game.exe"]), 0)
        config = json.loads((project / "pack.json").read_text(encoding="utf-8"))
        self.assertNotIn("exports", config)
        source = project / "exports.json"
        self.assertEqual(json.loads(source.read_text()), [])
        source.unlink()
        (project / "game/Game.exe").write_bytes(executable_bytes())
        (project / "overlay/file.dat").write_bytes(b"data")
        def check(exports):
            source.write_text(json.dumps(exports, ensure_ascii=False), encoding="utf-8-sig")
            return packer.validate_pack(project, "game.test")
        for tag, pack in [("omitted", packer.validate_pack(project, "game.test")), ("empty", check([]))]:
            output = self.temp / tag
            self.assertNotIn("exports", packer.stage_pack(pack, output))
            xml = ET.parse(output / "res/values/pack_branding.xml")
            self.assertEqual(xml.find("bool[@name='pack_has_exports']").text, "false")
        output = self.temp / "exports"
        doc = packer.stage_pack(check([{"name": "存档", "path": r"c:\Game (Mod)\data", "info": "备份存档"},
                                       {"name": "Game", "path": "D:/PvZ/", "info": "升级会重置"},
                                       {"name": "其他", "path": "C:/Game (Mod)/other/nested"},
                                       {"name": "空提示", "path": "C:/empty", "info": ""}]), output)
        self.assertEqual(doc["exports"], [{"name": "存档", "path": "C/Game (Mod)/data", "info": "备份存档"},
                                          {"name": "Game", "path": "D/PvZ", "info": "升级会重置"},
                                          {"name": "其他", "path": "C/Game (Mod)/other/nested"},
                                          {"name": "空提示", "path": "C/empty"}])
        xml = ET.parse(output / "res/values/pack_branding.xml")
        self.assertEqual(xml.find("bool[@name='pack_has_exports']").text, "true")
        self.assertFalse(any(f["path"].endswith("exports.json") for f in doc["files"]))
        for info in (False, 0, None, [], {}, "one\ntwo"):
            with self.subTest(info=info), self.assertRaises(packer.PackError):
                check([{"name": "文件", "path": "C:/files", "info": info}])
        for bad in [None, {}, ["C:/x"], [{"name": "test"}], [{"name": "", "path": "D:/PvZ"}],
                    [{"name": "a", "path": "C:/X"}, {"name": "b", "path": "c:/x/Y"}],
                    [{"name": "X", "path": "C:/A"}, {"name": "x", "path": "C:/B"}]]:
            with self.subTest(bad=bad), self.assertRaises(packer.PackError):
                check(bad)
        for value in ["C:/", "C:/windows", "C:/WINDOWS/system32", "D:/PvZ2", "D:/PvZ/../x",
                      "D:/PvZ/GAME.EXE", "C:/file.dat/test", "C://x", "C:/a/*", "Z:/tmp", "../file"]:
            with self.subTest(path=value), self.assertRaises(packer.PackError):
                check([{"name": "files", "path": value}])

    def test_exports_init_preserves_existing_file_and_rejects_inline_config(self):
        project = self.temp / "ExistingExports"
        project.mkdir()
        source = project / "exports.json"
        data = '[{"name":"Save","path":"C:/Save"}]'
        source.write_text(data, encoding="utf-8")
        command = ["init", str(project), "--app-id", "game.test"]
        self.assertEqual(packer.main(command), 1)
        self.assertEqual(source.read_text(encoding="utf-8"), data)
        source.unlink()
        self.assertEqual(packer.main(command), 0)
        (project / "game/Game.exe").write_bytes(executable_bytes())
        config = project / "pack.json"
        options = json.loads(config.read_text(encoding="utf-8"))
        options["exports"] = json.loads(data)
        config.write_text(json.dumps(options), encoding="utf-8")
        for exists in (True, False):
            if not exists:
                source.unlink()
            with self.subTest(exists=exists), self.assertRaisesRegex(packer.PackError, "pack.json to exports.json"):
                packer.validate_pack(project, "game.test")

    def test_compact_launch_command_and_target(self):
        game = self.root / "game"
        game.mkdir()
        (game / "Game.exe").write_bytes(executable_bytes() + b"ddraw.dll\0DirectDrawCreate\0LawnStrings.txt")
        (game / "Tool.exe").write_bytes(executable_bytes())
        (game / "start.bat").write_bytes(b"@Game.exe\r\n")
        (self.root / "controls.json").write_text("{}")
        (self.root / "registry.json").write_text("[]")

        def config(**launch):
            self.config = dict(id="com.winlator", name="Example", version="1.0.0", **launch)
            self.write_config()
            return packer.validate_pack(self.root).metadata

        direct = config(exe="Game.exe")
        self.assertEqual(direct["launch"], {"exe": "D:/PvZ/Game.exe", "cwd": "D:/PvZ", "args": []})
        for command in ("Game.exe", r".\game.exe", "D:/PvZ/Game.exe"):
            self.assertEqual(config(exe="Game.exe", exec=command), direct)
        for command in ("Game.exe", r".\game.exe", '"Game.exe" -arg', "Tool.exe", "start.bat"):
            with self.subTest(command=command), self.assertRaisesRegex(packer.PackError, "missing .*'exe'"):
                config(exec=command)
        (game / "My Game.exe").write_bytes(executable_bytes())
        self.assertEqual(config(exe="My Game.exe"), config(exe="My Game.exe", exec="My Game.exe"))
        self.assertEqual(config(exe="Game.exe", cwd="D:/Other")["launch"],
                         {"exe": "D:/Other/Game.exe", "cwd": "D:/Other", "args": []})
        for bad in ("D:/PvZ/Game.exe", r".\Game.exe", "bin/Game.exe", "Game.exe -arg", "start.bat", "D:Game.exe"):
            with self.subTest(exe=bad), self.assertRaisesRegex(packer.PackError, "文件名"):
                config(exe=bad, exec="Game.exe")
        (game / "bin").mkdir()
        (game / "bin/Other.exe").write_bytes(executable_bytes())
        nested = config(exec=r"bin\Other.exe", exe="Other.exe")
        self.assertEqual(nested["launch"]["exe"], "D:/PvZ/bin/Other.exe")
        with self.assertRaisesRegex(packer.PackError, "packaged .exe"):
            config(exe="Other.exe")
        for command in (r".\start.bat", "Tool.exe", "Tool.exe --run", '"Game.exe" -arg'):
            doc = config(exec=command, exe="Game.exe")
            self.assertEqual(doc["launch"], {**direct["launch"], "exec": command})
            self.assertEqual(doc["runtime"], direct["runtime"])
        for invalid in ({}, {"exe": "../Game.exe"}, {"exe": "", "exec": "Game.exe"},
                        {"exe": "Game.exe", "exec": "missing.bat"},
                        {"exe": "Game.exe", "exec": "a\0b"},
                        {"exe": "Game.exe", "exec": "x" * 4096}):
            with self.subTest(invalid=invalid), self.assertRaises(packer.PackError):
                config(**invalid)

    def test_compact_auto_runtime_and_stable_container(self):
        self.config = {"id": "com.xecoy.pvzhe", "name": "Classic", "version": "1.0.0",
                       "exe": "game.exe", "cwd": "D:/Game", "icon": "icon.png"}
        self.write_config()
        game = self.root / "game"
        game.mkdir()
        exe = game / "game.exe"
        exe.write_bytes(executable_bytes())
        (self.root / "registry.json").write_text("[]")
        (self.root / "controls.json").write_text(json.dumps(packer.DEFAULT_CONTROLS))

        def validate():
            return packer.validate_pack(self.root, self.config["id"])

        generic = validate().metadata
        self.assertEqual(generic["packId"], "default")
        self.assertNotIn("tuning", generic["runtime"])
        self.assertNotIn("box64", generic["runtime"])
        for identity in (b"LawnStrings.txt", b"PopCap\\PlantsVsZombies"):
            exe.write_bytes(executable_bytes() + b"DDRAW.DLL\0DirectDrawCreateEx\0" + identity)
            pack = validate()
            self.assertEqual(pack.metadata["packId"], generic["packId"])
            self.assertEqual(pack.metadata["runtime"]["tuning"], packer.pack_classic.GLES)
            self.assertEqual(pack.metadata["runtime"]["box64"], "scan")
            self.assertEqual(pack.detected_exe_sha256, packer.file_sha256(exe))
            self.assertIn(("D", "Game", "ddraw.dll"), pack.files)
        wrapper = game / "DDraw.dll"
        wrapper.write_bytes(b"custom")
        self.assertEqual(validate().metadata["runtime"], generic["runtime"])
        wrapper.unlink()
        exe.write_bytes(exe.read_bytes() + b"".join(canvas_bytes(880, 600)))
        detected = validate().metadata["runtime"]
        self.assertEqual(detected["screenSize"], "880x600")
        self.assertEqual(detected["tuning"], packer.pack_classic.GLES)
        self.assertNotIn("nativeFullscreen", detected)
        original = exe.read_bytes() + b"\0ScreenMode\0No Windowed Mode\0"
        exe.write_bytes(original)
        matched = validate()
        self.assertTrue(matched.metadata["runtime"]["nativeFullscreen"])
        dest = self.temp / "fullscreen"
        packer.stage_pack(matched, dest)
        self.assertEqual((dest / "assets/packaged/blobs" / matched.detected_exe_sha256).read_bytes(), original)
        self.config.update(screenSize="800x600", box64="cmp", presentFlipInvert=False)
        self.write_config()
        other = validate().metadata["runtime"]
        self.assertNotIn("nativeFullscreen", other)
        self.assertEqual(other["screenSize"], "800x600")
        self.assertEqual(other["tuning"], packer.pack_classic.GLES)
        self.assertEqual(other["box64"], "cmp")
        self.assertFalse(other["presentFlipInvert"])
        client = game / "GDI42.dll"
        client.write_bytes(b"d3dim700.dll\0Direct3DCreateDevice")
        self.assertNotIn("legacyD3D7", validate().metadata["runtime"])
        client.write_bytes(client.read_bytes() + b"\0DirectDrawCreateEx")
        legacy = validate()
        self.assertNotIn(("D", "Game", "ddraw.dll"), legacy.files)
        self.assertNotIn(("D", "Game", "d3dim700.dll"), legacy.files)
        staged = self.temp / "legacy"
        pair = packer.stage_pack(legacy, staged)["runtime"]["legacyD3D7"]
        for name, expected in (("ddraw.dll", packer.pack_classic.GLES_DLL),
                               ("d3dim700.dll", packer.pack_classic.D3DIM700_DLL)):
            self.assertEqual(pair[name]["sha256"], expected)
            self.assertEqual(packer.file_sha256(staged / "assets/packaged/blobs" / expected), expected)
        custom = game / "D3DIM700.dll"
        custom.write_bytes(b"custom")
        self.assertNotIn("tuning", validate().metadata["runtime"])
        custom.unlink()
        del self.config["box64"]
        self.config.update(preset="pvz-classic", packId="existing-id")
        self.write_config()
        manual = validate().metadata
        self.assertEqual(manual["packId"], "existing-id")
        self.assertEqual(manual["runtime"]["tuning"], "pvz-classic")
        self.assertNotIn("box64", manual["runtime"])
        self.assertNotIn("legacyD3D7", manual["runtime"])
        exe.write_bytes(exe.read_bytes() + b"changed")
        with self.assertRaisesRegex(packer.PackError, "EXE changed"):
            packer.stage_pack(pack, self.temp / "changed")

    def test_directdraw_detection_requires_both_engine_and_api(self):
        for data in (b"ddraw.dll\0DirectDrawCreate", b"LawnStrings.txt\0ddraw.dll",
                     b"LawnStrings.txt\0DirectDrawCreateEx"):
            self.exe.write_bytes(data)
            self.assertIsNone(packer.pack_classic.detect_renderer(self.exe))
        self.exe.write_bytes(bytes(1024 * 1024 - 4) + b"ddraw.dll\0DirectDrawCreate\0LawnStrings.txt")
        profile = packer.pack_classic.detect_renderer(self.exe)
        self.assertEqual(profile.sha256, packer.file_sha256(self.exe))
        self.assertIsNone(profile.screen_size)

    def test_dx11_follows_imports_not_game_or_module_names(self):
        self.config = {"id": "com.winlator", "name": "Mod", "version": "1.0.0",
                       "exe": "NewGame.exe", "icon": "icon.png"}
        self.write_config()
        game = self.root / "game"
        game.mkdir()
        (self.root / "registry.json").write_text("[]")
        (self.root / "controls.json").write_text("{}")
        exe = game / "NewGame.exe"
        module = game / "Artwork.DLL"
        ini = game / "Preferences.INI"
        mixed = linked_image(b"ARTWORK.dll", b"Draw") + b"ddraw.dll\0DirectDrawCreate\0LawnStrings.txt"
        exe.write_bytes(mixed)
        dx = linked_image(b"D3D11.DLL", b"D3D11CreateDeviceAndSwapChain")
        module.write_bytes(dx + "preferences.ini\0".encode("utf-16le"))
        ini.write_bytes(b"[Other]\nEnabled=0\n[dx11]\r\n Enabled = 1 ; on\r\n")

        def runtime():
            return packer.validate_pack(self.root).metadata["runtime"]

        self.assertEqual(runtime()["dx11"], {"config": ini.name, "panvk": True})
        for contents in (b"[DX11]\nEnabled=0", b"[other]\nEnabled=1",
                         b"[DX11]\nEnabled=1\nEnabled=0", b"[DX11]\nEnabled=1\n[DX11]"):
            ini.write_bytes(contents)
            self.assertNotIn("dx11", runtime())
            self.assertEqual(runtime()["tuning"], packer.pack_classic.GLES)
        ini.write_bytes(b"[DX11]\nEnabled=1")
        for wrapper in ("ddraw.dll", "D3D11.dll", "dxgi.DLL", "d3dim700.dll"):
            (game / wrapper).write_bytes(b"custom")
            self.assertNotIn("dx11", runtime())
            (game / wrapper).unlink()
        exe.write_bytes(mixed.replace(b"ARTWORK.dll", b"MISSING.dll"))
        self.assertNotIn("dx11", runtime())
        exe.write_bytes(mixed)
        module.write_bytes(linked_image(b"d3d11.dll", b"D3D11CoreGetLayeredDeviceSize")
                           + b"preferences.ini\0D3D11CreateDevice\0")
        self.assertNotIn("dx11", runtime())
        module.write_bytes(dx[:450])
        self.assertNotIn("dx11", runtime())
        exe.write_bytes(linked_image(b"d3d11.dll", b"D3D11CreateDevice"))
        self.assertEqual(runtime()["dx11"], {})
        self.config["preset"] = "pvz-classic"
        self.write_config()
        self.assertNotIn("dx11", runtime())

    def test_canvas_detection_requires_independent_consistent_evidence(self):
        header = executable_bytes() + b"ddraw.dll\0DirectDrawCreateEx\0LawnStrings.txt"

        def detect(data):
            self.exe.write_bytes(header + data)
            return packer.pack_classic.detect_renderer(self.exe).screen_size

        pushes, stores = canvas_bytes(880, 600)
        self.assertIsNone(detect(pushes))
        self.assertIsNone(detect(stores))
        self.assertEqual(detect(pushes + stores), "880x600")
        self.assertIsNone(detect(pushes + stores + b"".join(canvas_bytes(800, 600))))
        self.assertEqual(detect(b"".join(canvas_bytes(1024, 768))), "1024x768")

    def test_64bit_pvz_markers_do_not_inject_a_32bit_renderer(self):
        self.config = {"id": "com.winlator", "name": "Demo", "version": "1.0.0",
                       "exe": "demo.exe", "cwd": "D:/Game", "icon": "icon.png"}
        self.write_config()
        game = self.root / "game"
        game.mkdir()
        exe = executable_bytes() + b"ddraw.dll\0DirectDrawCreate\0LawnStrings.txt"
        struct.pack_into("<H", exe, 68, 0x8664)
        struct.pack_into("<H", exe, 88, 0x20b)
        (game / "demo.exe").write_bytes(exe)
        (self.root / "registry.json").write_text("[]")
        (self.root / "controls.json").write_text("{}")
        pack = packer.validate_pack(self.root)
        self.assertNotIn("tuning", pack.metadata["runtime"])
        self.assertNotIn(("D", "Game", "ddraw.dll"), pack.files)

    def test_independent_controls(self):
        keys = ("fps", "wasd", "wasdSwitch", "input", "keyboard", "mouse")
        self.assertEqual(packer.DEFAULT_CONTROLS, {**dict.fromkeys(keys, True), "wasd": False, "fps": False})
        for mask in range(1 << len(keys)):
            flags = {key: bool(mask & (1 << i)) for i, key in enumerate(keys)}
            with self.subTest(flags=flags):
                self.assertEqual(packer.controls_config(flags), flags)
                self.assertEqual(packer.controls_config({k: True for k in keys if flags[k]}), flags)

    def test_custom_buttons_keep_order_and_validate_events_and_geometry(self):
        rows = [{"label": "暂停", "side": "left", "bind": "SPACE"},
                {"label": "铲子", "side": "left", "bind": "1", "size": 54},
                {"label": "右键", "x": 1, "y": .4, "bind": "MOUSE_RIGHT",
                 "opacity": 0.65, "shape": "rect", "width": 72, "height": 44},
                {"label": "下滑", "side": "right", "bind": "WHEEL_DOWN"}]
        self.assertEqual(packer.controls_config({"customs": rows})["customs"], rows)
        for invalid in (None, False, {}, [None], rows * 9, [{"label": "X", "bind": "1"}]):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(packer.PackError, "customs"):
                packer.controls_config({"customs": invalid})
        for bad in ({"bind": "F25"}, {"bind": "1+2"}, {"label": ""}, {"side": "centre"},
                    {"size": True}, {"size": -3}, {"opacity": 0}, {"opacity": 2},
                    {"toggle": True}, {"x": 1}, {"width": 64}, {"shape": "stick"}):
            with self.subTest(bad=bad), self.assertRaisesRegex(packer.PackError, "customs"):
                packer.controls_config({"customs": [{**rows[0], **bad}]})
        for bad in ({"x": True}, {"y": 1.01}, {"x": -.01}, {"size": 30}):
            with self.subTest(bad=bad), self.assertRaisesRegex(packer.PackError, "customs"):
                packer.controls_config({"customs": [{**rows[2], **bad}]})

    def test_custom_button_anchors_and_free_positions(self):
        anchors = ("left-top", "right-top", "left", "right", "left-bottom", "right-bottom")
        rows = [dict(side=side, label="X", bind="X") for side in anchors]
        rows.insert(2, dict(x=.375, y=.25, opacity=.7, label="Y", bind="Y"))
        self.assertEqual(packer.controls_config({"customs": rows})["customs"], rows)
        for extra in ({"side": "bottom"}, {"side": "top-left"}, {"side": "right-top", "x": .5, "y": .5},
                      {"x": .5}, {"y": .5}, {"side": "left-bottom", "y": 1}):
            with self.subTest(extra=extra), self.assertRaises(packer.PackError):
                packer.controls_config({"customs": [{"label": "X", "bind": "X", **extra}]})

    def test_bind_reference_matches_packer_and_android(self):
        root = SCRIPT.parents[1]
        doc = (root / "docs/controls-bind.md").read_text(encoding="utf-8")
        entries = [key for line in doc.splitlines() if line.startswith("|")
                   for key in re.findall(r"`([A-Z0-9_]+)`", line)]
        self.assertCountEqual(entries, packer.BUTTON_BINDS)
        for example in re.findall(r"```json\n(.*?)\n```", doc, re.S):
            packer.controls_config(json.loads(example))
        src = root / "winlator/app/src/main/java/com"
        codes = (src / "winlator/xserver/XKeycode.java").read_text(encoding="utf-8")
        names = re.findall(r"KEY_([A-Z0-9_]+)\((\d+)\)", codes)
        self.assertEqual(len(names), len({code for _, code in names}))
        keyboard = {name for name, _ in names if name != "NONE" and not name.startswith("CUSTOM_")}
        buttons = (src / "pvzhe/hybrid/CustomButtons.java").read_text(encoding="utf-8")
        mouse = set(re.findall(r'case "((?:MOUSE|WHEEL)_[A-Z0-9_]+)"', buttons))
        self.assertEqual(keyboard | mouse, packer.BUTTON_BINDS)
        for key in entries:
            row = {"label": "X", "bind": key, "side": "left-top"}
            self.assertEqual(packer.controls_config({"customs": [row]})["customs"], [row])
        for key in ("CUSTOM_1", "MAX", "NONE", "1+2", "f1", " SPACE", "MOUSE_X3", 1):
            with self.subTest(key=key), self.assertRaises(packer.PackError):
                packer.controls_config({"customs": [{"label": "X", "bind": key, "side": "left"}]})

    def test_custom_button_labels_and_icon_positions(self):
        row = {"label": "卡槽\n前置", "side": "left", "bind": "3"}
        self.assertEqual(packer.controls_config({"customs": [row]})["customs"], [row])
        for bad in ({"label": "一\n二\n三"}, {"label": "\n前置"}, {"label": "卡槽\n"},
                    {"label": "不可\t制表"}, {"iconPosition": "top"},
                    {"icon": "icons/bar.svg", "iconPosition": "bottom"},
                    {"label": "测试", "icon": "icons/bar.svg", "iconPosition": "left"},
                    {"label": None, "icon": "icons/bar.svg", "iconPosition": "top"}):
            with self.subTest(bad=bad), self.assertRaisesRegex(packer.PackError, "customs"):
                packer.controls_config({"customs": [{**row, **bad}]}, self.root, {})
        (self.root / "icons").mkdir()
        (self.root / "icons/bar.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 5">'
            '<rect width="24" height="5" fill="white"/></svg>')
        buttons = [{**row, "label": "僵尸", "icon": "icons/bar.svg", "iconPosition": pos}
                   for pos in ("bottom", "top", "only")]
        icons = {}
        result = packer.controls_config({"customs": buttons}, self.root, icons)["customs"]
        self.assertEqual([b["iconPosition"] for b in result], ["bottom", "top", "only"])
        self.assertEqual(len(icons), 2)
        sizes = [struct.unpack_from(">II", icons[b["icon"]["sha256"]], 16) for b in result]
        self.assertEqual(sizes, [(112, 23), (112, 23), (112, 112)])

    def test_custom_icons_are_validated_deduplicated_and_separate_from_game_data(self):
        project = self.temp / "Buttons"
        self.assertEqual(packer.main(["init", str(project), "--app-id", "game.test", "--exe", "Game.exe"]), 0)
        (project / "game/Game.exe").write_bytes(executable_bytes())
        (project / "icons").mkdir()
        src = project / "icons/tool.svg"
        button = {"bind": "1", "side": "left", "icon": "icons/tool.svg"}
        config = project / "controls.json"
        config.write_text(json.dumps({"customs": [button, {**button, "side": "right"}]}))
        for svg in ("", '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"/>',
                    '<svg xmlns="http://www.w3.org/2000/svg"><image href="file:///private"/></svg>',
                    '<!DOCTYPE svg><svg/>'):
            src.write_text(svg)
            with self.assertRaisesRegex(packer.PackError, "customs"):
                packer.validate_pack(project, "game.test")
        src.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20">'
                       '<circle fill="white" cx="10" cy="10" r="9"/></svg>')
        for path in ("../tool.svg", "icons/../tool.svg", "game/Game.exe", "icons/missing.svg"):
            with self.subTest(path=path), self.assertRaisesRegex(packer.PackError, "customs"):
                packer.controls_config({"customs": [{**button, "icon": path}]}, project, {})
        pack = packer.validate_pack(project, "game.test")
        self.assertEqual(len(pack.control_icons), 1)
        self.assertEqual(list(pack.files), [("D", "PvZ", "Game.exe")])
        out = self.temp / "stage"
        doc = packer.stage_pack(pack, out)
        icon = doc["controls"]["customs"][0]["icon"]
        entry = "assets/packaged/controls/" + icon["sha256"] + ".png"
        data = (out / entry).read_bytes()
        self.assertEqual(struct.unpack_from(">II", data, 16), (112, 112))
        apk = self.temp / "test.apk"
        for corrupt in (False, True):
            with zipfile.ZipFile(apk, "w") as archive:
                for path in (out / "assets").rglob("*"):
                    if path.is_file():
                        name = path.relative_to(out).as_posix()
                        archive.writestr(name, bytes(len(data)) if corrupt and name == entry else path.read_bytes())
            if corrupt:
                with self.assertRaisesRegex(packer.PackError, "bytes do not match"):
                    packer.verify_apk(apk, out, doc)
            else:
                packer.verify_apk(apk, out, doc)

    def test_invalid_control_switches(self):
        for key in packer.DEFAULT_CONTROLS:
            for value in (None, "false", 0, 1, [], {}):
                with self.subTest(key=key, value=value), self.assertRaisesRegex(packer.PackError, key):
                    packer.controls_config({key: value})
        for key in ("textInput", "keybord", "left", "right", "wasdPad"):
            with self.subTest(key=key), self.assertRaisesRegex(packer.PackError, key):
                packer.controls_config({key: True})

    def test_app_rejects_invalid_definitions(self):
        self.config = {"id": "com.winlator", "name": "游戏", "version": "1.0.0", "exe": "game.exe", "cwd": "D:/Game"}
        source = self.root
        (source / "game").mkdir(parents=True)
        (source / "game/game.exe").write_bytes(executable_bytes())
        (source / "registry.json").write_text("[]", encoding="utf-8")
        self.write_config()
        for data in ('{"wasd": 1}', '{"fps": "false"}', '[]', '{"wsad": true}', '{"fps":true,"fps":false}'):
            (source / "controls.json").write_text(data, encoding="utf-8")
            with self.subTest(data=data), self.assertRaisesRegex(packer.PackError, "controls.json"):
                packer.validate_pack(self.root)
        (source / "controls.json").write_text("{}", encoding="utf-8")
        for value in (None, False, 0, "  ", "bad\nlabel"):
            self.config["shortName"] = value
            self.write_config()
            with self.subTest(value=value), self.assertRaisesRegex(packer.PackError, "shortName"):
                packer.validate_pack(self.root)
        del self.config["shortName"]
        self.write_config()
        self.assertEqual(packer.validate_pack(self.root).metadata["controls"],
                         dict.fromkeys(packer.DEFAULT_CONTROLS, False))
        (source / "controls.json").write_text('{"wasd":true}', encoding="utf-8")
        self.assertEqual(packer.validate_pack(self.root).metadata["controls"],
                         {**dict.fromkeys(packer.DEFAULT_CONTROLS, False), "wasd": True})
        self.config["registry"] = []
        self.write_config()
        with self.assertRaisesRegex(packer.PackError, "registry"):
            packer.validate_pack(self.root)
        del self.config["registry"]
        self.config["exec"] = "D:/Game/game.exe"
        self.config["cwd"] = "D:/Other"
        self.write_config()
        with self.assertRaisesRegex(packer.PackError, "cwd"):
            packer.validate_pack(self.root)

    def test_classic_tuning_is_opt_in(self):
        self.assertNotIn("tuning", packer.validate_pack(self.root).metadata["runtime"])
        self.config["runtime"]["tuning"] = "pvz-classic"
        self.write_config()
        self.assertEqual(packer.validate_pack(self.root).metadata["runtime"]["tuning"], "pvz-classic")
        self.config["runtime"]["tuning"] = "unknown"
        self.write_config()
        with self.assertRaisesRegex(packer.PackError, "runtime.tuning"):
            packer.validate_pack(self.root)

    def test_init_empty_and_multiple_executables(self):
        empty = self.temp / "New"
        self.assertEqual(packer.main(["init", str(empty), "--layout", "drives"]), 0)
        spec = json.loads((empty / "pack.json").read_text(encoding="utf-8"))
        self.assertTrue((empty / "D").is_dir())
        self.assertTrue((empty / "overlay").is_dir())
        self.assertTrue(packer.pack_runtime.alias_for(spec["app"]["id"]))
        (self.root / "pack.json").unlink()
        (self.game / "install.exe").write_bytes(executable_bytes())
        self.assertEqual(packer.main(["init", str(self.root), "--layout", "drives"]), 1)
        self.assertFalse((self.root / "pack.json").exists())

    def test_custom_application_id_validate_only(self):
        self.config["app"]["id"] = "org.demo.test"
        self.write_config()
        command = [str(self.root), "--validate-only"]
        with patch.object(packer, "build_pack") as build, patch.object(packer.pack_runtime, "PINNED", {}):
            self.assertEqual(packer.main(command), 0)
            with patch.object(packer, "experimental_runtime_profile", return_value={"applicationId": "org.demo.test"}), \
                    patch.object(packer, "stage_experimental_runtime") as verify:
                self.assertEqual(packer.main(command + ["--runtime-candidate", "candidate"]), 0)
                verify.assert_called_once()
                self.assertEqual(verify.call_args.args[-1], "org.demo.test")
            self.config["app"]["id"] = "org." + "x" * 20
            self.write_config()
            self.assertEqual(packer.main(command), 1)
            build.assert_not_called()

    def test_default_output_and_traversal(self):
        app = {"id": "org.demo", "versionName": "1.2.3+meta"}
        dest = packer.output_path(self.temp, self.root, None, app, "debug")
        self.assertEqual(dest, self.temp / "output/org.demo/1.2.3+meta/org.demo-1.2.3+meta-debug.apk")
        self.assertTrue(dest.parent.is_dir())
        for value in ("../secret", "..", "C:\\danger", "nul"):
            app["versionName"] = value
            with self.assertRaises(packer.PackError):
                packer.output_path(self.temp, self.root, None, app, "debug")

    def test_explicit_variant_output_with_mock_gradle(self):
        output = self.temp / "requested.apk"
        repo = self.temp / "repo"
        artifacts = repo / "winlator" / "app" / "build" / "outputs" / "apk" / "debug"
        pack = packer.validate_pack(self.root)
        launcher = repo / 'scripts/pack-smoke/pack-launch.exe'
        launcher.parent.mkdir(parents=True)
        launcher.write_bytes((Path(__file__).parent / 'pack-smoke/pack-launch.exe').read_bytes())

        def fake_gradle(command, *, cwd, check):
            self.assertEqual(command[1], ":app:assembleDebug")
            self.assertEqual(command[3], "-PgamePackVariant=debug")
            self.assertTrue(check)
            generated = cwd / command[2].split("=", 1)[1]
            self.assertTrue(generated.is_relative_to(cwd / "app" / "build" / "generated"))
            artifacts.mkdir(parents=True, exist_ok=True)
            apk = artifacts / "app-debug.apk"
            with zipfile.ZipFile(apk, "w") as archive:
                for path in (generated / "assets").rglob("*"):
                    if path.is_file():
                        archive.write(path, path.relative_to(generated).as_posix())
            (artifacts / "output-metadata.json").write_text(json.dumps({
                "applicationId": "com.winlator", "variantName": "debug", "elements": [
                    {"versionCode": 1, "versionName": "1.0", "outputFile": apk.name}]}), encoding="utf-8")

        identity = dict(id="com.winlator", versionCode=1, versionName="1.0", certificateSha256="a"*64)
        with patch.object(packer.subprocess, "run", side_effect=fake_gradle) as gradle, \
                patch.object(packer.pack_android, "discover"), \
                patch.object(packer.pack_android, "inspect_apk", return_value=identity), \
                patch.object(packer.pack_android, "verify_alignment", return_value=[]) as verify_alignment, \
                patch.object(packer.pack_output.subprocess, "check_output", return_value="revision"):
            packer.build_pack(repo, pack, "debug", output)
            gradle.assert_called_once()
            verify_alignment.assert_called_once()
        self.assertTrue(zipfile.is_zipfile(output))
        _, checksum, report = packer.pack_output.paths(output)
        sha = hashlib.sha256(output.read_bytes()).hexdigest()
        self.assertIn(sha, checksum.read_text())
        self.assertEqual(json.loads(report.read_text())["sha256"], sha)
        self.assertFalse(packer.release_history(repo, identity).exists())
        self.assertEqual(output.read_bytes(), (artifacts / "app-debug.apk").read_bytes())
        self.assertFalse(list((repo / "winlator" / "app" / "build" / "generated" / "pack-game").iterdir()))

    def test_apk_requires_upstream_license_and_notice(self):
        generated = self.temp / "generated"
        document = packer.stage_pack(packer.validate_pack(self.root), generated)
        apk = self.temp / "test.apk"
        for name in ("LGPL-2.1.txt", "NOTICE.txt"):
            omitted = generated / "assets/packaged" / name
            self.assertTrue(omitted.is_file())
            with zipfile.ZipFile(apk, "w") as archive:
                for path in (generated / "assets").rglob("*"):
                    if path.is_file() and path != omitted:
                        archive.write(path, path.relative_to(generated).as_posix())
            with self.assertRaisesRegex(packer.PackError, "missing pack assets.*" + name):
                packer.verify_apk(apk, generated, document)

    def test_corrupt_apk_payload_fails_hash_verification(self):
        generated = self.temp / "generated"
        document = packer.stage_pack(packer.validate_pack(self.root), generated)
        apk = self.temp / "broken.apk"
        with zipfile.ZipFile(apk, "w") as archive:
            manifest = "assets/packaged/pack.json"
            archive.write(generated / manifest, manifest)
            entry = next(item for item in document["files"] if item["path"] == "C/override.ini")
            archive.writestr("assets/packaged/blobs/" + entry["sha256"], b"corrupt")
        with self.assertRaisesRegex(packer.PackError, "bytes do not match"):
            packer.verify_apk(apk, generated, document)


if __name__ == "__main__":
    unittest.main()
