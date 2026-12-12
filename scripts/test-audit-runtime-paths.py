#!/usr/bin/env python3
"""Synthetic host tests: python -B scripts/test-audit-runtime-paths.py."""

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import shutil
import struct
import subprocess
import tarfile
import tempfile
import unittest
import zipfile


SPEC = importlib.util.spec_from_file_location('audit_runtime_paths', Path(__file__).with_name('audit-runtime-paths.py'))
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)
OLD = b'/data/data/com.winlator/'
NEW = b'/data/user/12/com.example.game/'


def elf(is64, endian):
    ident = b'\x7fELF' + bytes((2 if is64 else 1, 1 if endian == '<' else 2, 1)) + bytes(9)
    eh = struct.Struct(endian + ('HHIQQQIHHHHHH' if is64 else 'HHIIIIIHHHHHH'))
    ph = struct.Struct(endian + ('IIQQQQQQ' if is64 else 'IIIIIIII'))
    dyn = struct.Struct(endian + ('qQ' if is64 else 'iI'))
    phoff = len(ident) + eh.size
    phnum = 3
    interp = OLD + b'files/ld-linux.so\0'
    interp_offset = phoff + phnum * ph.size
    dyn_offset = interp_offset + len(interp)
    strings_offset = dyn_offset + 7 * dyn.size
    strings = bytearray(b'\0')
    tags = []
    for tag, value in ((1, OLD + b'files/liba.so'), (1, b'libb.so'),
                       (15, b'$ORIGIN:' + OLD + b'files/rpath'), (29, NEW + b'files/runpath')):
        tags.append((tag, len(strings)))
        strings += value + b'\0'
    tags += [(5, strings_offset + 4096), (10, len(strings)), (0, 0)]
    tail = b'other absolute path: ' + OLD + b'files/data\0'
    length = strings_offset + len(strings) + len(tail)
    header = ident + eh.pack(2, 183 if is64 else 40, 1, 0, phoff, 0, 0, phoff, ph.size, phnum, 0, 0, 0)
    for kind, offset, size in ((1, 0, length), (3, interp_offset, len(interp)),
                               (2, dyn_offset, len(tags) * dyn.size)):
        fields = (kind, 5, offset, offset + 4096, 0, size, size, 0) if is64 else (
            kind, offset, offset + 4096, 0, size, size, 5, 0)
        header += ph.pack(*fields)
    return header + interp + b''.join(dyn.pack(*tag) for tag in tags) + strings + tail


def tar_bytes():
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode='w') as archive:
        info = tarfile.TarInfo('dir/elf-test')
        data = elf(True, '<')
        info.size = len(data)
        archive.addfile(info, io.BytesIO(data))
        info = tarfile.TarInfo('.wine/dosdevices/z:')
        info.type = tarfile.SYMTYPE
        info.linkname = OLD.decode() + 'files/rootfs'
        archive.addfile(info)
    return stream.getvalue()


class Tests(unittest.TestCase):
    def test_exact_paths_and_encodings(self):
        data = (b'Java_com_winlator and com.winlator, ' + OLD + b'a\0'
                b'/data/data/com.winlator.suffix/b\0/data/data/com.winlator-nope/c\0'
                b'/data/user_de/10/com.example.test\0/sdcard/Android/data/com.example.test/d\0'
                + (OLD.decode() + 'e').encode('utf-16-le') + b'\0\0'
                + (OLD.decode() + 'f').encode('utf-16-be'))
        found = [(package, path) for _, package, path in audit.package_paths(data)]
        self.assertEqual(found, [('com.winlator', OLD.decode() + 'a'),
                                 ('com.winlator.suffix', '/data/data/com.winlator.suffix/b'),
                                 ('com.example.test', '/data/user_de/10/com.example.test'),
                                 ('com.example.test', '/sdcard/Android/data/com.example.test/d'),
                                 ('com.winlator', OLD.decode() + 'e'), ('com.winlator', OLD.decode() + 'f')])

    def test_elf_class_and_endianness(self):
        for is64, endian in ((True, '<'), (False, '>'), (True, '>'), (False, '<')):
            with self.subTest(is64=is64, endian=endian):
                result = audit.Audit('zstd')
                result.file('test.so', io.BytesIO(elf(is64, endian)))
                self.assertEqual({f['kind']: f['path'] for f in result.findings}, {
                    'ELF PT_INTERP': OLD.decode() + 'files/ld-linux.so',
                    'ELF DT_NEEDED': OLD.decode() + 'files/liba.so',
                    'ELF DT_RPATH': OLD.decode() + 'files/rpath',
                    'ELF DT_RUNPATH': NEW.decode() + 'files/runpath',
                    'opaque payload': OLD.decode() + 'files/data',
                })
                self.assertEqual(len(result.findings), 5)

    def test_cli_directory_foreign_policy(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / 'text.conf').write_bytes(OLD + b'files/foo\n')
            (path / 'test.tar').write_bytes(tar_bytes())
            for flags, expected in (([], 0), (['--fail-on-foreign'], 1),
                                    (['--fail-on-foreign', '--allow-package', 'com.winlator'], 1),
                                    (['--fail-on-foreign', '--allow-package', 'com.winlator',
                                      '--allow-package', 'com.example.game'], 0)):
                with self.subTest(flags=flags), contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(audit.main([tmp, '--json', *flags]), expected)
                    findings = json.loads(out.getvalue())['findings']
                    self.assertTrue(any(f['kind'] == 'text' for f in findings))
                    self.assertTrue(any(f['kind'] == 'symlink' for f in findings))

    @unittest.skipUnless(shutil.which('zstd'), 'zstd CLI not installed')
    def test_apk_nested_zstd_and_zip_symlink(self):
        packed = subprocess.run(['zstd', '-qc'], input=tar_bytes(), capture_output=True, check=True).stdout
        with tempfile.TemporaryDirectory() as tmp:
            apk_path = Path(tmp) / 'test.apk'
            with zipfile.ZipFile(apk_path, 'w') as apk:
                apk.writestr('assets/runtime.tzst', packed)
                link = zipfile.ZipInfo('assets/install-link')
                link.create_system = 3
                link.external_attr = 0o120777 << 16
                apk.writestr(link, OLD + b'files/rootfs')
            audit_result = audit.Audit('zstd')
            audit_result.scan(apk_path)
            self.assertEqual(audit_result.archives, 2)
            rows = {(f['file'], f['kind']) for f in audit_result.findings}
            self.assertIn(('assets/runtime.tzst!dir/elf-test', 'ELF PT_INTERP'), rows)
            self.assertIn(('assets/runtime.tzst!.wine/dosdevices/z:', 'symlink'), rows)
            self.assertIn(('assets/install-link', 'symlink'), rows)

    def test_incomplete_scan_does_not_pass_gate(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stderr(io.StringIO()) as error:
            (Path(tmp) / 'broken.so').write_bytes(b'\x7fELF')
            self.assertEqual(audit.main([tmp, '--fail-on-foreign']), 2)
            self.assertIn('broken.so', error.getvalue())


if __name__ == '__main__':
    unittest.main()
