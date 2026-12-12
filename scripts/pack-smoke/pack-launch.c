/* PE32 entry for packed games: all runtime paths are UTF-16, never shell text. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>

#define CAP 4096
static WCHAR config[CAP * 2];
static WCHAR command[CAP + 3];

static void fail(const WCHAR *message, DWORD error) {
    WCHAR text[256];
    unsigned i = 0, j = 0;
    WCHAR digits[12];
    while (*message && i < 220) text[i++] = *message++;
    text[i++] = L' ';
    do { digits[j++] = L'0' + error % 10; error /= 10; } while (error);
    while (j) text[i++] = digits[--j];
    text[i] = 0;
    MessageBoxW(0, text, L"Pack launcher", MB_ICONERROR);
    ExitProcess(1);
}

void WINAPI pack_entry(void) {
    HANDLE f = CreateFileW(L"C:\\windows\\pack-launch.dat", GENERIC_READ, FILE_SHARE_READ, 0, OPEN_EXISTING, 0, 0);
    if (f == INVALID_HANDLE_VALUE) fail(L"Cannot open pack launch data:", GetLastError());
    DWORD count = 0;
    if (!ReadFile(f, config, sizeof(config), &count, 0)) fail(L"Cannot read pack launch data:", GetLastError());
    CloseHandle(f);
    unsigned n = count / sizeof(WCHAR), end = 0;
    if (count % sizeof(WCHAR) || n < 8 || n >= CAP * 2 || config[n - 1]) fail(L"Invalid pack launch data:", 1);
    while (end < n && config[end]) ++end;
    if (end < 4 || end >= CAP || end + 4 >= n || n - end > CAP) fail(L"Invalid pack launch data:", 2);
    for (unsigned i = end + 1; i < n - 1; ++i) if (!config[i]) fail(L"Invalid pack launch data:", 3);
    command[0] = L'"';
    for (unsigned i = 0; i < end; ++i) command[i + 1] = config[i];
    command[end + 1] = L'"';
    STARTUPINFOW startup = {0};
    PROCESS_INFORMATION process;
    startup.cb = sizeof(startup);
    if (!CreateProcessW(config, command, 0, 0, FALSE, 0, 0, config + end + 1, &startup, &process))
        fail(L"CreateProcessW failed:", GetLastError());
    CloseHandle(process.hThread);
    WaitForSingleObject(process.hProcess, INFINITE);
    DWORD status = 1;
    GetExitCodeProcess(process.hProcess, &status);
    CloseHandle(process.hProcess);
    ExitProcess(status);
}
