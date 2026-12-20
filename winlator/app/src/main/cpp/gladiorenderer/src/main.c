#include "gl_context.h"

JNIEXPORT jlong JNICALL
Java_com_winlator_xserver_extensions_GLXExtension_createGLContext(JNIEnv *env, jobject obj,
                                                                  jint clientFd, jstring packFlag, jboolean stream) {
    GLContext* context = createGLContext(env, obj, clientFd, packFlag, stream == JNI_TRUE);
    return (jlong)context;
}

JNIEXPORT void JNICALL
Java_com_winlator_xserver_extensions_GLXExtension_destroyGLContext(JNIEnv *env, jobject obj,
                                                                   jlong contextPtr) {
    destroyGLContext(env, (GLContext*)contextPtr);
}

JNIEXPORT jlong JNICALL
Java_com_winlator_xserver_extensions_GLXExtension_createGLXContext(JNIEnv *env, jobject obj,
                                                                   jint contextId, jlong sharedContextPtr,
                                                                   jstring hostCachePath) {
    GLXContext* context = createGLXContext(env, contextId, (GLXContext*)sharedContextPtr, hostCachePath);
    return (jlong)context;
}

JNIEXPORT void JNICALL
Java_com_winlator_xserver_extensions_GLXExtension_destroyGLXContext(JNIEnv *env, jobject obj,
                                                                    jlong contextPtr) {
    destroyGLXContext((GLXContext*)contextPtr);
}