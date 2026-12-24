/* Shared GLES3 pipeline for offline replay and the isolated Gladio probe. */
enum { W = 1080, H = 600 };
static struct batch batch;
static GLint alpha_test, repeat_tile, half_canvas;

static int dual_source;
#ifndef GL_ONE_MINUS_SRC1_ALPHA_EXT
#define GL_ONE_MINUS_SRC1_ALPHA_EXT 0x88FB
#endif

static GLuint shader(GLenum type, const char *source)
{
    GLuint s = glCreateShader(type);
    glShaderSource(s, 1, &source, NULL);
    glCompileShader(s);
    GLint ok;
    glGetShaderiv(s, GL_COMPILE_STATUS, &ok);
    if (!ok) {
        char msg[1024];
        glGetShaderInfoLog(s, sizeof(msg), NULL, msg);
        fprintf(stderr, "%s\n", msg);
        glDeleteShader(s);
        return 0;
    }
    return s;
}

static GLuint sprite_program(int dual)
{
    GLuint vs = shader(GL_VERTEX_SHADER,
        "#version 300 es\nlayout(location=0) in vec4 pos; layout(location=1) in vec3 uv;"
        "layout(location=2) in vec4 argb; out vec3 st; out vec4 tint;"
        "uniform float ySign; uniform vec2 halfCanvas;"
        "void main(){ vec2 xy=(pos.xy+0.5)/halfCanvas-1.;"
        "gl_Position=vec4(xy.x,ySign*xy.y,2.*pos.z-1.,1.)/pos.w; st=uv; tint=argb.bgra; }");
    if (!vs) return 0;
    static const char fragment[] =
        "precision highp float; in vec3 st; in vec4 tint;"
        "uniform highp sampler2DArray pages; uniform float ref;\n"
        "#ifdef DUAL\n"
        "layout(location=0,index=0) out vec4 frag; layout(location=0,index=1) out vec4 factor;\n"
        "#else\n out vec4 frag;\n#endif\n"
        "uniform vec4 tile; void main(){ vec2 uv=st.xy;"
        "if(tile.z>0.) uv=tile.xy+fract(uv)*tile.zw;"
        "float layer=st.z;\n#ifdef DUAL\n"
        "bool add=layer>LAYERS-0.5; if(add) layer-=LAYERS;\n#endif\n"
        "frag=layer<0. ? tint : texture(pages,vec3(uv,layer))*tint; if(frag.a<=ref)discard;\n"
        "#ifdef DUAL\n factor=vec4(add ? 0.0 : frag.a);\n#endif\n}";
    char source[sizeof(fragment)+160];
    snprintf(source, sizeof(source), "#version 300 es\n%s#define LAYERS %d.0\n%s",
            dual ? "#extension GL_EXT_blend_func_extended : require\n#define DUAL\n" : "", MAX_LAYERS, fragment);
    GLuint fs = shader(GL_FRAGMENT_SHADER, source);
    if (!fs) { glDeleteShader(vs); return 0; }
    GLuint p = glCreateProgram();
    glAttachShader(p, vs);
    glDeleteShader(vs);
    glAttachShader(p, fs);
    glDeleteShader(fs);
    glLinkProgram(p);
    GLint ok;
    glGetProgramiv(p, GL_LINK_STATUS, &ok);
    if (!ok) { glDeleteProgram(p); return 0; }
    return p;
}

static void pipeline(void)
{
    GLuint p = 0;
#ifdef PVZ_SCENE
    GLint n = 0;
    glGetIntegerv(GL_NUM_EXTENSIONS, &n);
    for (GLint i = 0; i < n; ++i) {
        const char *name = (const char *)glGetStringi(GL_EXTENSIONS, i);
        if (name && !strcmp(name, "GL_EXT_blend_func_extended")) {
            p = sprite_program(1);
            break;
        }
    }
#endif
    dual_source = !!p;
    if (!p) p = sprite_program(0);
    CHECK(p);
    glUseProgram(p);
    glUniform1i(glGetUniformLocation(p, "pages"), 0);
    glUniform1f(glGetUniformLocation(p, "ySign"), -1.f);
    half_canvas = glGetUniformLocation(p, "halfCanvas");
    CHECK(half_canvas >= 0);
    alpha_test = glGetUniformLocation(p, "ref");
    repeat_tile = glGetUniformLocation(p, "tile");
    GLuint buf;
    glGenBuffers(1, &buf);
    glBindBuffer(GL_ARRAY_BUFFER, buf);
    GLsizei stride = sizeof(struct gpu_vertex);
    glVertexAttribPointer(0, 4, GL_FLOAT, GL_FALSE, stride, NULL);
    glVertexAttribPointer(1, 3, GL_FLOAT, GL_FALSE, stride, (void *)offsetof(struct gpu_vertex,u));
    glVertexAttribPointer(2, 4, GL_UNSIGNED_BYTE, GL_TRUE, stride, (void *)offsetof(struct gpu_vertex,argb));
    for (int i = 0; i < 3; ++i) glEnableVertexAttribArray(i);
#ifndef PVZ_SCENE
    glUniform2f(half_canvas, W * .5f, H * .5f);
    glViewport(0, 0, W, H);
#endif
    glClearColor(0, 0, 0, 1);
    glDisable(GL_DITHER);
    CHECK(glGetError() == GL_NO_ERROR);
}

