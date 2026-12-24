"""Exercise the real glGetIntegerv with a counted, synchronous test transport."""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SOURCE = (ROOT / "gladio/src/gl_calls.c").read_text(encoding="utf-8")
START = SOURCE.index("void glGetIntegerv(")
QUERY = SOURCE[START:SOURCE.index("\n}", START) + 2]

HARNESS = r"""
#include <assert.h>
#include <string.h>
typedef int GLint;
typedef unsigned GLenum;
typedef struct { GLint extensionCount; } Context, *GLXContext;
static struct { GLXContext glxContext; } thread, *currentGLContext = &thread;
static GLint reply;
static struct { void *buffer; int size; } inputBuffer = {&reply, sizeof(reply)};
static int requests, locked;
#define GL_NUM_EXTENSIONS 0x821D
#define GL_CALL_LOCK() do { assert(!locked); locked = 1; } while (0)
#define GL_CALL_UNLOCK() do { assert(locked); locked = 0; } while (0)
#define GL_SEND_CHECKED(...) ++requests
#define GL_RECV_CHECKED() assert(locked)
"""

TEST = r"""
int main(void) {
    Context a = {0}, b = {0};
    GLint value = -1;
    thread.glxContext = &a;
    glGetIntegerv(GL_NUM_EXTENSIONS, &value);
    assert(value == 0 && requests == 1);
    reply = 41;
    glGetIntegerv(GL_NUM_EXTENSIONS, &value);
    assert(value == 41 && requests == 2);
    thread.glxContext = &b;
    reply = 52;
    glGetIntegerv(GL_NUM_EXTENSIONS, &value);
    assert(value == 52 && requests == 3);
    thread.glxContext = &a;
    glGetIntegerv(GL_NUM_EXTENSIONS, &value);
    assert(value == 41 && requests == 3);
    for (int i = 1; i <= 2; ++i) {
        reply = i;
        glGetIntegerv(0x8069 /* GL_TEXTURE_BINDING_2D */, &value);
        assert(value == i && requests == i + 3);
    }
    assert(!locked);
}
"""

if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory) / "extensions.c"
        source.write_text(HARNESS + QUERY + TEST, encoding="utf-8")
        exe = source.with_suffix(".exe")
        subprocess.run(["gcc", "-std=c11", "-O2", "-Wall", "-Werror", str(source), "-o", str(exe)], check=True)
        subprocess.run([str(exe)], check=True)
