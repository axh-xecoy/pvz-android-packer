"""Run the touch-independent mouse state machine on a host JDK."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


class MouseButtonsTest(unittest.TestCase):
    def test_holds_switching_and_reset(self):
        here = Path(__file__).resolve().parent
        package = here.parents[1] / "winlator/app/src/main/java/com/pvzhe/hybrid"
        jdk = Path(os.environ["JAVA_HOME"]) / "bin" if os.environ.get("JAVA_HOME") else Path()
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([jdk / "javac", "-encoding", "UTF-8", "-d", tmp,
                            package / "MouseButtons.java", here / "MouseButtonsTest.java"], check=True)
            subprocess.run([jdk / "java", "-ea", "-cp", tmp, "com.pvzhe.hybrid.MouseButtonsTest"], check=True)
