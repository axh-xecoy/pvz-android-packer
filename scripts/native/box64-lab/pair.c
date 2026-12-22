/* One isolated Wine server and one PE32 client. No desktop or APK required. */
#define _GNU_SOURCE
#include <sys/socket.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <signal.h>
#include <sys/wait.h>
#include <sys/prctl.h>
#include <errno.h>

static void child(pid_t parent, int fd, const char *key, const char *exe, const char *arg) {
    char val[32];
    if (prctl(PR_SET_PDEATHSIG, SIGKILL) || getppid() != parent) _exit(77);
    snprintf(val, sizeof val, "%d", fd);
    if (setenv(key, val, 1)) _exit(78);
#ifdef NATIVE_WINE
    execl(exe, exe, arg, (char *)NULL);
#else
    execl("./box64", "./box64", exe, arg, (char *)NULL);
#endif
    _exit(73);
}

int main(void) {
    int p[2], yes = 1;
    if (socketpair(AF_UNIX, SOCK_STREAM, 0, p) ||
        setsockopt(p[0], SOL_SOCKET, SO_PASSCRED, &yes, sizeof yes)) return 71;
    pid_t parent = getpid(), server = fork();
    if (server < 0) return 72;
    if (!server) {
        close(p[0]);
        child(parent, p[1], "LAB_SINGLE_CLIENT", "./wine/bin/wineserver", "-f");
    }
    close(p[1]);
    pid_t client = fork();
    if (!client) child(parent, p[0], "WINESERVERSOCKET", "./wine/bin/wine", "C:\\wait32.exe");
    close(p[0]);
    int status = 0;
    if (client < 0) return 75;
    while (waitpid(client, &status, 0) < 0) if (errno != EINTR) return 75;
    kill(server, SIGTERM);
    while (waitpid(server, NULL, 0) < 0 && errno == EINTR) {}
    return WIFEXITED(status) ? WEXITSTATUS(status) : 76;
}
