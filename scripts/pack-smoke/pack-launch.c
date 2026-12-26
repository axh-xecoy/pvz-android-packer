/* PE32 entry for packed games. Only an explicitly supplied command uses cmd.exe. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <tlhelp32.h>

#define CAP 4096
#define CONFIG_UNITS (CAP * 3 + 256 * 4864)
static WCHAR config[CONFIG_UNITS + 1];
static WCHAR command[CAP + 64];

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

static WCHAR *field(unsigned *cursor, unsigned n, unsigned limit) {
    unsigned start = *cursor;
    while (*cursor < n && config[*cursor]) ++*cursor;
    if (*cursor >= n || *cursor - start > limit) fail(L"Invalid registry field:", start);
    ++*cursor;
    return config + start;
}

static int same(const WCHAR *a, const WCHAR *b) {
    while (*a && *a == *b) { ++a; ++b; }
    return *a == *b;
}

static HKEY open_key(HKEY root, const WCHAR *path) {
    HKEY key;
    LONG rc = RegCreateKeyExW(root, path, 0, 0, 0, KEY_QUERY_VALUE | KEY_SET_VALUE, 0, &key, 0);
    if (rc) fail(L"Cannot open Wine registry key:", rc);
    return key;
}

static void put(HKEY key, const WCHAR *name, DWORD type, const void *data, DWORD bytes) {
    LONG rc = RegSetValueExW(key, name, 0, type, (const BYTE *)data, bytes);
    if (rc) fail(L"Cannot write Wine registry value:", rc);
}

static unsigned hex_digit(WCHAR digit, unsigned row) {
    if (digit >= '0' && digit <= '9') return digit - '0';
    if (digit >= 'a' && digit <= 'f') return digit - 'a' + 10;
    fail(L"Invalid hex digit:", row);
    return 0;
}

// The initialization tail is supplied only on first deployment.
static void apply_registry(unsigned pos, unsigned n) {
    unsigned rows = 0;
    while (pos < n) {
        if (++rows > 256) fail(L"Too many registry entries:", rows);
        WCHAR *path = field(&pos, n, 260);
        WCHAR *name = field(&pos, n, 255);
        WCHAR *kind = field(&pos, n, 16);
        WCHAR *value = field(&pos, n, CAP);
        DWORD bytes = (DWORD)((config + pos - value) * sizeof(WCHAR));
        if (path[0] != 'H' || path[1] != 'K' || path[4] != '\\' || !path[5])
            fail(L"Invalid registry path:", rows);
        HKEY root = path[2] == 'C' && path[3] == 'U' ? HKEY_CURRENT_USER :
                    path[2] == 'L' && path[3] == 'M' ? HKEY_LOCAL_MACHINE : 0;
        if (!root) fail(L"Invalid registry root:", rows);
        HKEY key = open_key(root, path + 5);
        if (same(kind, L"REG_DWORD")) {
            DWORD number = 0;
            if (bytes != 9 * sizeof(WCHAR)) fail(L"Invalid DWORD length:", rows);
            for (unsigned j = 0; j < 8; ++j) {
                number = (number << 4) | hex_digit(value[j], rows);
            }
            put(key, name, REG_DWORD, &number, sizeof(number));
        } else if (same(kind, L"REG_BINARY")) {
            BYTE binary[CAP / 2];
            unsigned digits = bytes / sizeof(WCHAR) - 1;
            if (!digits || digits > CAP || digits % 2) fail(L"Invalid binary length:", rows);
            for (unsigned j = 0; j < digits; j += 2)
                binary[j / 2] = (BYTE)((hex_digit(value[j], rows) << 4) | hex_digit(value[j + 1], rows));
            put(key, name, REG_BINARY, binary, digits / 2);
        } else if (same(kind, L"REG_SZ") || same(kind, L"REG_EXPAND_SZ")) {
            put(key, name, same(kind, L"REG_SZ") ? REG_SZ : REG_EXPAND_SZ, value, bytes);
        } else fail(L"Unknown registry type:", rows);
        RegCloseKey(key);
    }
}

/* A non-interactive launcher may return immediately after starting the game. */
static void wait_for_game(const WCHAR *target) {
    const WCHAR *name = target;
    for (const WCHAR *p = target; *p; ++p) if (*p == L'\\') name = p + 1;
    HANDLE processes = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
    if (processes == INVALID_HANDLE_VALUE) return;
    PROCESSENTRY32W entry;
    entry.dwSize = sizeof(entry);
    HANDLE game = NULL;
    if (Process32FirstW(processes, &entry)) do {
        if (lstrcmpiW(entry.szExeFile, name) == 0) {
            game = OpenProcess(SYNCHRONIZE, FALSE, entry.th32ProcessID);
            if (game) break;
        }
    } while (Process32NextW(processes, &entry));
    CloseHandle(processes);
    if (game) {
        WaitForSingleObject(game, INFINITE);
        CloseHandle(game);
    }
}

