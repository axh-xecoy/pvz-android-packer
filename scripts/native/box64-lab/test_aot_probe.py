"""Synthetic coverage for the optional offline AOT probe. No device or game required."""
import importlib.util
import tempfile
import unittest
from pathlib import Path


@unittest.skipUnless(all(importlib.util.find_spec(m) for m in ('pefile', 'iced_x86', 'unicorn')),
                     'Requires the optional AOT probe dependencies')
class ProbeTest(unittest.TestCase):
    def pairs(self, instructions):
        from aot_probe import decode
        pair = bytes.fromhex(instructions)
        data = pair + b'\x90' * 8
        # Each fixture ends with a short Jcc. Only the two actual instruction
        # boundaries should appear in a trace, never the middle of a prefix.
        return list(decode(data, 0, len(data), {0, len(pair) - 2}))

    def test_all_supported_conditions(self):
        from aot_probe import verify
        pairs = []
        for op in ('39 d8', '83 ff ff', '3d 00 00 00 80', '85 c0', 'f7 c3 ff ff 00 00'):
            for cc in range(16):
                pair = self.pairs(f'{op} {0x70 + cc:02x} 04')
                skip = cc in (10, 11) or (op.startswith(('85', 'f7')) and cc in (2, 3, 6, 7))
                self.assertEqual(len(pair), int(not skip))
                pairs.extend(pair)
        self.assertEqual(verify(pairs)['cases'], 620)

    def test_unsupported_and_missing_trace(self):
        from aot_probe import decode
        for instructions in ('39 08 74 01', '66 39 c8 74 01', '39 c8 74 7f', '39 c8 74 00'):
            self.assertEqual(self.pairs(instructions), [])
        self.assertEqual(list(decode(bytes.fromhex('39 c8 74 01 90 90'), 0, 6, {0})), [])

    def test_offsets_with_truncated_mnemonic(self):
        from aot_probe import offsets
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'test.map'
            path.write_bytes(b'0x1 2 /game/a.exe + 0x11:MOV0x3 1 /game/A.exe + 0x20:JZ\n'
                             b'0x4 1 /game/ba.exe + 0x88:CMP\n')
            self.assertEqual(offsets(path, 'a.exe'), {17, 32})


if __name__ == '__main__':
    unittest.main()
