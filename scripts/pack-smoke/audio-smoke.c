/* PE32/WinMM smoke probe. Run from a writable game working directory. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <mmsystem.h>

#define RATE 22050
#define FRAMES (RATE * 2 / 5) /* 400 ms */
#define RAMP (RATE / 50)     /* 20 ms */
#define PERIOD 50           /* 441 Hz */
#define TIMEOUT_MS 5000

static const WCHAR marker[] = L"audio-smoke.done.tmp";
static const char report[] = "PASS: WinMM CALLBACK_EVENT / WOM_DONE (WHDR_DONE)\r\n";
static short pcm[FRAMES];
static WAVEHDR header;

static void fail(const WCHAR *stage, DWORD error) {
    WCHAR text[128], digits[10];
    unsigned i = 0, j = 0;
    while (*stage) text[i++] = *stage++;
    text[i++] = L' ';
    do { digits[j++] = L'0' + error % 10; error /= 10; } while (error);
    while (j) text[i++] = digits[--j];
    text[i] = 0;
    MessageBoxW(0, text, L"WinMM audio smoke: FAIL", MB_OK | MB_ICONERROR);
    ExitProcess(1);
}

void WINAPI audio_entry(void) {
    /* Do not let a previous pass survive a failed run. *.tmp is git-ignored. */
    if (!DeleteFileW(marker)) {
        DWORD error = GetLastError();
        if (error != ERROR_FILE_NOT_FOUND) fail(L"Clear old marker:", error);
    }
    for (int i = 0; i < FRAMES; ++i) {
        int phase = i % PERIOD;
        int triangle = (phase < PERIOD / 2 ? phase : PERIOD - phase) * 2 - PERIOD / 2;
        int gain = i < FRAMES / 2 ? i : FRAMES - 1 - i;
        if (gain > RAMP) gain = RAMP;
        pcm[i] = (short)(triangle * 144 * gain / RAMP); /* peak ~11% of full scale */
    }

    HANDLE event = CreateEventW(0, FALSE, FALSE, 0);
    if (!event) fail(L"CreateEventW:", GetLastError());
    WAVEFORMATEX format = {WAVE_FORMAT_PCM, 1, RATE, RATE * 2, 2, 16, 0};
    HWAVEOUT wave;
    MMRESULT result = waveOutOpen(&wave, WAVE_MAPPER, &format, (DWORD_PTR)event, 0, CALLBACK_EVENT);
    if (result) fail(L"waveOutOpen:", result);
    header.lpData = (LPSTR)pcm;
    header.dwBufferLength = sizeof(pcm);
    result = waveOutPrepareHeader(wave, &header, sizeof(header));
    if (result) fail(L"waveOutPrepareHeader:", result);
    if (!ResetEvent(event)) fail(L"ResetEvent:", GetLastError());
    result = waveOutWrite(wave, &header, sizeof(header));
    if (result) fail(L"waveOutWrite:", result);

    /* A signal alone is not a pass: the submitted header must be returned.
       Never call waveOutReset before this check (it can also return buffers). */
    DWORD start = GetTickCount(), elapsed = 0;
    for (;;) {
        DWORD wait = WaitForSingleObject(event, TIMEOUT_MS - elapsed);
        if (wait == WAIT_FAILED) fail(L"WaitForSingleObject:", GetLastError());
        if (wait == WAIT_OBJECT_0 && (*(volatile DWORD *)&header.dwFlags & WHDR_DONE)) break;
        elapsed = GetTickCount() - start;
        if (wait == WAIT_TIMEOUT || elapsed >= TIMEOUT_MS) fail(L"No waveOut completion:", WAIT_TIMEOUT);
    }
    result = waveOutUnprepareHeader(wave, &header, sizeof(header));
    if (result) fail(L"waveOutUnprepareHeader:", result);
    result = waveOutClose(wave);
    if (result) fail(L"waveOutClose:", result);
    CloseHandle(event);

    HANDLE file = CreateFileW(marker, GENERIC_WRITE, FILE_SHARE_READ, 0, CREATE_NEW, FILE_ATTRIBUTE_NORMAL, 0);
    if (file == INVALID_HANDLE_VALUE) fail(L"Create completion marker:", GetLastError());
    DWORD written;
    BOOL ok = WriteFile(file, report, sizeof(report) - 1, &written, 0);
    DWORD error = ok ? (written == sizeof(report) - 1 ? ERROR_SUCCESS : ERROR_WRITE_FAULT) : GetLastError();
    if (!CloseHandle(file) && !error) error = GetLastError();
    if (error) {
        DeleteFileW(marker);
        fail(L"Write completion marker:", error);
    }

    MessageBoxW(0, L"The WinMM tone buffer completed.\naudio-smoke.done.tmp was written in the working directory.",
                L"WinMM audio smoke: PASS", MB_OK | MB_ICONINFORMATION);
    ExitProcess(0);
}
