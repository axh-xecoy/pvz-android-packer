/* Desktop ANGLE regression. Replay synthetic textures with hostile GL state,
 * then compare with the same scene submitted one command at a time. */
#define TL_GL_TEST
#include "gladio_scene.c"
#include <assert.h>

static struct live_slot input;
static unsigned char merged[W*H*4], single[W*H*4];

static void test(const char *path)
{
    FILE *in = fopen(path, "rb");
    assert(in && load_frame(in, &frame));
    input.reset = 1;
    input.ref = 4;
    input.used = 0;
    for (unsigned i = 1; i <= frame.h.textures; ++i) {
        unsigned n = (frame.tiles[i].width+2)*(frame.tiles[i].height+2)*4;
        assert(n <= LIVE_TEXTURE_BYTES-input.used);
        input.entries[i] = (struct live_entry){i,n};
        for (unsigned j = 0; j < n; ++j) input.updates[input.used++] = (j+7*i) & 255;
    }
    glEnable(GL_SCISSOR_TEST);
    glScissor(20,20,3,4);
    glColorMask(0,0,1,0);
    glPixelStorei(GL_UNPACK_ROW_LENGTH, 37);
    glActiveTexture(GL_TEXTURE3);
    struct saved before = {0}, after = {0};
    enter(&before);
    leave(&before);
    glEnable(GL_TEXTURE_2D); /* invalid GLES capability, simulates a pending error */
    rewind(in);
    assert(render_scene(&input, in) == -6);
    unsigned batches = 0;
    for (unsigned mode = 4; mode <= 5; ++mode) {
        input.ref = mode;
        rewind(in);
        assert(!render_scene(&input,in));
        batches = batch.draws;
        glReadPixels(0,0,W,H,GL_RGBA,GL_UNSIGNED_BYTE,merged);
        enter(&after);
        assert(!memcmp(&before,&after,sizeof(before)));
        glUseProgram(program);
        glBindVertexArray(vao);
        glBindBuffer(GL_ARRAY_BUFFER, vbo);
        glBindTexture(GL_TEXTURE_2D_ARRAY, array_tex);
        draw(SINGLE);
        glReadPixels(0,0,W,H,GL_RGBA,GL_UNSIGNED_BYTE,single);
        assert(!memcmp(single,merged,sizeof(single)));
        leave(&after);
        input.reset = input.used = 0;
        for (unsigned i = 1; i <= frame.h.textures; ++i) input.entries[i].bytes = 0;
        rewind(in);
        assert(!render_scene(&input,in));
        glReadPixels(0,0,W,H,GL_RGBA,GL_UNSIGNED_BYTE,merged);
        assert(!memcmp(single,merged,sizeof(single)));
    }
    rewind(in);
    input.ref = 0;
    assert(render_scene(&input,in) == -1);
    assert(glGetError() == GL_NO_ERROR);
    fclose(in);
    printf("state, cold, retained, rejection OK: %u commands, %u batches\n",frame.h.draws,batches);
}

int main(int argc, char **argv)
{
    EGLDisplay d = eglGetDisplay(EGL_DEFAULT_DISPLAY);
    assert(argc > 1 && eglInitialize(d, NULL, NULL));
    EGLint attr[] = {EGL_SURFACE_TYPE,EGL_PBUFFER_BIT,EGL_RENDERABLE_TYPE,EGL_OPENGL_ES3_BIT,
        EGL_RED_SIZE,8,EGL_GREEN_SIZE,8,EGL_BLUE_SIZE,8,EGL_ALPHA_SIZE,8,EGL_NONE};
    EGLConfig cfg;
    EGLint n;
    assert(eglChooseConfig(d,attr,&cfg,1,&n) && n == 1);
    EGLint dim[] = {EGL_WIDTH,W,EGL_HEIGHT,H,EGL_NONE}, ver[] = {EGL_CONTEXT_CLIENT_VERSION,3,EGL_NONE};
    EGLSurface p = eglCreatePbufferSurface(d,cfg,dim);
    EGLContext ctx = eglCreateContext(d,cfg,EGL_NO_CONTEXT,ver);
    assert(eglMakeCurrent(d,p,p,ctx));
    for (int i = 1; i < argc; ++i) test(argv[i]);
    eglMakeCurrent(d,EGL_NO_SURFACE,EGL_NO_SURFACE,EGL_NO_CONTEXT);
    eglDestroyContext(d,ctx);
    eglDestroySurface(d,p);
    eglTerminate(d);
    return 0;
}
