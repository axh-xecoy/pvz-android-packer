/* Offscreen Android GLES 3 probe. No game assets, activity, or screen surface.
 * Build with NDK aarch64-linux-android26-clang -O2 gles-batch.c -lEGL -lGLESv3.
 * Measures synthetic submission cost, not the frame rate of Wine or a game. */
#include <EGL/egl.h>
#include <GLES3/gl3.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

enum { W = 1080, H = 600, QUADS = 1850, RUN = 50, TEX = 64 };
static const struct Variant {
    const char *name;
    int batch;
    int readback;
} variants[] = {{"single",1,0}, {"pair",2,0}, {"ten",10,0}, {"fifty",50,0}, {"single_read",1,1}};
enum { N = sizeof(variants)/sizeof(*variants) };
static GLuint textures[2];
static unsigned char reference[H][W][4], pixels[H][W][4];

#define CHECK(ok) do { if (!(ok)) { fprintf(stderr, "failed line %d: %s\n", __LINE__, #ok); exit(1); } } while (0)

static double ms(clockid_t clock) {
    struct timespec t;
    CHECK(!clock_gettime(clock, &t));
    return t.tv_sec * 1000.0 + t.tv_nsec * 1e-6;
}

static GLuint shader(GLenum type, const char *src) {
    GLuint s = glCreateShader(type);
    glShaderSource(s, 1, &src, NULL);
    glCompileShader(s);
    GLint ok;
    glGetShaderiv(s, GL_COMPILE_STATUS, &ok);
    CHECK(ok);
    return s;
}

static void prepare(void) {
    GLuint vs = shader(GL_VERTEX_SHADER,
        "#version 300 es\nlayout(location=0) in vec4 xyuv; layout(location=1) in vec4 color;"
        "out vec2 uv; out vec4 tint; void main() {gl_Position=vec4(xyuv.xy,0.,1.);"
        "uv=xyuv.zw; tint=color;}");
    GLuint fs = shader(GL_FRAGMENT_SHADER,
        "#version 300 es\nprecision highp float; in vec2 uv; in vec4 tint; uniform sampler2D tex;"
        "out vec4 c; void main() {c=texture(tex,uv)*tint;}");
    GLuint program = glCreateProgram();
    glAttachShader(program, vs);
    glAttachShader(program, fs);
    glLinkProgram(program);
    GLint ok;
    glGetProgramiv(program, GL_LINK_STATUS, &ok);
    CHECK(ok);
    glUseProgram(program);
    glUniform1i(glGetUniformLocation(program,"tex"),0);
    glGenTextures(2, textures);
    for (int k = 0; k < 2; ++k) {
        unsigned char tex[TEX][TEX][4];
        for (int y=0; y<TEX; ++y) for (int x=0; x<TEX; ++x) {
            tex[y][x][0] = 8 + x*2;
            tex[y][x][1] = 25 + k*40;
            tex[y][x][2] = 130 - y;
            tex[y][x][3] = 20 + ((x ^ y)*2);
        }
        glBindTexture(GL_TEXTURE_2D,textures[k]);
        glTexImage2D(GL_TEXTURE_2D,0,GL_RGBA8,TEX,TEX,0,GL_RGBA,GL_UNSIGNED_BYTE,tex);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    }
    static float vertex[QUADS][6][8];
    static const int corner[] = {0,1,2,2,1,3};
    for (int q=0; q<QUADS; ++q) for (int i=0; i<6; ++i) {
        float *v = vertex[q][i];
        int u = corner[i]&1, t = corner[i]>>1;
        v[0] = 2.f * ((q*97)%(W-52) + u*52)/W - 1.f;
        v[1] = 2.f * ((q*73)%(H-56) + t*56)/H - 1.f;
        v[2] = u; v[3] = t;
        v[4] = (q%8+1)/8.f; v[5] = .8f; v[6] = .6f; v[7] = .9f;
    }
    GLuint buffer;
    glGenBuffers(1,&buffer);
    glBindBuffer(GL_ARRAY_BUFFER,buffer);
    glBufferData(GL_ARRAY_BUFFER,sizeof(vertex),vertex,GL_STATIC_DRAW);
    for (int a=0;a<2;++a) {
        glVertexAttribPointer(a,4,GL_FLOAT,GL_FALSE,32,(const void *)(uintptr_t)(a*16));
        glEnableVertexAttribArray(a);
    }
    glViewport(0,0,W,H);
    glEnable(GL_BLEND);
    glEnable(GL_DEPTH_TEST);
    glDepthFunc(GL_LEQUAL);
    glClearColor(.04f,.06f,.09f,1.f);
    CHECK(glGetError()==GL_NO_ERROR);
}

