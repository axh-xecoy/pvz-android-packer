#include <errno.h>
#include <fcntl.h>
#include <jni.h>
#include <unistd.h>
#include <sys/syscall.h>

JNIEXPORT jint JNICALL
Java_com_pvzhe_hybrid_PackagedPayload_renameAtomic(JNIEnv* env, jclass cls,
                                                   jbyteArray from, jbyteArray to, jboolean exchange) {
    (void)cls;
    jbyte* source = (*env)->GetByteArrayElements(env, from, NULL);
    if (!source) return ENOMEM;
    jbyte* target = (*env)->GetByteArrayElements(env, to, NULL);
    int error = ENOMEM;
    if (target) {
        // RENAME_EXCHANGE swaps complete trees. RENAME_NOREPLACE publishes a new path.
        unsigned flags = exchange ? 2u : 1u;
        error = syscall(__NR_renameat2, AT_FDCWD, source, AT_FDCWD, target, flags) == 0 ? 0 : errno;
        (*env)->ReleaseByteArrayElements(env, to, target, JNI_ABORT);
    }
    (*env)->ReleaseByteArrayElements(env, from, source, JNI_ABORT);
    return error;
}
