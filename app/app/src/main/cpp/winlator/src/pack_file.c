#include <errno.h>
#include <fcntl.h>
#include <jni.h>
#include <unistd.h>
#include <sys/syscall.h>

JNIEXPORT jint JNICALL
Java_com_pvzhe_hybrid_PackagedPayload_renameNoReplace(JNIEnv* env, jclass cls,
                                                      jbyteArray from, jbyteArray to) {
    (void)cls;
    jbyte* source = (*env)->GetByteArrayElements(env, from, NULL);
    if (!source) return ENOMEM;
    jbyte* target = (*env)->GetByteArrayElements(env, to, NULL);
    int error = ENOMEM;
    if (target) {
        // RENAME_NOREPLACE: publish a complete file without replacing another writer's file.
        error = syscall(__NR_renameat2, AT_FDCWD, source, AT_FDCWD, target, 1u) == 0 ? 0 : errno;
        (*env)->ReleaseByteArrayElements(env, to, target, JNI_ABORT);
    }
    (*env)->ReleaseByteArrayElements(env, from, source, JNI_ABORT);
    return error;
}