static void frame(struct Variant v) {
    glClear(GL_COLOR_BUFFER_BIT|GL_DEPTH_BUFFER_BIT);
    for (int q=0; q<QUADS; q+=RUN) {
        glBindTexture(GL_TEXTURE_2D,textures[(q/RUN)&1]);
        glBlendFunc(GL_SRC_ALPHA, (q/RUN)%5==0 ? GL_ONE : GL_ONE_MINUS_SRC_ALPHA);
        for (int i=q; i<q+RUN; i+=v.batch)
            glDrawArrays(GL_TRIANGLES,6*i,6*v.batch);
    }
    if (v.readback) glReadPixels(0,0,W,H,GL_RGBA,GL_UNSIGNED_BYTE,pixels);
    glFinish();
}

static int compare(const void *a,const void *b) {
    double x=*(const double *)a,y=*(const double *)b;
    return (x>y)-(x<y);
}

int main(void) {
    EGLDisplay d=eglGetDisplay(EGL_DEFAULT_DISPLAY);
    CHECK(eglInitialize(d,NULL,NULL));
    EGLint attrs[]={EGL_SURFACE_TYPE,EGL_PBUFFER_BIT,EGL_RENDERABLE_TYPE,EGL_OPENGL_ES3_BIT,
        EGL_RED_SIZE,8,EGL_GREEN_SIZE,8,EGL_BLUE_SIZE,8,EGL_ALPHA_SIZE,8,EGL_DEPTH_SIZE,24,
        EGL_SAMPLE_BUFFERS,0,EGL_NONE};
    EGLConfig cfg;
    EGLint count;
    CHECK(eglChooseConfig(d,attrs,&cfg,1,&count) && count==1);
    EGLint dim[]={EGL_WIDTH,W,EGL_HEIGHT,H,EGL_NONE};
    EGLSurface s=eglCreatePbufferSurface(d,cfg,dim);
    EGLint ver[]={EGL_CONTEXT_CLIENT_VERSION,3,EGL_NONE};
    EGLContext ctx=eglCreateContext(d,cfg,EGL_NO_CONTEXT,ver);
    CHECK(s!=EGL_NO_SURFACE && ctx!=EGL_NO_CONTEXT && eglMakeCurrent(d,s,s,ctx));
    printf("GPU %s | %s | %s\n",glGetString(GL_VENDOR),glGetString(GL_RENDERER),glGetString(GL_VERSION));
    prepare();
    frame(variants[0]);
    glReadPixels(0,0,W,H,GL_RGBA,GL_UNSIGNED_BYTE,reference);
    CHECK(glGetError()==GL_NO_ERROR);
    size_t different=0;
    for (int y=0;y<H;++y) for(int x=0;x<W;++x)
        different+=memcmp(reference[y][x],reference[0][0],4)!=0;
    CHECK(different>W*H/2);
    printf("%dx%d non-background=%zu\n",W,H,different);
    puts("round,case,draws,frames,wall_p50_ms,wall_p95_ms,thread_cpu_mean_ms,pixels");
    double start=ms(CLOCK_MONOTONIC);
    for (int r=0;r<N;++r) for (int k=0;k<N;++k) {
        struct Variant v=variants[(k+2*r)%N];
        CHECK(RUN%v.batch==0 && QUADS%RUN==0);
        for (int w=0;w<4;++w) frame(v);
        int n=0;
        double samples[2048], begin=ms(CLOCK_MONOTONIC), prev=begin, cpu=ms(CLOCK_THREAD_CPUTIME_ID);
        do {
            frame(v);
            double now=ms(CLOCK_MONOTONIC);
            samples[n++]=now-prev;
            prev=now;
        } while (n<2048 && prev-begin<460.0);
        cpu=ms(CLOCK_THREAD_CPUTIME_ID)-cpu;
        if (!v.readback) glReadPixels(0,0,W,H,GL_RGBA,GL_UNSIGNED_BYTE,pixels);
        CHECK(glGetError()==GL_NO_ERROR);
        CHECK(!memcmp(reference,pixels,sizeof(pixels)));
        qsort(samples,n,sizeof(samples[0]),compare);
        printf("%d,%s,%d,%d,%.4f,%.4f,%.4f,equal\n",r,v.name,QUADS/v.batch,n,
               samples[(n-1)/2],samples[(95*n-1)/100],cpu/n);
        fflush(stdout);
        CHECK(ms(CLOCK_MONOTONIC)-start<19000);
    }
    eglMakeCurrent(d,EGL_NO_SURFACE,EGL_NO_SURFACE,EGL_NO_CONTEXT);
    eglDestroyContext(d,ctx);
    eglDestroySurface(d,s);
    eglTerminate(d);
    return 0;
}