/* Android owns the final choice. A fresh empty file per session prevents a
 * stale permission from launching another game after a process restart. */
static void await_launch(void) {
    WCHAR path[MAX_PATH];
    DWORD n = GetEnvironmentVariableW(L"PVZ_LAUNCH_GATE", path, MAX_PATH);
    if (!n || n >= MAX_PATH) ExitProcess(2);
    HANDLE gate = CreateFileW(path, GENERIC_READ | GENERIC_WRITE,
            FILE_SHARE_READ | FILE_SHARE_WRITE, 0, OPEN_EXISTING, 0, 0);
    if (gate == INVALID_HANDLE_VALUE) ExitProcess(2);
    if (!WriteFile(gate, "?", 1, &n, NULL) || n != 1) ExitProcess(2);
    for (unsigned i = 0; i < 6000; i++) {
        char choice;
        if (!ReadFile(gate, &choice, 1, &n, NULL)) ExitProcess(2);
        if (n == 1) {
            CloseHandle(gate);
            if (choice == 'G') return;
            ExitProcess(choice == 'F' ? 0 : 2);
        }
        Sleep(10);
    }
    ExitProcess(2);
}

void WINAPI pack_entry(void) {
    HANDLE f = CreateFileW(L"C:\\windows\\pack-launch.dat", GENERIC_READ | GENERIC_WRITE, 0, 0, OPEN_EXISTING, 0, 0);
    if (f == INVALID_HANDLE_VALUE) fail(L"Cannot open pack launch data:", GetLastError());
    DWORD count = 0;
    if (!ReadFile(f, config, sizeof(config), &count, 0)) fail(L"Cannot read pack launch data:", GetLastError());
    unsigned n = count / sizeof(WCHAR), end = 0;
    if (count % sizeof(WCHAR) || n < 8 || n > CONFIG_UNITS || config[n - 1]) fail(L"Invalid pack launch data:", 1);
    while (end < n && config[end]) ++end;
    if (end < 4 || end >= CAP || end + 4 >= n) fail(L"Invalid pack launch data:", 2);
    unsigned pos = end + 1;
    WCHAR *cwd = field(&pos, n, CAP - 1);
    if (pos < end + 5) fail(L"Invalid pack launch data:", 3);
    WCHAR *exec = field(&pos, n, CAP - 1);
    if (pos < n) {
        apply_registry(pos, n);
        // Consume before starting the game, even when Android restores the
        // display activity later without going through BootActivity again.
        if (SetFilePointer(f, (LONG)(pos * sizeof(WCHAR)), 0, FILE_BEGIN) == INVALID_SET_FILE_POINTER ||
                !SetEndOfFile(f) || !FlushFileBuffers(f)) fail(L"Cannot finish registry initialization:", GetLastError());
    }
    CloseHandle(f);
    // On a desktop the size of the canvas, let the engine run its own window
    // fit check on every launch. A saved ScreenMode=1 skips it. Keep Is3D intact.
    WCHAR mode[2];
    if (GetEnvironmentVariableW(L"PVZ_NATIVE_FULLSCREEN", mode, 2) == 1 && mode[0] == L'1') {
        HKEY key;
        if (RegOpenKeyExW(HKEY_CURRENT_USER, L"Software\\PopCap\\PlantsVsZombies",
                          0, KEY_SET_VALUE, &key) == ERROR_SUCCESS) {
            RegDeleteValueW(key, L"ScreenMode");
            RegCloseKey(key);
        }
    }
    /* '?' is forbidden in a DOS filename. A missing channel must fail closed. */
    const WCHAR *target = config;
    if (*target == '?') {
        ++target;
        await_launch();
    }
    const WCHAR *application = target;
    DWORD flags = 0;
    unsigned i = 0;
    if (*exec) {
        application = L"C:\\windows\\system32\\cmd.exe";
        flags = CREATE_NO_WINDOW;
        const WCHAR *prefix = L"cmd.exe /d /s /c \"";
        while (*prefix) command[i++] = *prefix++;
        for (const WCHAR *p = exec; *p; ++p) command[i++] = *p;
    } else {
        command[i++] = L'"';
        for (const WCHAR *p = target; *p; ++p) command[i++] = *p;
    }
    command[i++] = L'"';
    command[i] = 0;
    STARTUPINFOW startup = {0};
    PROCESS_INFORMATION process;
    startup.cb = sizeof(startup);
    if (!CreateProcessW(application, command, 0, 0, FALSE, flags, 0, cwd, &startup, &process))
        fail(L"CreateProcessW failed:", GetLastError());
    CloseHandle(process.hThread);
    WaitForSingleObject(process.hProcess, INFINITE);
    DWORD status = 1;
    GetExitCodeProcess(process.hProcess, &status);
    CloseHandle(process.hProcess);
    if (*exec) wait_for_game(target);
    ExitProcess(status);
}
