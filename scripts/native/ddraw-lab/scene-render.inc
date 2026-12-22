/* Shared GL state guard and renderer. Session and diagnostic transports are separate. */
#include <EGL/egl.h>
#include <GLES3/gl3.h>
#include <stdlib.h>
#include <stddef.h>
#include <setjmp.h>
#include "replay.h"
#include "return.h"

#define TL_EMBEDDED 1
static jmp_buf failed;
static struct tl_frame frame;
#define CHECK(x) do { if (!(x)) longjmp(failed, __LINE__); } while (0)
#include "gles.inc"
#include "upload.inc"

static GLuint program, vao, vbo;
static EGLContext owner;
static const GLenum switches[] = {
    GL_CULL_FACE, GL_DITHER, GL_STENCIL_TEST, GL_DEPTH_TEST, GL_SCISSOR_TEST,
    GL_RASTERIZER_DISCARD, GL_SAMPLE_ALPHA_TO_COVERAGE, GL_SAMPLE_COVERAGE, GL_BLEND
};
static const GLenum unpack[] = {
    GL_UNPACK_ALIGNMENT, GL_UNPACK_ROW_LENGTH, GL_UNPACK_IMAGE_HEIGHT,
    GL_UNPACK_SKIP_PIXELS, GL_UNPACK_SKIP_ROWS, GL_UNPACK_SKIP_IMAGES
};
#define N(a) (sizeof(a)/sizeof((a)[0]))
struct saved {
    GLint active, tex, sampler, unpack_buf, vao, vbo, program, viewport[4];
    GLint src, dst, src_a, dst_a, eq, eq_a, store[N(unpack)];
    GLboolean mask[4], enabled[N(switches)];
    GLfloat clear[4];
};

static void enter(struct saved *s)
{
    glGetIntegerv(GL_ACTIVE_TEXTURE, &s->active);
    glActiveTexture(GL_TEXTURE0);
    glGetIntegerv(GL_TEXTURE_BINDING_2D_ARRAY, &s->tex);
    glGetIntegerv(GL_SAMPLER_BINDING, &s->sampler);
    glGetIntegerv(GL_PIXEL_UNPACK_BUFFER_BINDING, &s->unpack_buf);
    glGetIntegerv(GL_VERTEX_ARRAY_BINDING, &s->vao);
    glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &s->vbo);
    glGetIntegerv(GL_CURRENT_PROGRAM, &s->program);
    glGetIntegerv(GL_VIEWPORT, s->viewport);
    glGetIntegerv(GL_BLEND_SRC_RGB, &s->src);
    glGetIntegerv(GL_BLEND_DST_RGB, &s->dst);
    glGetIntegerv(GL_BLEND_SRC_ALPHA, &s->src_a);
    glGetIntegerv(GL_BLEND_DST_ALPHA, &s->dst_a);
    glGetIntegerv(GL_BLEND_EQUATION_RGB, &s->eq);
    glGetIntegerv(GL_BLEND_EQUATION_ALPHA, &s->eq_a);
    glGetBooleanv(GL_COLOR_WRITEMASK, s->mask);
    glGetFloatv(GL_COLOR_CLEAR_VALUE, s->clear);
    for (unsigned i = 0; i < N(switches); ++i) {
        s->enabled[i] = glIsEnabled(switches[i]);
        glDisable(switches[i]);
    }
    for (unsigned i = 0; i < N(unpack); ++i) {
        glGetIntegerv(unpack[i], &s->store[i]);
        glPixelStorei(unpack[i], i ? 0 : 4);
    }
    glBindBuffer(GL_PIXEL_UNPACK_BUFFER, 0);
    glBindSampler(0, 0);
    glColorMask(1,1,1,1);
    glBlendEquation(GL_FUNC_ADD);
    glClearColor(0,0,0,1);
}

