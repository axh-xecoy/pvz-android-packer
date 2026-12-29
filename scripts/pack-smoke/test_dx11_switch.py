"""Check Vulkan provider choice and classic display settings."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


class Dx11SwitchTest(unittest.TestCase):
    def test_graphics(self):
        root = Path(__file__).resolve().parents[2]
        source = root / 'winlator/app/src/main/java/com/pvzhe/hybrid/Dx11Switch.java'
        jdk = Path(os.environ['JAVA_HOME']) / 'bin' if os.environ.get('JAVA_HOME') else Path()
        with tempfile.TemporaryDirectory() as tmp:
            test = Path(tmp) / 'Check.java'
            test.write_text(r'''
package com.pvzhe.hybrid;
class Check {
    public static void main(String[] args) {
        for (String gpu : new String[]{"Adreno (TM) 619", "Adreno 830", "Qualcomm Adreno", "ADRENO740"}) {
            assert Dx11Switch.useTurnip(gpu);
        }
        for (String gpu : new String[]{null, "", "Mali-G925", "Mali-G76", "PowerVR", "Xclipse 920", "Other"}) {
            assert !Dx11Switch.useTurnip(gpu);
        }
        String game = "\n[Software\\\\PopCap\\\\PlantsVsZombies";
        String initial = game + "]\n\"CurUser\"=\"Player\"\n";
        String test = game + "\\\\Test3D] 123\n#time=123\n\"DisplayGUID\"=hex:01"
                + ",aa,bb,cc,dd,ee,ff,00,11,22,33,44,55,66,77,88\n\"FailureReason\"=\"\"\n";
        String other = "\n[Other]\n\"Is3D\"=dword:00000001\n";
        String failure = "Additive blend not supported.";
        String alpha = "Alpha blend Not Supported";
        String changed = test.replace("hex:01", "hex:02").replace("=\"\"", "=\"" + failure + "\"");
        for (int i = 0; i < 2; ++i) {
            String choice = "\"Is3D\"=dword:0000000" + i + "\n";
            String classic = initial + choice + test + other;
            String saved = Dx11Switch.saveClassicDisplay(classic);
            String dx = initial + changed + other;
            assert Dx11Switch.restoreClassicDisplay(dx, saved).equals(classic);
            assert Dx11Switch.restoreClassicDisplay(dx, "").equals(dx);
            assert Dx11Switch.saveClassicDisplay(dx).isEmpty();
            String explicit = initial + "\"Is3D\"=dword:00000000\n";
            assert Dx11Switch.restoreClassicDisplay(explicit + changed, saved).equals(explicit + test);
            String pan = dx.replace(failure, alpha);
            assert Dx11Switch.restoreClassicDisplay(pan, saved).equals(classic);
            assert Dx11Switch.restoreClassicDisplay(explicit + changed.replace(failure, alpha), saved)
                    .equals(explicit + test);
            assert Dx11Switch.restoreClassicDisplay(pan, "").equals(pan);
            for (String skip : new String[]{classic, dx.replace(failure, "unknown"),
                    pan.replace("hex:02", "hex:01"), pan.replace(alpha, alpha + " (unknown)"),
                    dx.replace("hex:02", "hex:01")})
                assert Dx11Switch.restoreClassicDisplay(skip, saved).equals(skip);
        }
    }
}
''', encoding='utf-8')
            subprocess.run([jdk / 'javac', '-d', tmp, source, test], check=True)
            subprocess.run([jdk / 'java', '-ea', '-cp', tmp, 'com.pvzhe.hybrid.Check'], check=True)
