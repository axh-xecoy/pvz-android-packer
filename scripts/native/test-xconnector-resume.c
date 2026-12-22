/* Standalone NDK test. Exercise the real X11 output stream with an interrupted
 * sendmsg, a short ancillary write and interrupted/partial data writes. */
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>

static int sends, writes, receives;

static ssize_t interrupted_sendmsg(int fd, const struct msghdr *msg, int flags) {
    if (++sends == 1) {
        errno = EINTR;
        return -1;
    }
    struct msghdr short_msg = *msg;
    struct iovec first = *msg->msg_iov;
    first.iov_len = 1;
    short_msg.msg_iov = &first;
    return sendmsg(fd, &short_msg, flags);
}

static ssize_t interrupted_write(int fd, const void *buf, size_t n) {
    if (++writes == 1) {
        errno = EINTR;
        return -1;
    }
    return write(fd, buf, n > 3 ? 3 : n);
}

static ssize_t interrupted_recvmsg(int fd, struct msghdr *msg, int flags) {
    if (++receives == 1) {
        errno = EINTR;
        return -1;
    }
    return recvmsg(fd, msg, flags);
}

#define sendmsg interrupted_sendmsg
#define write interrupted_write
#define recvmsg interrupted_recvmsg
#include "../../winlator/app/src/main/cpp/winlator/src/xoutput_stream.c"
#undef sendmsg
#undef write
#undef recvmsg

int main(void) {
    int sockets[2], pipefd[2];
    assert(socketpair(AF_UNIX, SOCK_STREAM, 0, sockets) == 0);
    assert(pipe(pipefd) == 0);
    const char message[] = "X11 resume";
    XOutputStream *out = XOutputStream_allocate(sockets[0], sizeof(message));
    memcpy(out->buffer.data, message, sizeof(message));
    out->buffer.position = sizeof(message);
    out->ancillaryFd = pipefd[1];
    assert(XOutputStream_send(out) == JNI_TRUE);
    assert(sends == 2 && writes > 2 && out->ancillaryFd == 0);
    close(pipefd[1]);
    close(sockets[0]);
    char buf[sizeof(message) + 1];
    int fds[MAX_FDS], received = -1, used = 0;
    for (;;) {
        int count;
        int n = recv_fds(sockets[1], fds, &count, buf + used, sizeof(buf) - used);
        assert(n >= 0 && used + n <= (int)sizeof(message));
        if (count) {
            assert(count == 1 && received == -1);
            received = fds[0];
        }
        if (!n) break;
        used += n;
    }
    assert(used == sizeof(message) && !memcmp(message, buf, sizeof(message)));
    assert(received >= 0 && write(received, "x", 1) == 1);
    assert(read(pipefd[0], buf, 1) == 1 && buf[0] == 'x');
    assert(sock_write(-1, buf, 1) == -1 && errno == EBADF);
    close(received);
    close(pipefd[0]);
    close(sockets[1]);
    XOutputStream_destroy(out);
    puts("PASS: EINTR, short writes, one working descriptor, EOF and EBADF");
    return 0;
}
