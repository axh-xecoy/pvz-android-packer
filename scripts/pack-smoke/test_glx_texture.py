"""Check the actual Texture handoff with a host JDK and a recording GLES stub."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


GL = """
package android.opengl;
import java.util.*;

public class GLES20 {
    public static final int GL_CLAMP_TO_EDGE=1, GL_LINEAR=2, GL_TEXTURE_2D=3, GL_TEXTURE_WRAP_S=4,
        GL_TEXTURE_WRAP_T=5, GL_TEXTURE_MAG_FILTER=6, GL_TEXTURE_MIN_FILTER=7, GL_TEXTURE0=8,
        GL_UNPACK_ALIGNMENT=9, GL_UNSIGNED_BYTE=10, GL_RGBA=11;
    public static final Set<Integer> textures = new HashSet<>();
    public static final Set<Long> fences = new HashSet<>();
    public static final List<Long> waits = new ArrayList<>();
    public static int name, allocations, updates, finishes, flushes;
    public static long sequence;
    public static boolean fail;
    public static void glGenTextures(int n, int[] ids, int offset) {
        ids[offset] = ++name;
        textures.add(name);
    }
    public static void glDeleteTextures(int n, int[] ids, int offset) {
        for (int i=0; i<n; i++) assert textures.remove(ids[offset+i]);
    }
    public static void glActiveTexture(int unit) {}
    public static void glTexParameteri(int... args) {}
    public static void glPixelStorei(int... args) {}
    public static void glBindTexture(int target, int id) { assert id==0 || textures.contains(id); }
    public static void glTexImage2D(Object... args) {}
    public static void glTexSubImage2D(Object... args) {}
    public static void glCopyTexImage2D(int... args) { allocations++; }
    public static void glCopyTexSubImage2D(int... args) { updates++; }
    public static void glFlush() { flushes++; }
    public static void glFinish() { finishes++; }
}
"""

SYNC = """
package android.opengl;
public class GLES30 extends GLES20 {
    public static final int GL_SYNC_GPU_COMMANDS_COMPLETE=1;
    public static final long GL_TIMEOUT_IGNORED=-1;
    public static long glFenceSync(int condition, int flags) {
        if (fail) return 0;
        fences.add(++sequence);
        return sequence;
    }
    public static void glWaitSync(long id, int flags, long timeout) {
        assert fences.contains(id) && flags==0 && timeout==GL_TIMEOUT_IGNORED;
        waits.add(id);
    }
    public static void glDeleteSync(long id) { assert fences.remove(id); }
}
"""

PROBE = """
package com.winlator.renderer;
import static android.opengl.GLES20.*;
import java.util.Arrays;

public class Probe {
    public static void main(String[] args) {
        Texture t = new Texture(null);
        short w=1080, h=600;
        t.publishGlxFrame(w,h,false);
        int first = t.getTextureId();
        t.beginSampling();
        t.endSampling();
        t.beginSampling(); // Cursor repaint of the same frame.
        t.endSampling();
        t.publishGlxFrame(w,h,true);
        assert t.isFlipY() && t.getTextureId()!=first;
        t.publishGlxFrame(w,h,false); // Skip the unsampled second frame.
        assert !t.isFlipY() && t.getTextureId()==first;
        t.publishGlxFrame(w,h,true);
        t.beginSampling();
        t.endSampling();
        assert waits.equals(Arrays.asList(1L,2L,3L,4L,6L)) : waits;
        assert allocations==2 && updates==2 && textures.size()==2;
        assert fences.size()==2 && flushes==7 && finishes==0;
        t.destroy();
        t.destroy();
        assert fences.isEmpty() && textures.isEmpty();
        fail = true;
        t.publishGlxFrame(w,h,false);
        t.beginSampling();
        t.endSampling();
        assert finishes==2 && fences.isEmpty();
        t.destroy();
        assert textures.isEmpty();
    }
}
"""


class GlxTextureTest(unittest.TestCase):
    def test_producer_and_compositor(self):
        src = Path(__file__).resolve().parents[2] / "winlator/app/src/main/java/com/winlator/renderer"
        jdk = Path(os.environ["JAVA_HOME"]) / "bin" if os.environ.get("JAVA_HOME") else Path()
        with tempfile.TemporaryDirectory() as tmp:
            for name, text in {
                "GLES20": GL, "GLES30": SYNC, "Probe": PROBE,
                "GLES11Ext": "package android.opengl; public class GLES11Ext {public static final int GL_BGRA=1;}",
                "GLES32": "package android.opengl; public class GLES32 {public static void glCopyImageSubData(int... a){}}",
                "Drawable": ("package com.winlator.xserver; public class Drawable {public short width,height;"
                             "public java.nio.ByteBuffer getData(){return null;}}"),
            }.items():
                (Path(tmp) / (name + ".java")).write_text(text, encoding="utf-8")
            subprocess.run([jdk / "javac", "-encoding", "UTF-8", "-d", tmp,
                            src / "Texture.java", *Path(tmp).glob("*.java")], check=True)
            subprocess.run([jdk / "java", "-ea", "-cp", tmp, "com.winlator.renderer.Probe"], check=True)
