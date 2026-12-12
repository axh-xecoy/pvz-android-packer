import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('stager', Path(__file__).with_name('stage-runtime-relocation.py'))
stager = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stager)


class RuntimeRelocationTest(unittest.TestCase):
    def test_alias_fits_and_is_private(self):
        alias = stager.alias_for('com.xecoy.pvzhe')
        self.assertEqual(len(alias), len(stager.OLD))
        self.assertEqual(alias, '/data/data/com.xecoy.pvzhe/r________')
        for invalid in ('com.winlator', 'x', 'com.hello/other', 'com.' + 'x' * 50):
            with self.assertRaises(ValueError):
                stager.alias_for(invalid)

    def test_exact_width_ascii_and_utf16(self):
        alias = stager.alias_for('com.xecoy.pvzhe')
        for encoding in stager.ENCODINGS:
            old = stager.OLD + '/tmp/socket\0'
            data = b'AAAA' + old.encode(encoding) + b'BBBB'
            patched, counts = stager.patch_bytes(data, alias)
            self.assertEqual(sum(counts.values()), 1)
            self.assertEqual(len(patched), len(data))
            self.assertEqual(patched, b'AAAA' + (alias + '/tmp/socket\0').encode(encoding) + b'BBBB')

    def test_unlisted_assets_cannot_be_added_or_changed(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(stager, 'PINNED', {}):
            old, candidate = Path(tmp) / 'old', Path(tmp) / 'candidate'
            new = candidate / 'assets'
            old.mkdir()
            new.mkdir(parents=True)
            (old / 'unchanged.bin').write_bytes(b'base')
            (new / 'unchanged.bin').write_bytes(b'base')
            self.assertEqual(stager.verify_candidate(old, candidate, 'com.xecoy.pvzhe', 'unused'), (1, 0))
            (new / 'unchanged.bin').write_bytes(b'edited')
            with self.assertRaisesRegex(ValueError, 'non-relocated asset changed'):
                stager.verify_candidate(old, candidate, 'com.xecoy.pvzhe', 'unused')
            (new / 'extra.bin').touch()
            with self.assertRaisesRegex(ValueError, 'missing or unexpected'):
                stager.verify_candidate(old, candidate, 'com.xecoy.pvzhe', 'unused')

    def test_unrelated_paths_do_not_change(self):
        alias = stager.alias_for('com.xecoy.pvzhe')
        data = (stager.OLD + '-backup\0/data/data/com.winlator/elsewhere\0').encode()
        patched, counts = stager.patch_bytes(data, alias)
        self.assertEqual(patched, data)
        self.assertFalse(counts)


if __name__ == '__main__':
    unittest.main()
