"""Check read-only renderer selection and failures without a phone."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


class Dx11SwitchTest(unittest.TestCase):
    def test_ini(self):
        root = Path(__file__).resolve().parents[2]
        source = root / 'winlator/app/src/main/java/com/pvzhe/hybrid/Dx11Switch.java'
        jdk = Path(os.environ['JAVA_HOME']) / 'bin' if os.environ.get('JAVA_HOME') else Path()
        with tempfile.TemporaryDirectory() as tmp:
            test = Path(tmp) / 'Check.java'
            test.write_text(r'''
package com.pvzhe.hybrid;
import java.nio.charset.StandardCharsets;
class Check {
    public static void main(String[] args) {
        assert Dx11Switch.supportsPanVk("Mali-G925-Immortalis MC12", 4096);
        assert !Dx11Switch.supportsPanVk("Mali-G925-Immortalis MC12", 16384);
        for (String renderer : new String[]{null, "", "Mali-G9250", "Mali-G715", "Adreno (TM) 619"})
            assert !Dx11Switch.supportsPanVk(renderer, 4096);
        for (String s : new String[]{"[DX11]\nEnabled=1", "\ufeff[dx11]\r\n Enabled = 1 ; test\r\n",
                "[Other]\nEnabled=0\n[DX11]\nENABLED=1\n[Audio]\nEnabled=1"}) {
            byte[] data = s.getBytes(StandardCharsets.UTF_8);
            byte[] original = data.clone();
            assert Dx11Switch.readMode(data) == Dx11Switch.Mode.ON;
            assert java.util.Arrays.equals(original, data);
        }
        assert Dx11Switch.readMode("[DX11]\nEnabled=0  ; manual".getBytes(StandardCharsets.UTF_8)) == Dx11Switch.Mode.OFF;
        for (String s : new String[]{"", "[Other]\nEnabled=1", "[DX11]\nEnabled=2",
                "[DX11]\nEnabled=1\nEnabled=0", "[DX11]\nEnabled=1\n[DX11]",
                "[DX11]\n;Enabled=1", "[DX11]\nEnabled=11", "[DX11]\n[Other]\nEnabled=1"}) {
            assert Dx11Switch.readMode(s.getBytes(StandardCharsets.UTF_8)) == Dx11Switch.Mode.INVALID;
        }
        java.util.function.BooleanSupplier never = () -> { throw new AssertionError("unexpected probe"); };
        assert Dx11Switch.select(Dx11Switch.Mode.OFF, true, true, never) == Dx11Switch.Backend.CLASSIC;
        assert Dx11Switch.select(Dx11Switch.Mode.INVALID, false, true, never) == Dx11Switch.Backend.INVALID_CONFIG;
        assert Dx11Switch.select(Dx11Switch.Mode.ON, true, true, never) == Dx11Switch.Backend.TURNIP;
        assert Dx11Switch.select(Dx11Switch.Mode.ON, false, false, never) == Dx11Switch.Backend.UNSUPPORTED;
        assert Dx11Switch.select(Dx11Switch.Mode.ON, false, true, () -> false) == Dx11Switch.Backend.PROBE_FAILED;
        assert Dx11Switch.select(Dx11Switch.Mode.ON, false, true, () -> true) == Dx11Switch.Backend.PANVK;
        for (Dx11Switch.Backend b : Dx11Switch.Backend.values())
            assert (b.error == null) == (b == Dx11Switch.Backend.CLASSIC || b == Dx11Switch.Backend.TURNIP || b == Dx11Switch.Backend.PANVK);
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
