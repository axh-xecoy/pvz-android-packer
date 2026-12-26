"""Run the touch-independent mouse state machine on a host JDK."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


class MouseButtonsTest(unittest.TestCase):
    def test_holds_switching_and_reset(self):
        here = Path(__file__).resolve().parent
        src = here.parents[1] / "winlator/app/src/main/java/com"
        jdk = Path(os.environ["JAVA_HOME"]) / "bin" if os.environ.get("JAVA_HOME") else Path()
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([jdk / "javac", "-encoding", "UTF-8", "-d", tmp,
                            src / "pvzhe/hybrid/MouseButtons.java", here / "MouseButtonsTest.java",
                            src / "winlator/widget/MouseGesture.java", here / "MouseGestureTest.java"], check=True)
            for test in ("com.pvzhe.hybrid.MouseButtonsTest", "com.winlator.widget.MouseGestureTest"):
                subprocess.run([jdk / "java", "-ea", "-cp", tmp, test], check=True)
