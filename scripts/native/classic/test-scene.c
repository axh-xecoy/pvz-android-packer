/* Android offscreen regression. No game, Wine, window or texture captures. */
#include <assert.h>
#include "scene_channel.c"
#include "present_orientation.h"

static uint32_t width, height;

static void test_orientation(void)
{
    PresentOrientation frame = {0};
    /* Observed on Adreno 619: the same inverted display blit was read from
     * its destination on a new context and from its source after warm-up. */
    const unsigned reads[] = {54, 54, 54, 55, 55, 54, 55};
    for (unsigned i = 0; i < sizeof(reads) / sizeof(*reads); ++i) {
        recordColorBlit(&frame, 55, 54, 54, 1080, 600, 0, 600, 0, 600, 1080, 0);
        assert(presentFlipY(&frame, reads[i], true) == (reads[i] == 54));
        assert(presentFlipY(&frame, reads[i], false) == (reads[i] == 54));
    }
    recordColorBlit(&frame, 7, 8, 8, 800, 600, 600, 0, 0, 0, 800, 600);
    assert(presentFlipY(&frame, 8, false));
    assert(!presentFlipY(&frame, 8, true)); /* no stale inversion */
    recordColorBlit(&frame, 7, 8, 8, 800, 600, 0, 600, 0, 600, 800, 0);
    recordColorBlit(&frame, 7, 8, 8, 800, 600, 0, 600, 0, 0, 800, 600);
    assert(!presentFlipY(&frame, 8, true));
    recordColorBlit(&frame, 7, 8, 8, 800, 600, 0, 600, 0, 600, 400, 0);
    assert(!presentFlipY(&frame, 8, true));
    recordColorBlit(&frame, 7, 8, 9, 800, 600, 0, 600, 0, 600, 800, 0);
    assert(!presentFlipY(&frame, 8, false));
    frame.drewGeometry = true;
    assert(presentFlipY(&frame, 7, false));
    frame.drewGeometry = true;
    assert(!presentFlipY(&frame, 7, true));
}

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
    struct tl_header h = {TL_MAGIC,width,height,2,6,1,1,0};
    struct tl_state s = {
        .blend=1,.src=5,.dst=6,.op=1,.cull=1,.addr_u=3,.addr_v=3,.mag=1,.minify=1,
        .color_op=4,.color1=2,.color2=1,.alpha_op=4,.alpha1=2,.alpha2=1};
    struct tl_draw d = {4,0x1c4,3,1,1,1,0,0};
    struct tl_vertex v[] = {{0,0,0,1,0,0,0,0}, {width,0,0,1,0,0,0,0}, {0,height,0,1,0,0,0,0}};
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

/* Wine already drew the first triangle. Add green over blue, then alpha
 * blend red. Reordering the runs or reusing one blend factor changes RGB. */
