"""Host checks for the D3D7 boundary probe. Run with unittest or directly."""
import csv
import tempfile
import unittest
from pathlib import Path

from frame_profile import wrap
from summarize_frames import COLUMNS, block_stats, read_frames, summary


class FrameTest(unittest.TestCase):
    def setUp(self):
        self.rows = []
        for seq, kind, span, calls, draw, flip in ((1, 0, 500, 0, 0, 0),
                                                   (2, 1, 540, 4, 220, 60),
                                                   (6, 2, 530, 2, 10, 10)):
            row = dict.fromkeys(COLUMNS, 0)
            row.update(seq=seq, mode=7, hz=10000, elapsed=span, kind=kind, draw_calls=calls,
                       draw_ticks=draw, flip_calls=int(kind != 0), flip_ticks=flip)
            self.rows.append(row)

    def load(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "frames.csv"
            with path.open("w", newline="") as f:
                writer = csv.DictWriter(f, COLUMNS)
                writer.writeheader()
                writer.writerows(self.rows)
            return list(read_frames(path))

    def test_call_weighted_baseline(self):
        data = summary(self.load())
        self.assertEqual(data["d3d7"], 20)
        self.assertEqual(data["flip"], 5)
        self.assertEqual(data["other"], 25)
        self.assertEqual(data["flips_s"], 20)
        self.assertEqual(data["p95_ms"], 50)
        self.assertEqual(data["over50_pct"], 0)

    def test_blocks_keep_missing_thread_samples_out_of_denominator(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "blocks.csv"
            path.write_text("block,mode,first,last,swaps,draws,reads,sched_first,sched_last,runtime_ns,runqueue_ns\n"
                            "a,7,1,2,2,10,0,1,2,3000000,2000000\n"
                            "b,7,6,6,1,2,1,,,,\n", encoding="utf-8")
            data = block_stats(path, self.rows)[7]
            self.assertEqual(data["run_ms"], 3)
            self.assertEqual(data["wait_ms"], 2)
            self.assertEqual(data["gl_draws_swap"], 4)
            self.assertEqual(data["reads_swap"], 1 / 3)
            with self.assertRaises(ValueError):
                block_stats(path, self.rows[:-1])

    def test_reject_overlapping_times(self):
        self.rows[1]["draw_ticks"] = 500
        with self.assertRaises(ValueError):
            self.load()

    def test_reject_mixed_modes_or_missing_control(self):
        self.rows[1]["mode"] = 1
        with self.assertRaises(ValueError):
            summary(self.load())
        with self.assertRaises(ValueError):
            summary(self.load()[:2])

    def test_wrapper_keeps_one_call_and_result(self):
        source = "static HRESULT WINAPI present(int *x,\n    DWORD n)\n{\n    return E_FAIL;\n}"
        text = wrap(source, "present", "FLIP")
        self.assertEqual(text.count("result = profile_impl_present(x, n);"), 1)
        self.assertEqual(text.count("if (SUCCEEDED(result)) profile_present();"), 1)
        self.assertIn("return result;", text)
        with self.assertRaises(ValueError):
            wrap(source + "\n" + source, "present", "FLIP")


if __name__ == "__main__":
    unittest.main()
