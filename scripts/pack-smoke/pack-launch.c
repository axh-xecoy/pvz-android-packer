/* PE32 entry for packed games: all runtime paths are UTF-16, never shell text. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>

#define CAP 4096
#define CONFIG_UNITS (CAP * 2 + 256 * 4864)
static WCHAR config[CONFIG_UNITS + 1];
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

// Apply in the same Wine prefix and registry view as the PE32 game. Store the
// last applied declaration per target so unchanged defaults never reset options.
static void apply_registry(unsigned pos, unsigned n) {
    HKEY state = 0;
    unsigned rows = 0;
    while (pos < n) {
        if (++rows > 256) fail(L"Too many registry entries:", rows);
        WCHAR *path = field(&pos, n, 260);
        WCHAR *name = field(&pos, n, 255);
        WCHAR *kind = field(&pos, n, 16);
        WCHAR *value = field(&pos, n, CAP);
        DWORD bytes = (DWORD)((config + pos - value) * sizeof(WCHAR));
        WCHAR *mode = field(&pos, n, 8);
        WCHAR *identity = field(&pos, n, 64);
        WCHAR *hash = field(&pos, n, 64);
        if (path[0] != 'H' || path[1] != 'K' || path[4] != '\\' || !path[5])
            fail(L"Invalid registry path:", rows);
        HKEY root = path[2] == 'C' && path[3] == 'U' ? HKEY_CURRENT_USER :
                    path[2] == 'L' && path[3] == 'M' ? HKEY_LOCAL_MACHINE : 0;
        if (!root || (!same(mode, L"once") && !same(mode, L"always") && !same(mode, L"missing")))
            fail(L"Invalid registry policy:", rows);
        if (same(mode, L"once")) {
            if (!state) state = open_key(HKEY_CURRENT_USER, L"Software\\Winlator\\PackDefaults");
            WCHAR previous[65];
            DWORD size = sizeof(previous), type;
            LONG rc = RegQueryValueExW(state, identity, 0, &type, (BYTE *)previous, &size);
            if (!rc && type == REG_SZ && size == sizeof(previous) && !previous[64] && same(hash, previous))
                continue;
            if (rc && rc != ERROR_FILE_NOT_FOUND) fail(L"Cannot read registry state:", rc);
        }
        HKEY key = open_key(root, path + 5);
        if (same(mode, L"missing")) {
            LONG rc = RegQueryValueExW(key, name, 0, 0, 0, 0);
            if (!rc) { RegCloseKey(key); continue; }
            if (rc != ERROR_FILE_NOT_FOUND) fail(L"Cannot read registry value:", rc);
        }
        if (same(kind, L"REG_DWORD")) {
            DWORD number = 0;
            if (bytes != 9 * sizeof(WCHAR)) fail(L"Invalid DWORD length:", rows);
            for (unsigned j = 0; j < 8; ++j) {
                unsigned digit = value[j];
                if (digit >= '0' && digit <= '9') digit -= '0';
                else if (digit >= 'a' && digit <= 'f') digit -= 'a' - 10;
                else fail(L"Invalid DWORD digit:", rows);
                number = (number << 4) | digit;
            }
            put(key, name, REG_DWORD, &number, sizeof(number));
        } else if (same(kind, L"REG_SZ") || same(kind, L"REG_EXPAND_SZ")) {
            put(key, name, same(kind, L"REG_SZ") ? REG_SZ : REG_EXPAND_SZ, value, bytes);
        } else fail(L"Unknown registry type:", rows);
        RegCloseKey(key);
        if (same(mode, L"once")) put(state, identity, REG_SZ, hash, (DWORD)((config + pos - hash) * sizeof(WCHAR)));
    }
    if (state) RegCloseKey(state);
}

void WINAPI pack_entry(void) {
    HANDLE f = CreateFileW(L"C:\\windows\\pack-launch.dat", GENERIC_READ, FILE_SHARE_READ, 0, OPEN_EXISTING, 0, 0);
    if (f == INVALID_HANDLE_VALUE) fail(L"Cannot open pack launch data:", GetLastError());
    DWORD count = 0;
    if (!ReadFile(f, config, sizeof(config), &count, 0)) fail(L"Cannot read pack launch data:", GetLastError());
    CloseHandle(f);
    unsigned n = count / sizeof(WCHAR), end = 0;
    if (count % sizeof(WCHAR) || n < 8 || n > CONFIG_UNITS || config[n - 1]) fail(L"Invalid pack launch data:", 1);
    while (end < n && config[end]) ++end;
    if (end < 4 || end >= CAP || end + 4 >= n) fail(L"Invalid pack launch data:", 2);
    unsigned pos = end + 1;
    WCHAR *cwd = field(&pos, n, CAP - 1);
    if (pos < end + 5) fail(L"Invalid pack launch data:", 3);
    apply_registry(pos, n);
    command[0] = L'"';
    for (unsigned i = 0; i < end; ++i) command[i + 1] = config[i];
    command[end + 1] = L'"';
    STARTUPINFOW startup = {0};
    PROCESS_INFORMATION process;
    startup.cb = sizeof(startup);
    if (!CreateProcessW(config, command, 0, 0, FALSE, 0, 0, cwd, &startup, &process))
        fail(L"CreateProcessW failed:", GetLastError());
    CloseHandle(process.hThread);
    WaitForSingleObject(process.hProcess, INFINITE);
    DWORD status = 1;
    GetExitCodeProcess(process.hProcess, &status);
    CloseHandle(process.hProcess);
    ExitProcess(status);
}
