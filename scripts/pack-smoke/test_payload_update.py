"""Exercise the Android-independent upgrade code with a real staging directory."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest


class PayloadUpdateTest(unittest.TestCase):
    def test_install_restart_and_upgrade(self):
        here = Path(__file__).resolve().parent
        package = here.parents[1] / "winlator/app/src/main/java/com/pvzhe/hybrid"
        jdk = Path(os.environ["JAVA_HOME"]) / "bin" if os.environ.get("JAVA_HOME") else Path()
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([jdk / "javac", "-encoding", "UTF-8", "-d", tmp,
                            package / "PayloadUpdate.java", here / "PayloadUpdateTest.java"], check=True)
            subprocess.run([jdk / "java", "-ea", "-cp", tmp, "com.pvzhe.hybrid.PayloadUpdateTest", tmp], check=True)
