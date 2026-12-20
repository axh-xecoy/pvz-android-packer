"""Host-only checks for the publication boundary."""
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import pack_android
import pack_output


class ReleaseTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name)
        self.history = self.repo / "output/.history/game.demo.json"
        self.app = dict(id="game.demo", versionCode=10, versionName="1.0.0", certificateSha256="a"*64)
        self.apk = self.repo / "release.apk"
        self.source = self.repo / "snapshot.apk"
        self.source.write_bytes(b"snapshot")

    def publish(self, path, app):
        pack_output.publish(self.repo, self.source, path, app, "release", "demo", "hash", [], self.history)

    def test_publication_rejects_repeat_downgrade_wrong_key_and_package(self):
        self.publish(self.apk, self.app)
        data = self.history.read_bytes()
        new = self.repo / "update.apk"
        for changes in ({"versionCode": 10}, {"versionCode": 9}, {"versionCode": 11, "id": "game.other"},
                        {"versionCode": 11, "certificateSha256": "b"*64}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.publish(new, {**self.app, **changes})
            self.assertEqual(self.history.read_bytes(), data)
            self.assertFalse(new.exists())
        self.publish(new, {**self.app, "versionCode": 11})
        self.assertEqual(json.loads(self.history.read_bytes())["versionCode"], 11)

    def test_sidecar_conflict_keeps_prior_files_and_history(self):
        _, checksum, report = pack_output.paths(self.apk)
        report.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):
            self.publish(self.apk, self.app)
        self.assertEqual(report.read_bytes(), b"keep")
        for path in (self.apk, checksum, self.history, self.history.with_suffix(".lock")):
            self.assertFalse(path.exists())

    def test_concurrent_release_lock(self):
        with pack_output.release_lock(self.history, self.app):
            with self.assertRaisesRegex(ValueError, "another release"):
                self.publish(self.apk, self.app)
        self.assertFalse(self.apk.exists())

    def test_signer_and_android_manifest_are_verified(self):
        cert = self.app["certificateSha256"]
        pack_android.check_identity(self.app, self.app, cert)
        for field, value in (("versionCode", 11), ("versionName", "1.1.0"),
                             ("id", "game.wrong"), ("certificateSha256", "b"*64)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                pack_android.check_identity({**self.app, field: value}, self.app, cert)

    def test_read_signer_and_badging(self):
        tools = pack_android.AndroidTools(*map(Path, ("java", "keytool", "aapt", "jar")))
        signer = "Signer #1 certificate SHA-256 digest: " + self.app["certificateSha256"] + "\n"
        badging = "package: name='game.demo' versionCode='10' versionName='1.0.0' platformBuildVersionName='15'"
        with patch("subprocess.check_output", side_effect=[signer, badging]):
            self.assertEqual(pack_android.inspect_apk(tools, self.apk), self.app)
        for invalid in ("", signer + signer):
            with patch("subprocess.check_output", return_value=invalid), self.assertRaises(ValueError):
                pack_android.inspect_apk(tools, self.apk)

    @staticmethod
    def elf(*segments):
        header = bytearray(64)
        header[:6] = b"\x7fELF\x02\x01"
        struct.pack_into("<H", header, 18, 183)
        struct.pack_into("<Q", header, 32, 64)
        struct.pack_into("<HH", header, 54, 56, len(segments))
        return header + b"".join(struct.pack("<II6Q", *s) for s in segments)

    def test_elf_diagnostic_is_scoped_to_host_libraries(self):
        with zipfile.ZipFile(self.apk, "w") as archive:
            archive.writestr("assets/arm64-v8a/guest.so", b"irrelevant")
            for size in (4096, 16384):
                entry = self.elf((1, 0, 0, 0, 0, 0, 0, size))
                archive.writestr(f"lib/arm64-v8a/lib{size}.so", entry)
            archive.writestr("lib/arm64-v8a/liboffset.so", self.elf((1, 0, 0, 4096, 0, 0, 0, 16384)))
        self.assertEqual(pack_android.underaligned_arm64(self.apk), ["lib4096.so", "liboffset.so"])
        with self.assertRaisesRegex(ValueError, "lib4096.so"):
            pack_android.verify_alignment(None, self.apk)

    def test_relro_must_not_protect_following_writable_data(self):
        with zipfile.ZipFile(self.apk, "w") as archive:
            for name, mem, relro in [("shared", 8192, 4096), ("end", 4096, 4096), ("page", 20000, 16384)]:
                elf = self.elf((1, 6, 0, 16384, 0, 0, mem, 16384),
                               (0x6474e552, 4, 0, 16384, 0, 0, relro, 1))
                archive.writestr(f"lib/arm64-v8a/lib{name}.so", elf)
        self.assertEqual(pack_android.underaligned_arm64(self.apk), ["libshared.so"])

    def test_empty_or_malformed_host_libraries_fail_closed(self):
        for entry in (None, b"not ELF", self.elf()):
            with zipfile.ZipFile(self.apk, "w") as archive:
                if entry is not None:
                    archive.writestr("lib/arm64-v8a/libtest.so", entry)
            with self.assertRaises(ValueError):
                pack_android.underaligned_arm64(self.apk)

    def test_zip_alignment_is_required_even_if_elf_passes(self):
        tools = pack_android.AndroidTools(*map(Path, ("java", "keytool", "bin/aapt2.exe", "jar")))
        with zipfile.ZipFile(self.apk, "w") as archive:
            archive.writestr("lib/arm64-v8a/libtest.so", self.elf((1, 5, 0, 0, 0, 0, 0, 16384)))
        with patch("subprocess.run") as run:
            run.return_value.returncode = 1
            with self.assertRaisesRegex(ValueError, "ZIP alignment"):
                pack_android.verify_alignment(tools, self.apk)
            run.assert_called_once_with([Path("bin/zipalign.exe"), "-c", "-P", "16", "4", self.apk],
                                        capture_output=True)


if __name__ == "__main__":
    unittest.main()
