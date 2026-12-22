"""Check the packaged Wine driver migration against the actual rootfs."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
MAIN = ROOT / 'winlator/app/src/main'
DRIVER = 'opt/wine/lib/wine/x86_64-unix/winealsa.so'


@unittest.skipUnless(all(shutil.which(tool) for tool in ('zstd', 'nasm', 'javac', 'java')),
                     'requires zstd, nasm and a JDK')
class WineAudioClockTest(unittest.TestCase):
    def test_private_driver_upgrade(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            driver = work / DRIVER
            driver.parent.mkdir(parents=True)
            with subprocess.Popen(['zstd', '-dc', MAIN / 'assets/rootfs.tzst'],
                                  stdout=subprocess.PIPE) as proc:
                with tarfile.open(fileobj=proc.stdout, mode='r|') as archive:
                    for entry in archive:
                        if entry.name.removeprefix('./') == DRIVER:
                            driver.write_bytes(archive.extractfile(entry).read())
                while proc.stdout.read(1 << 20):
                    pass
                self.assertEqual(proc.wait(), 0)
            original = driver.read_bytes()
            timer = work / 'timer.bin'
            subprocess.run(['nasm', '-f', 'bin', ROOT / 'scripts/native/winealsa-clock.asm',
                            '-o', timer], check=True)
            expected = original[:0x6501] + timer.read_bytes() + original[0x6530:]
            self.assertEqual(hashlib.sha256(expected).hexdigest(),
                             '97521820f2d380799bee0a37f5cabb2b13d3ba73d6856d11869f52a67ffec2f1')
            runner = work / 'Check.java'
            runner.write_text('''package com.pvzhe.hybrid;
public class Check {
    public static void main(String[] args) throws Exception {
        WineAudioClock.install(new java.io.File(args[0]));
    }
}
''', encoding='ascii')
            subprocess.run(['javac', '-d', work, runner,
                            MAIN / 'java/com/pvzhe/hybrid/WineAudioClock.java'], check=True)
            run = ['java', '-cp', work, 'com.pvzhe.hybrid.Check', work]
            subprocess.run(run, check=True)
            self.assertEqual(driver.read_bytes(), expected)
            stamp = driver.stat().st_mtime_ns
            subprocess.run(run, check=True)
            self.assertEqual(driver.stat().st_mtime_ns, stamp)
            other = bytes([original[0] ^ 1]) + original[1:]
            driver.write_bytes(other)
            subprocess.run(run, check=True)
            self.assertEqual(driver.read_bytes(), other)
