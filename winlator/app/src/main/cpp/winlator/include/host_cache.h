#ifndef WINLATOR_HOST_CACHE_H
#define WINLATOR_HOST_CACHE_H

#include <jni.h>
#include <limits.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>

/* The caller owns the copy; never retain a JVM string on a render thread. */
static inline char* hostCacheCopyDirectory(JNIEnv* env, jstring path) {
    if (!path) return NULL;
    const char* chars = (*env)->GetStringUTFChars(env, path, NULL);
    if (!chars) return NULL;
    char* copy = NULL;
    if (chars[0] == '/' && chars[1] != '\0' && strlen(chars) < PATH_MAX) copy = strdup(chars);
    (*env)->ReleaseStringUTFChars(env, path, chars);
    return copy;
}

/* Do not use output after a missing directory or a truncated path. */
static inline bool hostCacheFormatPath(char* output, size_t capacity, const char* directory, const char* format, ...)
        __attribute__((format(printf, 4, 5)));

static inline bool hostCacheFormatPath(char* output, size_t capacity, const char* directory, const char* format, ...) {
    if (!directory || directory[0] != '/' || directory[1] == '\0') return false;
    int prefixLength = snprintf(output, capacity, "%s/", directory);
    if (prefixLength < 0 || (size_t)prefixLength >= capacity) return false;
    size_t remaining = capacity - (size_t)prefixLength;
    va_list args;
    va_start(args, format);
    int length = vsnprintf(output + prefixLength, remaining, format, args);
    va_end(args);
    return length > 0 && (size_t)length < remaining;
}

#endif
