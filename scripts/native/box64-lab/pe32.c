/* A successful run must actually reach a PE32 process and exercise NT waits. */
#define API __declspec(dllimport) __stdcall
#ifdef CLOCK_ONLY
#define MODES 2
#define CLOCK_COUNT 65536
#else
#define MODES 3
#define CLOCK_COUNT 4096
#endif
typedef unsigned int word;
extern void API ExitProcess(word) __attribute__((noreturn));
extern void *API CreateEventA(void *, int, int, const char *);
extern word API WaitForSingleObject(void *, word);
extern int API SetEvent(void *);
extern int API CloseHandle(void *);
extern int API QueryPerformanceCounter(long long *);
extern int API QueryPerformanceFrequency(long long *);
extern word API GetCurrentThreadId(void);
extern void *API GetStdHandle(word);
extern int API WriteFile(void *, const char *, word, word *, void *);

void start(void) {
    void *event = CreateEventA(0, 0, 0, 0);
    long long begin, end, freq;
    if (!event || !QueryPerformanceFrequency(&freq) || freq <= 0) ExitProcess(31);
    word tid = GetCurrentThreadId();
    for (int j = 0; j < 6; ++j) {
      for (int mode = 0; mode < MODES; ++mode) {
        if (!QueryPerformanceCounter(&begin)) ExitProcess(32);
        if (!mode) {
            for (int i = 0; i < 65536; ++i)
                if (GetCurrentThreadId() != tid) ExitProcess(38);
        } else if (mode == 1) {
            long long value;
            for (int i = 0; i < CLOCK_COUNT; ++i)
                if (!QueryPerformanceCounter(&value) || value < begin) ExitProcess(39);
        } else {
            for (int i = 0; i < 512; ++i)
                if (WaitForSingleObject(event, 0) != 258) ExitProcess(33);
        }
        if (!QueryPerformanceCounter(&end) || end <= begin) ExitProcess(34);
        char line[] = "pe32 ticks=0000000000 freq=0000000000 mode=0\n";
        line[sizeof(line)-3] += mode;
        unsigned elapsed = (unsigned)(end - begin), hz = (unsigned)freq;
        if (end - begin != elapsed || freq != hz) ExitProcess(35);
        for (int i = 0; i < 10; ++i) {
            line[20-i] += elapsed % 10;
            line[36-i] += hz % 10;
            elapsed /= 10;
            hz /= 10;
        }
        word n;
        if (!WriteFile(GetStdHandle(-11), line, sizeof(line)-1, &n, 0) || n != sizeof(line)-1)
            ExitProcess(36);
      }
    }
    if (!SetEvent(event) || WaitForSingleObject(event, 0) != 0 ||
        WaitForSingleObject(event, 0) != 258 || !CloseHandle(event)) ExitProcess(37);
    ExitProcess(0);
}