static void check_blend_runs(void)
{
    glClearColor(0,0,1,1);
    glClear(GL_COLOR_BUFFER_BIT);
    glBlendFuncSeparate(GL_ONE, GL_ZERO, GL_ZERO, GL_ONE);
    publish(0);
    struct tl_header h;
    struct tl_state s[2];
    struct tl_draw d[3];
    struct tl_vertex v[9];
    unsigned char *out = slot->commands;
    memcpy(&h, out, sizeof(h));
    memcpy(s, out + sizeof(h), sizeof(*s));
    memcpy(d, out + sizeof(h) + sizeof(*s), 2*sizeof(*d));
    memcpy(v, out + sizeof(h) + sizeof(*s) + 2*sizeof(*d), 6*sizeof(*v));
    h.draws = 3;
    h.states = 2;
    h.vertices = 9;
    s[1] = s[0];
    s[1].dst = 2;
    d[2] = d[0];
    d[1].state = d[1].barrier = 1;
    d[2].barrier = 2;
    memcpy(v+6, v, 3*sizeof(*v));
    memcpy(out, &h, sizeof(h)); out += sizeof(h);
    memcpy(out, s, sizeof(s)); out += sizeof(s);
    memcpy(out, d, sizeof(d)); out += sizeof(d);
    memcpy(out, v, sizeof(v)); out += sizeof(v);
    slot->length = out-slot->commands;
    marker();
    assert(slot->status == RETURNED && batch.draws == (dual_source ? 1 : 3));
    GLubyte rgb[4];
    glReadPixels(10,10,1,1,GL_RGBA,GL_UNSIGNED_BYTE,rgb);
    assert(abs(rgb[0]-128)<=1 && abs(rgb[1]-64)<=1 && abs(rgb[2]-127)<=1);
    assert(abs(rgb[3]-191)<=2);
    GLint dst, dst_alpha;
    glGetIntegerv(GL_BLEND_DST_RGB, &dst);
    glGetIntegerv(GL_BLEND_DST_ALPHA, &dst_alpha);
    assert(dst == GL_ZERO && dst_alpha == GL_ONE && glGetError() == GL_NO_ERROR);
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
    glReadPixels(width-20,5,1,1,GL_RGBA,GL_UNSIGNED_BYTE,rgb);
    assert(abs(rgb[1]-128)<=1);
    glReadPixels(5,height-20,1,1,GL_RGBA,GL_UNSIGNED_BYTE,rgb);
    assert(abs(rgb[1]-128)<=1);
    glReadPixels(width/2+20,height/2+20,1,1,GL_RGBA,GL_UNSIGNED_BYTE,rgb);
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
    test_orientation();
    EGLDisplay d = eglGetDisplay(EGL_DEFAULT_DISPLAY);
    assert(eglInitialize(d,NULL,NULL));
    EGLint config[] = {EGL_SURFACE_TYPE,EGL_PBUFFER_BIT,EGL_RENDERABLE_TYPE,EGL_OPENGL_ES3_BIT,
        EGL_RED_SIZE,8,EGL_GREEN_SIZE,8,EGL_BLUE_SIZE,8,EGL_ALPHA_SIZE,8,EGL_NONE};
    EGLConfig fmt;
    EGLint n;
    assert(eglChooseConfig(d,config,&fmt,1,&n) && n);
    EGLint size[] = {EGL_WIDTH,1280,EGL_HEIGHT,768,EGL_NONE}, ver[] = {EGL_CONTEXT_CLIENT_VERSION,3,EGL_NONE};
    EGLSurface surface = eglCreatePbufferSurface(d,fmt,size);
    uint64_t first = connect_slot();
    slot->software_canvas = scene_canvas_id(1080, 600);
    uint64_t second = connect_slot();
    finish_channel(first);
    assert(slot);
    assert(!scene_take_software_present(1080, 600));
    slot->software_canvas = scene_canvas_id(800, 600);
    assert(!scene_take_software_present(1080, 600));
    assert(scene_take_software_present(800, 600));
    assert(!scene_take_software_present(800, 600));
    slot->software_canvas = scene_canvas_id(1080, 600);
    slot->software_canvas = 0; /* Direct3D resumed before the next swap */
    assert(!scene_take_software_present(1080, 600));
    for (int pass=0; pass<2; ++pass) {
        EGLContext ctx = eglCreateContext(d,fmt,EGL_NO_CONTEXT,ver);
        assert(eglMakeCurrent(d,surface,surface,ctx));
        width = 800; height = 600;
        glViewport(0,0,width,height);
        /* Reject unsupported destination factors before touching the target. */
        glClearColor(0,0,1,1);
        glClear(GL_COLOR_BUFFER_BIT);
        publish(1);
        uint32_t invalid_dst = 3;
        memcpy(slot->commands + sizeof(struct tl_header) + offsetof(struct tl_state, dst),
                &invalid_dst, sizeof(invalid_dst));
        marker();
        assert(slot->status == REJECTED && slot->reset);
        GLubyte rejected[4];
        glReadPixels(10,10,1,1,GL_RGBA,GL_UNSIGNED_BYTE,rejected);
        assert(!rejected[0] && !rejected[1] && rejected[2] == 255);
        publish(0);
        marker();
        assert(slot->status==REJECTED && slot->reset);
        const int sizes[][2]={{800,600},{880,600},{1080,600},{1024,768},{1279,719},{800,600}};
        for (unsigned i=0;i<sizeof(sizes)/sizeof(sizes[0]);++i) {
            width = sizes[i][0]; height = sizes[i][1];
            glViewport(0,0,width,height);
            check_frame(i==0);
            check_blend_runs();
            GLint viewport[4];
            glGetIntegerv(GL_VIEWPORT,viewport);
            assert(!viewport[0] && !viewport[1] && viewport[2]==(GLint)width && viewport[3]==(GLint)height);
        }
        glViewport(0,0,width-1,height);
        publish(0);
        marker();
        assert(slot->status==REJECTED && slot->reset);
        glViewport(0,0,width,height);
        width=0;
        publish(1);
        marker();
        assert(slot->status==REJECTED);
        width=800;
        check_frame(1);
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
    assert(!scene_take_software_present(800, 600));
    eglDestroySurface(d,surface);
    eglTerminate(d);
    puts("OK: dynamic canvases, viewport mismatch, invalid size, cancellation, ordered alpha/additive runs, rejection, GL state, two contexts");
    return 0;
}
