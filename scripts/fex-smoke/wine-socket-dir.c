/* Smoke-only compatibility adapter for unpatched Linux Wine on Android.
 * It affects only the private wineserver directory, not X11 or game paths.
 * Do not use this preload for a release or performance comparison. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>

static const char old_prefix[] = "/tmp/.wine-";
static const char lab_prefix[] = "/data/data/com.winlator/files/fex-smoke/fex-tmp/";

static const char *socket_path(const char *path, char out[PATH_MAX]) {
    if (!path || strncmp(path, old_prefix, sizeof(old_prefix) - 1)) return path;
    int n = snprintf(out, PATH_MAX, "%s%s", lab_prefix, path + 5);
    if (n >= 0 && n < PATH_MAX) return out;
    errno = ENAMETOOLONG;
    return NULL;
}

#define REDIRECT(name, decl, signature, args) \
    int name decl { \
        char redirected[PATH_MAX]; \
        const char *p = socket_path(path, redirected); \
        if (!p && path) return -1; \
        int (*real) signature = (int (*) signature)dlsym(RTLD_NEXT, #name); \
        if (!real) { errno = ENOSYS; return -1; } \
        return real args; \
    }

REDIRECT(mkdir, (const char *path, mode_t mode), (const char *, mode_t), (p, mode))
REDIRECT(chdir, (const char *path), (const char *), (p))
REDIRECT(lstat, (const char *path, struct stat *statbuf), (const char *, struct stat *), (p, statbuf))
REDIRECT(stat, (const char *path, struct stat *statbuf), (const char *, struct stat *), (p, statbuf))
REDIRECT(access, (const char *path, int mode), (const char *, int), (p, mode))

int mprotect(void *addr, size_t len, int prot) {
    int (*real)(void *, size_t, int) = (int (*)(void *, size_t, int))dlsym(RTLD_NEXT, "mprotect");
    if (!real) { errno = ENOSYS; return -1; }
    int result = real(addr, len, prot);
    int saved = errno;
    if (result != 0 && (prot & PROT_EXEC) && getenv("PVZ_FEX_TRACE_MPROTECT")) {
        dprintf(STDERR_FILENO, "PE smoke: mprotect exec len=%zu prot=%d errno=%d\n", len, prot, saved);
    }
    errno = saved;
    return result;
}
