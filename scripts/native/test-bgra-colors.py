"""Exercise the renderer's constant-color path with a stateful GLES stub."""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2] / "winlator/app/src/main/cpp/gladiorenderer"

STUB = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
typedef unsigned GLuint;
typedef float GLfloat;
typedef int GLint, GLsizei;
#define MAX_GENERIC_VERTEX_ATTRIBS 16
#define VERTEX_ATTRIB_COUNT 24
#define VERTEX_ATTRIB_ENABLED 2
#define GL_BGRA 0x80E1
#define GL_VERTEX_ATTRIB_ARRAY_ENABLED 1
#define GL_CURRENT_VERTEX_ATTRIB 2
typedef struct { int state, size; void *pointer; } GLVertexAttrib;
typedef struct { int maxEnabledAttribs; GLVertexAttrib attribs[24]; } GLVertexArrayObject;
typedef struct { GLVertexArrayObject *vao; int arbProgram[2]; } GLClientState;
static struct { GLClientState clientState; } renderer, *currentRenderer = &renderer;
static GLfloat color[16][4];
static GLint enabled[16], calls;
static void glGetVertexAttribiv(GLuint i, int key, GLint *v) {
    assert(key == GL_VERTEX_ATTRIB_ARRAY_ENABLED); *v = enabled[i]; calls++;
}
static void glGetVertexAttribfv(GLuint i, int key, GLfloat *v) {
    assert(key == GL_CURRENT_VERTEX_ATTRIB); memcpy(v, color[i], sizeof(color[i])); calls++;
}
static void glDisableVertexAttribArray(GLuint i) { enabled[i] = 0; calls++; }
static void glEnableVertexAttribArray(GLuint i) { enabled[i] = 1; calls++; }
static void glVertexAttrib4fv(GLuint i, const GLfloat *v) { memcpy(color[i], v, sizeof(color[i])); calls++; }
static void glVertexAttrib4f(GLuint i, float r, float g, float b, float a) {
    assert(!enabled[i]); glVertexAttrib4fv(i, (float[]){r, g, b, a});
}
"""

TEST = r"""
int main(void) {
    GLVertexArrayObject vao = {.maxEnabledAttribs=7};
    renderer.clientState.vao = &vao;
    vao.attribs[2] = (GLVertexAttrib){VERTEX_ATTRIB_ENABLED, GL_BGRA, (void*)16};
    vao.attribs[6] = (GLVertexAttrib){VERTEX_ATTRIB_ENABLED, GL_BGRA, (void*)20};
    BgraUploadGroup group = {.count=2, .stride=32, .stream=true};
    BgraDrawState draw = {0};
    for (int v=0; v<4; ++v) {
        group.scratch[v*32] = v;
        memcpy(group.scratch+v*32+16, (uint8_t[]){5,64,255,128, 255,0,12,9}, 8);
    }
    enabled[2] = 1;
    color[2][1] = 0.75f;
    color[6][2] = 0.25f;
    group.scratch[119] = 0;
    assert(!bindSolidColors(&group, group.scratch, 4, &draw)); /* alpha differs on last vertex */
    group.scratch[119] = 9;
    group.stream = false;
    assert(!bindSolidColors(&group, group.scratch, 4, &draw));
    group.stream = true;
    renderer.clientState.arbProgram[0] = 1;
    assert(!bindSolidColors(&group, group.scratch, 4, &draw));
    assert(!calls && !draw.restore);
    renderer.clientState.arbProgram[0] = 0;
    assert(bindSolidColors(&group, group.scratch, 4, &draw));
    assert(draw.restore && !enabled[2] && !enabled[6]);
    assert(color[2][0]==1 && color[2][2]==5/255.f && color[2][3]==128/255.f);
    assert(color[6][0]==12/255.f && color[6][2]==1 && color[6][3]==9/255.f);
    restoreBgraColors(&draw);
    assert(enabled[2] && !enabled[6] && color[2][1]==0.75f && color[6][2]==0.25f);
}
"""


def extract(file, start, end):
    source = (ROOT / file).read_text(encoding="utf-8")
    i = source.index(start)
    return source[i:source.index(end, i) + len(end)] + "\n"


if __name__ == "__main__":
    code = (STUB + extract("include/gl_context.h", "typedef struct BgraDrawState", "} BgraDrawState;")
            + extract("src/gl_context.c", "typedef struct BgraUploadGroup", "} BgraUploadGroup;")
            + extract("include/bgra_stream.h", "static inline bool isSolidBgraField(", "\n}")
            + extract("src/gl_context.c", "static bool bindSolidColors(", "\n}")
            + extract("src/gl_context.c", "void restoreBgraColors(", "\n}") + TEST)
    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory) / "colors.c"
        exe = source.with_suffix(".exe")
        source.write_text(code, encoding="utf-8")
        subprocess.run(["gcc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror",
                        str(source), "-o", str(exe)], check=True)
        subprocess.run([str(exe)], check=True)
