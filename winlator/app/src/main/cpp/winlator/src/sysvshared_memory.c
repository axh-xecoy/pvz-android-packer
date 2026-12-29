#include <stdio.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>
#include <string.h>
#include <fcntl.h>
#include <stdbool.h>
#include <pthread.h>
#include <sys/ipc.h>
#include <sys/syscall.h>
#include <jni.h>
#include <linux/futex.h>
#include <linux/dma-buf.h>
#include <poll.h>
#include <errno.h>
#include <sys/ioctl.h>
#include <limits.h>
#include <android/log.h>
#include <android/sharedmem.h>

#define __u32 uint32_t
#include <linux/ashmem.h>

int ashmemCreateRegion(const char* name, int64_t size) {
#if __ANDROID_API__ >= 26
    int fd = ASharedMemory_create(name, size);
    if (fd < 0) return -1;
    return fd;
#else
    int fd = open("/dev/ashmem", O_RDWR);
    if (fd < 0) return -1;

    char nameBuffer[ASHMEM_NAME_LEN] = {0};
    strncpy(nameBuffer, name, sizeof(nameBuffer));
    nameBuffer[sizeof(nameBuffer) - 1] = 0;

    int ret = ioctl(fd, ASHMEM_SET_NAME, nameBuffer);
    if (ret < 0) goto error;

    ret = ioctl(fd, ASHMEM_SET_SIZE, size);
    if (ret < 0) goto error;

    return fd;
error:
    close(fd);
    return -1;
#endif
}

static int memfd_create(const char *name, unsigned int flags) {
#ifdef __NR_memfd_create
    return syscall(__NR_memfd_create, name, flags);
#else
    return -1;
#endif
}

int createMemoryFd(const char* name, int64_t size) {
    int fd = memfd_create(name, MFD_ALLOW_SEALING);
    if (fd < 0) return -1;

    int res = ftruncate(fd, size);
    if (res < 0) {
        close(fd);
        return -1;
    }

    return fd;
}

JNIEXPORT jint JNICALL
Java_com_winlator_sysvshm_SysVSharedMemory_ashmemCreateRegion(JNIEnv *env, jobject obj, jint index,
                                                              jlong size) {
    char name[32];
    sprintf(name, "sysvshm-%d", index);
    return ashmemCreateRegion(name, size);
}

JNIEXPORT jobject JNICALL
Java_com_winlator_sysvshm_SysVSharedMemory_mapSHMSegment(JNIEnv *env, jobject obj, jint fd, jlong size, jint offset, jboolean readonly) {
    char *data = mmap(NULL, size, readonly ? PROT_READ : PROT_WRITE | PROT_READ, MAP_SHARED, fd, offset);
    if (data == MAP_FAILED) return NULL;
    return (*env)->NewDirectByteBuffer(env, data, size);
}

JNIEXPORT void JNICALL
Java_com_winlator_sysvshm_SysVSharedMemory_unmapSHMSegment(JNIEnv *env, jobject obj, jobject data,
                                                           jlong size) {
    char *dataAddr = (*env)->GetDirectBufferAddress(env, data);
    munmap(dataAddr, size);
}

JNIEXPORT jint JNICALL
Java_com_winlator_sysvshm_SysVSharedMemory_createMemoryFd(JNIEnv *env, jclass obj, jstring name,
                                                          jint size) {
    const char *namePtr = (*env)->GetStringUTFChars(env, name, 0);

    int fd = createMemoryFd(namePtr, size);
    (*env)->ReleaseStringUTFChars(env, name, namePtr);
    if (fd < 0) return -1;

    return fd;
}

// libxshmfence's shared futex protocol: -1 waiting, 0 idle, 1 triggered.
JNIEXPORT void JNICALL Java_com_winlator_xserver_extensions_SyncExtension_signalShared(JNIEnv *env, jclass cls, jobject memory) {
    int *word = (*env)->GetDirectBufferAddress(env, memory);
    if (!word || (*env)->GetDirectBufferCapacity(env, memory) < 4) return;
    int prev = __atomic_exchange_n(word, 1, __ATOMIC_ACQ_REL);
    if (prev == -1) syscall(SYS_futex, word, FUTEX_WAKE, INT_MAX, NULL, NULL, 0);
}

// poll waits for the writer. DMA_BUF_IOCTL_SYNC handles CPU cache coherency separately.
JNIEXPORT jint JNICALL Java_com_winlator_xserver_extensions_PanVkBuffer_syncRead(
        JNIEnv *env, jclass cls, jint fd, jboolean start) {
    if (start) {
        struct pollfd watch = {.fd = fd, .events = POLLIN};
        // Bound latency if the GPU stalls. Never sample an unfinished buffer.
        int result = poll(&watch, 1, 32);
        if (result < 0) return errno;
        if (!result) return ETIMEDOUT;
        if (!(watch.revents & POLLIN) || (watch.revents & (POLLERR | POLLNVAL))) return EIO;
    }
    struct dma_buf_sync access = {
        .flags = DMA_BUF_SYNC_READ | (start ? DMA_BUF_SYNC_START : DMA_BUF_SYNC_END)
    };
    for (int attempt = 0; attempt < 4; ++attempt) {
        if (ioctl(fd, DMA_BUF_IOCTL_SYNC, &access) == 0) return 0;
        if (errno != EINTR && errno != EAGAIN) break;
    }
    return errno;
}
