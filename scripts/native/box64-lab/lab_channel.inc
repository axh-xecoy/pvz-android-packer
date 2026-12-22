/* Included once per guest ABI. Supply one inherited socket to Wine's poll loop.
 * No listener is created. This only supports the headless one-client probe. */
#include <sys/socket.h>
#include <sys/un.h>

static int lab_master = -1, lab_pending = -1, lab_pipe = -1;

EXPORT int LAB_NAME(bind)(int fd, struct sockaddr_un *addr, unsigned len)
{
    const char *in = getenv("LAB_SINGLE_CLIENT");
    if (!in || !addr || len != 9 || addr->sun_family != AF_UNIX ||
        memcmp(addr->sun_path, "socket", 7))
        return bind(fd, (struct sockaddr *)addr, len);
    int p[2];
    if (pipe2(p, O_CLOEXEC)) return -1;
    if (dup2(p[0], fd) < 0) {
        int err = errno;
        close(p[0]);
        close(p[1]);
        errno = err;
        return -1;
    }
    close(p[0]);
    lab_master = fd;
    lab_pipe = p[1];
    lab_pending = atoi(in);
    unsetenv("LAB_SINGLE_CLIENT");
    return 0;
}

EXPORT int LAB_NAME(listen)(int fd, int count)
{
    if (fd < 0 || fd != lab_master) return listen(fd, count);
    return write(lab_pipe, "x", 1) == 1 ? 0 : -1;
}

EXPORT int LAB_NAME(accept)(int fd, struct sockaddr *addr, socklen_t *len)
{
    if (fd < 0 || fd != lab_master) return accept(fd, addr, len);
    int client = lab_pending;
    char c;
    if (client < 0 || read(fd, &c, 1) != 1) { errno = EAGAIN; return -1; }
    lab_pending = -1;
    if (addr && len) getpeername(client, addr, len);
    fprintf(stderr, "private channel accepted\n");
    return client;
}
