"""Exercise packaged ALSA transfer boundaries without a device."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


SOURCE = (Path(__file__).resolve().parents[1] / 'winlator/app/src/main/java'
          / 'com/winlator/alsaserver/StereoPcmBoundary.java')


@unittest.skipUnless(shutil.which('javac') and shutil.which('java'), 'requires a JDK')
class StereoPcmBoundaryTest(unittest.TestCase):
    def test_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            check = Path(tmp) / 'Check.java'
            check.write_text('''package com.winlator.alsaserver;
import java.nio.*;

public class Check {
    static ByteBuffer block(float value) {
        ByteBuffer b = ByteBuffer.allocateDirect(480 * 8).order(ByteOrder.LITTLE_ENDIAN);
        while (b.hasRemaining()) b.putFloat(value).putFloat(-value);
        b.rewind();
        return b;
    }

    public static void main(String[] args) {
        StereoPcmBoundary edge = new StereoPcmBoundary();
        ByteBuffer restart = block(.001f).putLong(0, 0);
        edge.smooth(restart, 48000);
        assert restart.getLong(0) == 0;
        edge.smooth(block(.1f), 48000);
        edge.smooth(restart, 48000);
        assert restart.position() == 0 && restart.remaining() == 480 * 8;
        float last = .1f;
        for (int i = 0; i < 48; i++) {
            float sample = restart.getFloat(i * 8);
            assert sample <= last && last - sample < .004f;
            assert restart.getFloat(i * 8 + 4) == -sample;
            last = sample;
        }
        assert last == .001f && restart.getFloat(48 * 8) == last;
        for (ByteBuffer b : new ByteBuffer[] {block(0), block(.05f).putLong(0, 0),
                block(.001f), block(.001f).putFloat(0, 0),
                block(.001f).putLong(0, 0).asReadOnlyBuffer()}) {
            edge.smooth(block(.1f), 48000);
            ByteBuffer copy = ByteBuffer.allocate(b.remaining());
            copy.put(b.duplicate()).flip();
            edge.smooth(b, 48000);
            assert copy.equals(b);
        }
        edge.smooth(block(.1f), 48000);
        edge.reset();
        restart.putLong(0, 0);
        edge.smooth(restart, 48000);
        assert restart.getLong(0) == 0;
    }
}
''', encoding='ascii')
            subprocess.run(['javac', '-d', tmp, SOURCE, check], check=True)
            subprocess.run(['java', '-ea', '-cp', tmp, 'com.winlator.alsaserver.Check'], check=True)
