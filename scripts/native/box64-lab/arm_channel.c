#define _GNU_SOURCE
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <dlfcn.h>
#include <string.h>
#include <errno.h>
#include <fcntl.h>
#include <sys/socket.h>
#include <sys/un.h>
#define EXPORT static
#define LAB_NAME(f) lab_##f
#define bind(...) ((__typeof__(&bind))dlsym(RTLD_NEXT, "bind"))(__VA_ARGS__)
#define accept(...) ((__typeof__(&accept))dlsym(RTLD_NEXT, "accept"))(__VA_ARGS__)
#define listen(...) ((__typeof__(&listen))dlsym(RTLD_NEXT, "listen"))(__VA_ARGS__)
#include "lab_channel.inc"
#undef bind
#undef accept
#undef listen
int bind(int fd, const struct sockaddr *a, socklen_t len) {
    return lab_bind(fd, (struct sockaddr_un *)a, len);
}
int accept(int fd, struct sockaddr *a, socklen_t *len) { return lab_accept(fd, a, len); }
int listen(int fd, int n) { return lab_listen(fd, n); }
int asprintf(char **out, const char *fmt, ...) {
    va_list v;
    va_start(v, fmt);
    int rc = vasprintf(out, fmt, v);
    va_end(v);
    const char *tmp = getenv("LAB_WINE_TEMP");
    if (tmp && rc > 0 &&
        (!strcmp(fmt, "/tmp/.wine-%u") || !strcmp(fmt, "/tmp/.wine-%u/server-%llx-%llx"))) {
        char *prev = *out;
        rc = asprintf(out, "%s%s", tmp, prev + 4);
        free(prev);
    }
    return rc;
}
#include <sys/mman.h>
#include <sys/syscall.h>
/* Wine handles PE files using pread when file backed private writable
   section mappings are unavailable. Only opt our own PE probes into that path. */
void *mmap(void *p, size_t n, int prot, int flags, int fd, off_t off) {
    if (fd >= 0 && prot == (PROT_READ | PROT_WRITE) &&
        (flags & (MAP_PRIVATE | MAP_FIXED)) == (MAP_PRIVATE | MAP_FIXED)) {
        unsigned char hdr[2];
        if (pread(fd, hdr, 2, 0) == 2 && hdr[0] == 'M' && hdr[1] == 'Z') {
            errno = ENODEV;
            return MAP_FAILED;
        }
    }
    return (void *)syscall(SYS_mmap, p, n, prot, flags, fd, off);
}
