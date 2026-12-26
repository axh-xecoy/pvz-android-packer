"""Check custom button placement without a running Android device."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


class CustomButtonsTest(unittest.TestCase):
    def test_layout(self):
        here = Path(__file__).resolve().parent
        src = here.parents[1] / "winlator/app/src/main/java/com/pvzhe/hybrid"
        jdk = Path(os.environ["JAVA_HOME"]) / "bin" if os.environ.get("JAVA_HOME") else Path()
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([jdk / "javac", "-encoding", "UTF-8", "-d", tmp,
                            src.parents[1] / "winlator/renderer/ViewTransformation.java",
                            src / "CustomButtonLayout.java", here / "CustomButtonLayoutTest.java"], check=True)
            subprocess.run([jdk / "java", "-ea", "-cp", tmp, "com.pvzhe.hybrid.CustomButtonLayoutTest"], check=True)