static void apply(const struct tl_state *s)
{
    static const GLenum blend[] = {0, GL_ZERO, GL_ONE, GL_SRC_COLOR, GL_ONE_MINUS_SRC_COLOR,
        GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA, GL_DST_ALPHA, GL_ONE_MINUS_DST_ALPHA,
        GL_DST_COLOR, GL_ONE_MINUS_DST_COLOR, GL_SRC_ALPHA_SATURATE};
    CHECK(!s->extra && !s->transform && !s->fog && !s->clip && !s->specular);
    CHECK(!s->key && s->color_op == 4 && s->alpha_op == 4 && s->color1 == 2 && s->alpha1 == 2 &&
          s->color2 == 1 && s->alpha2 == 1 && s->mip <= 1);
    CHECK((s->addr_u == 1 || s->addr_u == 3) && (s->addr_v == 1 || s->addr_v == 3));
    CHECK(s->mag >= 1 && s->mag <= 2 && s->minify >= 1 && s->minify <= 2);
    glTexParameteri(GL_TEXTURE_2D_ARRAY, GL_TEXTURE_MAG_FILTER, s->mag == 2 ? GL_LINEAR : GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D_ARRAY, GL_TEXTURE_MIN_FILTER, s->minify == 2 ? GL_LINEAR : GL_NEAREST);
    if (s->blend) {
        CHECK(s->op == 1 && s->src && s->src <= 11 && s->dst && s->dst <= 10);
        glEnable(GL_BLEND);
        glBlendFunc(blend[s->src], dual_source ? GL_ONE_MINUS_SRC1_ALPHA_EXT : blend[s->dst]);
    } else glDisable(GL_BLEND);
    if (s->depth) {
        CHECK(s->depth == 1 && s->zfunc >= 1 && s->zfunc <= 8);
        glEnable(GL_DEPTH_TEST);
        glDepthFunc(GL_NEVER + s->zfunc - 1);
        glDepthMask(!!s->write_z);
    } else glDisable(GL_DEPTH_TEST);
    CHECK(s->cull == 1);
    CHECK(!s->alpha_test || s->alpha_func == 5);
    glUniform1f(alpha_test, s->alpha_test ? s->alpha_ref/255.f : -1.f);
}

static void draw(int variant)
{
#ifdef PVZ_SCENE
    if (dual_source) variant = DUAL_SOURCE;
#endif
#if !defined(TL_HOST) && !defined(TL_EMBEDDED)
    if (variant == BRIDGE) receive_packet();
    assemble(variant == BRIDGE ? &received : &frame, &batch, variant);
#else
    assemble(&frame, &batch, variant);
#endif
#if defined(PVZ_SCENE)
    /* Wine already issued draw zero. Keep the destination, including partial
     * updates and alpha. A batched first run can contain later commands. */
    const struct tl_draw *first = frame.draws;
    unsigned skip = first->primitive == 4 ? first->count : 3 * (first->count - 2);
    CHECK(batch.draws && skip <= batch.runs[0].count);
    batch.runs[0].start += skip;
    batch.runs[0].count -= skip;
#elif defined(TL_EMBEDDED)
    glClear(GL_COLOR_BUFFER_BIT);
#else
    glDepthMask(GL_TRUE);
    glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT);
#endif
    glBufferData(GL_ARRAY_BUFFER, batch.count*sizeof(struct gpu_vertex), batch.vertices, GL_STREAM_DRAW);
#ifdef PVZ_SCENE
    CHECK(glGetError() == GL_NO_ERROR);
    CHECK(scene_commit());
#endif
    unsigned state = UINT32_MAX;
    for (unsigned i = 0; i < batch.draws; ++i) {
        const struct run *r = &batch.runs[i];
        if (!r->count) continue;
        if (r->state != state) {
#ifdef PVZ_SCENE
            /* All other blend, depth and alpha-test settings are constant
             * after return_state(). Do not rebind them for every effect. */
            if (state != UINT32_MAX) {
                const struct tl_state *a = &frame.states[state], *b = &frame.states[r->state];
                if (a->mag != b->mag)
                    glTexParameteri(GL_TEXTURE_2D_ARRAY, GL_TEXTURE_MAG_FILTER, b->mag == 2 ? GL_LINEAR : GL_NEAREST);
                if (a->minify != b->minify)
                    glTexParameteri(GL_TEXTURE_2D_ARRAY, GL_TEXTURE_MIN_FILTER, b->minify == 2 ? GL_LINEAR : GL_NEAREST);
                if (!dual_source && a->dst != b->dst)
                    glBlendFunc(GL_SRC_ALPHA, b->dst == 2 ? GL_ONE : GL_ONE_MINUS_SRC_ALPHA);
                if (a->addr_u == 1 && b->addr_u != 1) glUniform4f(repeat_tile, 0, 0, 0, 0);
            } else
#endif
            {
                apply(&frame.states[r->state]);
                glUniform4f(repeat_tile, 0, 0, 0, 0);
            }
            state = r->state;
        }
        const struct tile *t = &frame.tiles[r->texture];
        if (t->u == 1)
            glUniform4f(repeat_tile, (float)t->x/SIDE, (float)t->y/SIDE, (float)t->width/SIDE, (float)t->height/SIDE);
        glDrawArrays(GL_TRIANGLES, r->start, r->count);
    }
#ifndef TL_EMBEDDED
    glFinish();
#endif
}
