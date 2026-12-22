/* Android offscreen regression. No game, Wine, window or texture captures. */
#include <assert.h>
#include "scene_channel.c"

static uint64_t connect_slot(void)
{
    char path[] = "test-scene-XXXXXX";
    int fd = mkstemp(path);
    assert(fd != -1);
    close(fd);
    uint64_t ticket = open_channel(path);
    assert(ticket && slot->magic == SCENE_MAGIC && slot->status == IDLE);
    slot->status = CONNECTED;
    scene_draw(NULL, 0);
    assert(slot->status == REQUEST && access(path, F_OK) != 0);
    return ticket;
}

static void publish(int cold)
{
    struct tl_header h = {TL_MAGIC,W,H,2,6,1,1,0};
    struct tl_state s = {
        .blend=1,.src=5,.dst=6,.op=1,.cull=1,.addr_u=3,.addr_v=3,.mag=1,.minify=1,
        .color_op=4,.color1=2,.color2=1,.alpha_op=4,.alpha1=2,.alpha2=1};
    struct tl_draw d = {4,0x1c4,3,1,1,1,0,0};
    struct tl_vertex v[] = {{0,0,0,1,0,0,0,0}, {200,0,0,1,0,0,0,0}, {0,200,0,1,0,0,0,0}};
    unsigned char *out = slot->commands;
#define PUT(x) do { memcpy(out,&x,sizeof(x)); out += sizeof(x); } while (0)
    PUT(h); PUT(s); PUT(d); PUT(d);
    for (int i=0; i<3; ++i) v[i].diffuse = 0x80ff0000;
    PUT(v); /* Wine has already issued this red triangle. Never issue it twice. */
    for (int i=0; i<3; ++i) v[i].diffuse = 0x8000ff00;
    PUT(v);
#undef PUT
    slot->length = out-slot->commands;
    slot->entries[1].stamp = 1;
    slot->used = slot->entries[1].bytes = cold ? 36 : 0;
    memset(slot->updates,255,36);
    slot->ref = 5;
    ++slot->seq;
    slot->status = PUBLISHED;
}

static void marker(void)
{
    uint32_t sig[] = {0x7da3b517, slot->seq, 0x3ec00000, 0x3f200000};
    scene_draw((unsigned char *)sig,sizeof(sig));
}

static void check_frame(int cold)
{
    glClearColor(0,0,1,1);
    glClear(GL_COLOR_BUFFER_BIT);
    glEnable(GL_SCISSOR_TEST);
    glScissor(0,0,50,50);
    glClearColor(0.5,0,0.5,1);
    glClear(GL_COLOR_BUFFER_BIT);
    glActiveTexture(GL_TEXTURE3);
    glPixelStorei(GL_UNPACK_ROW_LENGTH, 49);
    glColorMask(0,1,0,1);
    publish(cold);
    uint32_t stale[] = {0x7da3b517, slot->seq-1, 0x3ec00000, 0x3f200000};
    scene_draw((unsigned char *)stale,sizeof(stale));
    assert(slot->status == PUBLISHED);
    marker();
    assert(slot->status == RETURNED);
    marker(); /* duplicate delivery is a no-op */
    GLubyte rgb[4];
    glReadPixels(10,10,1,1,GL_RGBA,GL_UNSIGNED_BYTE,rgb);
    assert(abs(rgb[0]-64)<=1 && abs(rgb[1]-128)<=1 && abs(rgb[2]-64)<=1);
    glReadPixels(500,500,1,1,GL_RGBA,GL_UNSIGNED_BYTE,rgb);
    assert(!rgb[0] && !rgb[1] && rgb[2]==255);
    GLint active, row;
    GLboolean mask[4];
    glGetBooleanv(GL_COLOR_WRITEMASK,mask);
    glGetIntegerv(GL_ACTIVE_TEXTURE,&active);
    glGetIntegerv(GL_UNPACK_ROW_LENGTH,&row);
    assert(glIsEnabled(GL_SCISSOR_TEST) && !mask[0] && mask[1] && !mask[2] && mask[3]);
    assert(active==GL_TEXTURE3 && row==49 && glGetError()==GL_NO_ERROR);
    glDisable(GL_SCISSOR_TEST);
    glColorMask(1,1,1,1);
}

int main(void)
{
    EGLDisplay d = eglGetDisplay(EGL_DEFAULT_DISPLAY);
    assert(eglInitialize(d,NULL,NULL));
    EGLint config[] = {EGL_SURFACE_TYPE,EGL_PBUFFER_BIT,EGL_RENDERABLE_TYPE,EGL_OPENGL_ES3_BIT,
        EGL_RED_SIZE,8,EGL_GREEN_SIZE,8,EGL_BLUE_SIZE,8,EGL_ALPHA_SIZE,8,EGL_NONE};
    EGLConfig fmt;
    EGLint n;
    assert(eglChooseConfig(d,config,&fmt,1,&n) && n);
    EGLint size[] = {EGL_WIDTH,W,EGL_HEIGHT,H,EGL_NONE}, ver[] = {EGL_CONTEXT_CLIENT_VERSION,3,EGL_NONE};
    EGLSurface surface = eglCreatePbufferSurface(d,fmt,size);
    uint64_t first = connect_slot();
    uint64_t second = connect_slot();
    finish_channel(first);
    assert(slot);
    for (int pass=0; pass<2; ++pass) {
        EGLContext ctx = eglCreateContext(d,fmt,EGL_NO_CONTEXT,ver);
        assert(eglMakeCurrent(d,surface,surface,ctx));
        glViewport(0,0,W,H);
        publish(0);
        marker();
        assert(slot->status==REJECTED && slot->reset);
        check_frame(1);
        check_frame(0);
        publish(0);
        slot->length = LIVE_FRAME_BYTES+1;
        marker();
        assert(slot->status==REJECTED);
        slot->status = CANCELLED;
        assert(!scene_commit() && slot->status==CANCELLED);
        scene_destroy(ctx);
        assert(!program && !cache.layers && !owner);
        eglMakeCurrent(d,EGL_NO_SURFACE,EGL_NO_SURFACE,EGL_NO_CONTEXT);
        eglDestroyContext(d,ctx);
    }
    finish_channel(second);
    assert(!slot && !scene_active);
    eglDestroySurface(d,surface);
    eglTerminate(d);
    puts("OK: channel lifecycle, cancellation, stale marker, alpha, partial frame, GL state, two contexts");
    return 0;
}