static void leave(const struct saved *s)
{
    glUseProgram(s->program);
    glBindVertexArray(s->vao);
    glBindBuffer(GL_ARRAY_BUFFER, s->vbo);
    glBindBuffer(GL_PIXEL_UNPACK_BUFFER, s->unpack_buf);
    glBindSampler(0, s->sampler);
    glBindTexture(GL_TEXTURE_2D_ARRAY, s->tex);
    glActiveTexture(s->active);
    glViewport(s->viewport[0], s->viewport[1], s->viewport[2], s->viewport[3]);
    glBlendFuncSeparate(s->src, s->dst, s->src_a, s->dst_a);
    glBlendEquationSeparate(s->eq, s->eq_a);
    glColorMask(s->mask[0], s->mask[1], s->mask[2], s->mask[3]);
    glClearColor(s->clear[0], s->clear[1], s->clear[2], s->clear[3]);
    for (unsigned i = 0; i < N(unpack); ++i) glPixelStorei(unpack[i], s->store[i]);
    for (unsigned i = 0; i < N(switches); ++i)
        if (s->enabled[i]) glEnable(switches[i]); else glDisable(switches[i]);
}

/* All validation and texture updates precede the first target write. */
static int submit(struct live_slot *p)
{
    int error = setjmp(failed);
    if (error) return error;
    EGLContext current = eglGetCurrentContext();
    CHECK(current != EGL_NO_CONTEXT && (!owner || owner == current));
    if (!program) {
        owner = current;
        glGenVertexArrays(1, &vao);
        glBindVertexArray(vao);
        pipeline();
        GLint id;
        glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &id);
        vbo = id;
        glGetIntegerv(GL_CURRENT_PROGRAM, &id);
        program = id;
    } else {
        glBindVertexArray(vao);
        glBindBuffer(GL_ARRAY_BUFFER, vbo);
        glUseProgram(program);
    }
    glUniform1f(glGetUniformLocation(program, "ySign"), p->ref == 5 ? 1.f : -1.f);
#ifdef PVZ_SCENE
    glUniform2f(half_canvas, frame.h.width * .5f, frame.h.height * .5f);
#endif
    glBindTexture(GL_TEXTURE_2D_ARRAY, array_tex);
    upload_live(p);
    draw(ARRAY);
    CHECK(glGetError() == GL_NO_ERROR);
    return 0;
}

#ifdef PVZ_SCENE
static int render_scene(struct live_slot *p, uint32_t length)
{
    if (!decode_scene(p->commands, length, &frame) || !frame.h.textures ||
            frame.tiles[0].width || p->ref != 5 || frame.h.draws < 2 ||
            (owner && owner != eglGetCurrentContext())) return -1;
    /* Retained layouts already have coordinates. Avoid a full height sort
     * and packing of every texture on every warm frame. */
    if ((p->reset || !cache.layers) && !place_tiles(&frame)) return -3;
#else
static int render_scene(struct live_slot *p, FILE *in)
{
    if (!load_frame(in, &frame) || !frame.h.textures || frame.tiles[0].width ||
            (p->ref != 4 && p->ref != 5)) return -1;
#endif
    for (unsigned i = 0; i < frame.h.states; ++i)
        if (!return_state(&frame.states[i])) return -2;
    if (!keep_layout(&cache, &frame, p) || !can_update(&cache, &frame, p)) return -3;
    /* Distinguish a pre-existing GL error from a failure during pipeline
     * creation. Never allocate another VAO just to consume a pending error. */
    if (glGetError() != GL_NO_ERROR) return -6;
    GLint viewport[4];
    glGetIntegerv(GL_VIEWPORT, viewport);
    if (viewport[0] || viewport[1] || viewport[2] != (GLint)frame.h.width ||
            viewport[3] != (GLint)frame.h.height ||
            glCheckFramebufferStatus(GL_DRAW_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE) return -4;
    struct saved saved;
    enter(&saved);
    int error = glGetError() == GL_NO_ERROR ? submit(p) : -7;
    leave(&saved);
    return error;
}
