"""Exercise import validation with real directories and ZIPs."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


class ExportTreeTest(unittest.TestCase):
    def test_export_tree(self):
        here = Path(__file__).resolve().parent
        src = here.parents[1] / "winlator/app/src/main/java/com/pvzhe/hybrid"
        jdk = Path(os.environ["JAVA_HOME"]) / "bin" if os.environ.get("JAVA_HOME") else Path()
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([jdk / "javac", "-encoding", "UTF-8", "-d", tmp,
                            src / "ExportTree.java", src / "ExportTransfer.java", src / "ExportText.java",
                            here / "ExportTreeTest.java"], check=True)
            subprocess.run([jdk / "java", "-ea", "-cp", tmp,
                            "com.pvzhe.hybrid.ExportTreeTest", tmp], check=True)
