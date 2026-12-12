"""Exercise the actual guest-client connect functions with mock Linux socket calls.

Run: python scripts/native/test-guest-socket-paths.py [--cc gcc]
No guest device, WSL, graphics SDK, or real socket is required.
"""

import argparse
from pathlib import Path
import re
import subprocess
import tempfile


PRELUDE = r"""
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define AF_UNIX 1
#define AF_LOCAL AF_UNIX
#define SOCK_STREAM 1
struct sockaddr { unsigned short family; };
struct sockaddr_un { unsigned short sun_family; char sun_path[108]; };

static const char *env_name, *env_value, *expected;
static int socket_calls, connect_calls, close_calls, connect_error, socket_error;

static const char *mock_getenv(const char *name) {
    assert(strcmp(env_name, name) == 0);
    return env_value;
}

static int mock_socket(int domain, int type, int protocol) {
    assert(domain == AF_UNIX && type == SOCK_STREAM && protocol == 0);
    socket_calls++;
    if (!socket_error) return 17;
    errno = socket_error;
    return -1;
}

static int mock_connect(int fd, struct sockaddr *address, size_t size) {
    const struct sockaddr_un *addr = (const struct sockaddr_un *)address;
    assert(fd == 17 && size == sizeof(*addr) && addr->sun_family == AF_LOCAL);
    assert(expected && strlen(expected) < sizeof(addr->sun_path));
    assert(memcmp(addr->sun_path, expected, strlen(expected)) == 0);
    for (size_t i = strlen(expected); i < sizeof(addr->sun_path); i++)
        assert(addr->sun_path[i] == '\0');
    if (connect_calls++ == 0) {
        errno = EINTR;
        return -1;
    }
    if (!connect_error) return 0;
    errno = connect_error;
    return -1;
}

static int mock_close(int fd) {
    assert(fd == 17);
    close_calls++;
    return 0;
}

#define getenv mock_getenv
#define socket mock_socket
#define connect mock_connect
#define close mock_close
"""

TESTS = r"""
static void check(int (*open_socket)(void), const char *value, const char *path,
                  int sockets, int connects, int closes, int error) {
    env_value = value;
    expected = path;
    socket_calls = connect_calls = close_calls = 0;
    errno = 0;
    assert(open_socket() == (error ? -1 : 17));
    if (error) assert(errno == error);
    assert(socket_calls == sockets && connect_calls == connects && close_calls == closes);
}

static void check_driver(const char *name, int (*open_socket)(void), const char *fallback) {
    env_name = name;
    const char *custom = "/data/user/0/example.app/files/a b/socket";
    const size_t limit = sizeof(((struct sockaddr_un *)0)->sun_path);
    char long_path[sizeof(((struct sockaddr_un *)0)->sun_path) + 1];
    memset(long_path, 'x', sizeof(long_path));
    long_path[0] = '/';
    long_path[limit] = '\0';

    check(open_socket, NULL, fallback, 1, 2, 0, 0);
    check(open_socket, custom, custom, 1, 2, 0, 0);
    check(open_socket, "", NULL, 0, 0, 0, EINVAL);
    check(open_socket, "relative/socket", NULL, 0, 0, 0, EINVAL);
    check(open_socket, long_path, NULL, 0, 0, 0, ENAMETOOLONG);
    long_path[limit - 1] = '\0';
    check(open_socket, long_path, long_path, 1, 2, 0, 0);
    connect_error = ECONNREFUSED;
    check(open_socket, custom, custom, 1, 2, 1, ECONNREFUSED);
    connect_error = 0;
    socket_error = EMFILE;
    check(open_socket, custom, custom, 1, 0, 0, EMFILE);
    socket_error = 0;
    printf("%s passed\n", name);
}

int main(void) {
    check_driver("WINLATOR_X11_SOCKET", gladioServerConnect, X11_SERVER_PATH);
    check_driver("WINLATOR_VORTEK_SOCKET", vortekServerConnect, VORTEK_SERVER_PATH);
    return 0;
}
"""


def extract(file, pattern):
    match = re.search(pattern, file.read_text(encoding="utf-8"), re.M | re.S)
    if not match:
        raise RuntimeError(f"Could not find {pattern!r} in {file}")
    return match.group(0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cc", default="gcc")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    code = [PRELUDE]
    for driver, macro in [("gladio", "X11_SERVER_PATH"), ("vortek", "VORTEK_SERVER_PATH")]:
        code.append(extract(root / driver / "include" / f"{driver}.h", rf"^#define {macro} [^\n]+$"))
        code.append(extract(root / driver / "src" / "main.c", rf"^static int {driver}ServerConnect\([^)]*\) \{{.*?^\}}"))
    code.append(TESTS)
    with tempfile.TemporaryDirectory(prefix="guest-socket-test-") as tmp:
        source = Path(tmp) / "test.c"
        executable = Path(tmp) / "test.exe"
        source.write_text("\n".join(code), encoding="utf-8")
        subprocess.run([args.cc, "-std=c11", "-Wall", "-Wextra", "-Werror", str(source), "-o", str(executable)], check=True)
        subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    main()
