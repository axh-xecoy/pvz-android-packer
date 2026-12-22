/* Standalone PE32 lab launcher only. Writes stage/status pairs, not audio. */
static void audio_step(HANDLE out, DWORD stage, DWORD status) {
    DWORD record[2] = {stage, status}, n;
    WriteFile(out, record, sizeof(record), &n, NULL);
    FlushFileBuffers(out);
}

static void audio_check(void) {
    HANDLE out = CreateFileW(L"C:\\audio-check.bin", GENERIC_WRITE, FILE_SHARE_READ, NULL,
                             CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (out == INVALID_HANDLE_VALUE) return;
    audio_step(out, 1, 0);
    HMODULE mod = LoadLibraryW(L"D:\\PvZ\\bass.dll");
    DWORD err = GetLastError();
    audio_step(out, 2, mod ? 0 : err);
    if (mod) {
        DWORD (WINAPI *version)(void) = (void *)GetProcAddress(mod, "BASS_GetVersion");
        BOOL (WINAPI *init)(int,DWORD,DWORD,HWND,void *) = (void *)GetProcAddress(mod, "BASS_Init");
        DWORD (WINAPI *error)(void) = (void *)GetProcAddress(mod, "BASS_ErrorGetCode");
        BOOL (WINAPI *release)(void) = (void *)GetProcAddress(mod, "BASS_Free");
        audio_step(out, 3, (!version) | ((!init)<<1) | ((!error)<<2) | ((!release)<<3));
        if (version && init && error && release) {
            audio_step(out, 4, version());
            for (int device = 0; device >= -1; --device) {
                BOOL ok = init(device,44100,0,NULL,NULL);
                audio_step(out, 5-device*2, ok ? 0 : error());
                if (ok) audio_step(out, 6-device*2, release() ? 0 : error());
            }
        }
        FreeLibrary(mod);
    }
    audio_step(out, 9, 0);
    CloseHandle(out);
}
