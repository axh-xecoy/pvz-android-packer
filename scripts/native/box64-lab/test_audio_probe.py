import struct
import unittest

from audio_probe import OBSERVED, PREFERRED, VERSION, check_device, check_mapping


class AudioProbeTest(unittest.TestCase):
    def test_device_requires_complete_success(self):
        data = b''.join(struct.pack('<II', step, VERSION if step == 4 else 0)
                        for step in range(1, 10))
        check_device(data)
        for invalid in (data[:-8], data[:-4]+struct.pack('<I', 1), data[8:]+data[:8]):
            with self.assertRaises(ValueError):
                check_device(invalid)

    def test_relocation_requires_three_distinct_loads(self):
        rows = [(0, 0, PREFERRED, 0, VERSION, 1, 0, 0),
                (1, PREFERRED, 0xb60000, 0, VERSION, 1, 0, 0),
                (2, 0, OBSERVED, 0, VERSION, 1, 1, 0)]

        def encode(records):
            return b''.join(struct.pack('<8I', *row) for row in records)

        self.assertEqual(check_mapping(encode(rows)), [PREFERRED, 0xb60000, OBSERVED])
        with self.assertRaises(ValueError):
            check_mapping(encode(rows[:2]))
        for i, field, value in ((1, 1, 0), (1, 2, PREFERRED), (2, 2, 0xb60000),
                                (2, 3, 1114), (2, 4, 0), (2, 5, 0), (2, 6, 0)):
            bad = [list(row) for row in rows]
            bad[i][field] = value
            with self.assertRaises(ValueError):
                check_mapping(encode(bad))
