#include <EGL/egl.h>
#include <GLES3/gl3.h>
#include <stdlib.h>
#include <assert.h>

#include "scene.h"
#define PVZ_SCENE
#include "replay.h"
static struct tl_frame frame;
static struct live_slot slot;

#define CHECK(x) do { if(!(x)){printf("failure line %d error %x\n",__LINE__,glGetError());exit(1);} }while(0)
#include "upload.inc"
static void add(unsigned id,unsigned w,unsigned h,unsigned stamp,int update)
{
    frame.tiles[id]=(struct tile){0,0,w,h,0,3,3};
    frame.h.textures=id;
    slot.entries[id].stamp=stamp;
    if (!update) return;
    unsigned n=(w+2)*(h+2)*4;
    for(unsigned i=0;i<n;i++)slot.updates[slot.used+i]=(i*13+stamp*7+i/31)%256;
    slot.entries[id].bytes=n;slot.used+=n;
}
int main(void){
    EGLDisplay d=eglGetDisplay(EGL_DEFAULT_DISPLAY);
    CHECK(eglInitialize(d,0,0));
    EGLConfig cfg; EGLint n;
    EGLint at[]={EGL_RENDERABLE_TYPE,EGL_OPENGL_ES3_BIT,EGL_SURFACE_TYPE,EGL_PBUFFER_BIT,EGL_NONE};
    CHECK(eglChooseConfig(d,at,&cfg,1,&n)&&n);
    EGLint ca[]={EGL_CONTEXT_CLIENT_VERSION,3,EGL_NONE};
    EGLContext c=eglCreateContext(d,cfg,EGL_NO_CONTEXT,ca);
    EGLint pa[]={EGL_WIDTH,1,EGL_HEIGHT,1,EGL_NONE};
    EGLSurface s=eglCreatePbufferSurface(d,cfg,pa);
    CHECK(eglMakeCurrent(d,s,s,c));
    printf("%s\n",glGetString(GL_RENDERER));
    slot.reset=1;
    for(unsigned i=1;i<=12;i++)add(i,32*i+7,37*i+1,i,1);
    CHECK(place_tiles(&frame)&&can_update(&cache,&frame,&slot));
    CHECK(upload_live(&slot)==12);
    slot.reset=0;slot.used=0;memset(slot.entries,0,sizeof(slot.entries));
    add(1,2046,2046,13,1);
    for(unsigned i=1;i<=12;i++)add(i+1,32*i+7,37*i+1,i,0);
    CHECK(keep_layout(&cache,&frame,&slot)&&frame.repack&&can_update(&cache,&frame,&slot));
    CHECK(upload_live(&slot)==1);
    GLuint fbo;
    glGenFramebuffers(1,&fbo);
    glBindFramebuffer(GL_READ_FRAMEBUFFER,fbo);
    unsigned total=0;
    for(unsigned i=1;i<=13;i++){
        struct tile t=frame.tiles[i];
        glFramebufferTextureLayer(GL_READ_FRAMEBUFFER,GL_COLOR_ATTACHMENT0,array_tex,0,t.layer);
        CHECK(glCheckFramebufferStatus(GL_READ_FRAMEBUFFER)==GL_FRAMEBUFFER_COMPLETE);
        glReadPixels(t.x-1,t.y-1,t.width+2,t.height+2,GL_RGBA,GL_UNSIGNED_BYTE,slot.updates);
        CHECK(glGetError()==GL_NO_ERROR);
        unsigned n=(t.width+2)*(t.height+2);
        for(unsigned j=0;j<4*n;j++)
            CHECK(slot.updates[j]==(j*13+slot.entries[i].stamp*7+j/31)%256);
        total+=n;
    }
    printf("verified %u pixels including borders\n",total);
    glDeleteFramebuffers(1,&fbo);
    glDeleteTextures(1,&array_tex);
    eglMakeCurrent(d,EGL_NO_SURFACE,EGL_NO_SURFACE,EGL_NO_CONTEXT);
    eglDestroyContext(d,c);
    eglDestroySurface(d,s);
    eglTerminate(d);
}
