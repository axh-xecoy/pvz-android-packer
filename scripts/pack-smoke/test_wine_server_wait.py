"""Exercise the packaged boot guard against a lock owned by another process."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


class WineServerWaitTest(unittest.TestCase):
    def test_live_and_stale_server(self):
        root = Path(__file__).resolve().parents[2]
        package = root / "winlator/app/src/main/java/com/pvzhe/hybrid"
        jdk = Path(os.environ["JAVA_HOME"]) / "bin" if os.environ.get("JAVA_HOME") else Path()
        with tempfile.TemporaryDirectory() as tmp:
            probe = Path(tmp) / "Probe.java"
            probe.write_text("""
package com.pvzhe.hybrid;

public class Probe {
    public static void main(String[] args) throws Exception {
        try {
            long waited = WineServerWait.awaitExit(new java.io.File(args[0]), 123, 100);
            assert waited == 0;
            System.out.println("ready");
        } catch (java.io.IOException e) {
            if (!e.getMessage().contains("上一次游戏")) throw e;
            System.out.println("busy");
        }
    }
}
""", encoding="utf-8")
            subprocess.run([jdk / "javac", "-encoding", "UTF-8", "-d", tmp,
                            package / "WineServerWait.java", probe], check=True)

            def check(expected):
                result = subprocess.check_output([jdk / "java", "-ea", "-cp", tmp,
                                                  "com.pvzhe.hybrid.Probe", tmp], timeout=10)
                self.assertEqual(result.strip(), expected)

            check(b"ready")
            lock = Path(tmp) / ".wine-123/server-fe29-25fc9b/lock"
            lock.parent.mkdir(parents=True)
            check(b"ready")
            self.assertFalse(lock.exists())
            with lock.open("wb") as owner:
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(owner.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.lockf(owner, fcntl.LOCK_EX | fcntl.LOCK_NB, 1)
                check(b"busy")
            check(b"ready")
            self.assertTrue(lock.exists())
